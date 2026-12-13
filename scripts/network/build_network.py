#!/usr/bin/env python3
"""Build the EXPERIMENTAL Manizales urban network GTFS.

Combines:
- Socobuses: the experimental feed built from the Socobuses route API
  (scripts/socobuses/build_experimental_gtfs.py), when available;
- the other bus operators (and Socobuses as fallback) from the municipal
  ArcGIS layer "Rutas Servicio Publico" (2016): unordered route fragments are
  chained into one path per route, stops come from OpenStreetMap where present
  and are estimated along the path elsewhere, run times come from distance at
  an assumed average speed, headways from the layer's HEADWAY field;
- Cable Aéreo lines 1-3 from OpenStreetMap stations and gondola ways.

Everything not observed is an assumption from config/network.json and is
reported in the research output. Never publish this as an official timetable.
"""
import argparse
import csv
import json
import math
import os
import re
import statistics
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "socobuses"))
from build_calendar import generate as generate_calendar  # noqa: E402

SERVICES = ("WEEKDAY", "SATURDAY", "SUNDAY_HOLIDAY")


# ---------------------------------------------------------------- geometry
def hav(a, b):
    """Distance in metres between (lat, lon) points."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(min(1.0, h)))


def xy(p, lat0):
    return (p[1] * 111320 * math.cos(math.radians(lat0)), p[0] * 110540)


def project(point, a, b, lat0):
    """Return (distance m, fraction along a-b) of point projected onto a-b."""
    px, py = xy(point, lat0)
    ax, ay = xy(a, lat0)
    bx, by = xy(b, lat0)
    dx, dy = bx - ax, by - ay
    seg2 = dx * dx + dy * dy
    t = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(px - cx, py - cy), t


def cumulative(path):
    out = [0.0]
    for i in range(1, len(path)):
        out.append(out[-1] + hav(path[i - 1], path[i]))
    return out


def point_at(path, cum, dist):
    for i in range(1, len(path)):
        if cum[i] >= dist:
            seg = cum[i] - cum[i - 1]
            t = 0 if seg == 0 else (dist - cum[i - 1]) / seg
            a, b = path[i - 1], path[i]
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
    return path[-1]


def _ends(part, orient):
    return (part[0], part[-1]) if orient == 0 else (part[-1], part[0])


def _seq_cost(start, seq, parts):
    cost, cur = 0.0, start
    for i, o in seq:
        s, e = _ends(parts[i], o)
        if cur is not None:
            cost += hav(cur, s)
        cur = e
    return cost


def order_parts(start, parts):
    """Order and orient unordered parts to minimise total gap from start.

    Greedy nearest-end construction followed by 2-opt (reverse a run) and
    relocation moves until no improvement. With no start, every part and
    orientation is tried as the first one.
    """
    def greedy(seq):
        rem = [i for i in range(len(parts)) if i not in {k for k, _ in seq}]
        cur = _ends(parts[seq[-1][0]], seq[-1][1])[1] if seq else start
        while rem:
            _, i, o = min((hav(cur, _ends(parts[i], o)[0]), i, o) for i in rem for o in (0, 1))
            seq.append((i, o))
            rem.remove(i)
            cur = _ends(parts[i], o)[1]
        return seq

    def improve(seq):
        best = _seq_cost(start, seq, parts)
        improved = True
        while improved:
            improved = False
            n = len(seq)
            for i in range(n):
                for j in range(i + 1, n):
                    cand = seq[:i] + [(k, 1 - o) for k, o in reversed(seq[i:j + 1])] + seq[j + 1:]
                    c = _seq_cost(start, cand, parts)
                    if c < best - 1:
                        seq, best, improved = cand, c, True
            for i in range(n):
                for j in range(n):
                    if i != j:
                        cand = seq[:]
                        cand.insert(j, cand.pop(i))
                        c = _seq_cost(start, cand, parts)
                        if c < best - 1:
                            seq, best, improved = cand, c, True
        return seq, best

    if start is not None or len(parts) == 1:
        return improve(greedy([]) if start is not None else [(0, 0)])[0]
    return min((improve(greedy([(i, o)])) for i in range(len(parts)) for o in (0, 1)),
               key=lambda r: r[1])[0]


def chain_features(features, bridge=None, min_gap_m=30, close_loop=True):
    """Chain a route's features into one round-trip path.

    The 2016 layer stores a round trip as consecutive features in FID order
    (e.g. terminus -> centre, centre loop, centre -> terminus). Overlap between
    features is real (outbound and return on the same street) and is kept.
    Within a MultiLineString feature the parts are unordered and incomplete:
    they are ordered with order_parts(). Gaps above min_gap_m are filled by
    bridge(a, b) (road routing) when it returns points, else by a straight
    line. If the path does not end near its start, a closing leg back to the
    start is added (urban routes are round trips from a dispatch point).
    Returns (path, gaps) with gaps as (metres, "routed"|"straight"|
    "closure-routed"|"closure-straight").
    """
    path, gaps = [], []

    def append(nxt, kind=""):
        if path:
            dist = hav(path[-1], nxt[0])
            if dist > min_gap_m:
                routed = bridge(path[-1], nxt[0]) if bridge else None
                gaps.append((round(dist), kind + ("routed" if routed else "straight")))
                if routed:
                    path.extend(tuple(p) for p in routed[1:-1])
                path.extend(nxt)
                return
            path.extend(nxt[1:])
        else:
            path.extend(nxt)

    for f in sorted(features, key=lambda f: f["properties"].get("FID") or 0):
        parts, seen = [], set()
        for part in feature_parts(f):
            key = tuple(part)
            if len(part) >= 2 and key not in seen:
                seen.add(key)
                parts.append(part)
        for i, o in (order_parts(path[-1] if path else None, parts) if parts else []):
            append(parts[i] if o == 0 else list(reversed(parts[i])))
    if close_loop and len(path) > 1 and hav(path[-1], path[0]) > min_gap_m:
        append([path[0]], "closure-")
    return path, gaps


class Router:
    """Road routing between fragment ends via GraphHopper, with a JSON cache."""

    def __init__(self, base, cache_path):
        self.base = (base.rstrip("/") + "/") if base else ""
        self.cache_path = cache_path
        self.cache = json.loads(cache_path.read_text()) if cache_path and cache_path.exists() else {}
        self.calls = self.failures = 0
        self.path_prefix = None

    def __call__(self, a, b):
        key = f"{a[0]:.5f},{a[1]:.5f};{b[0]:.5f},{b[1]:.5f}"
        if key in self.cache:
            return self.cache[key]
        if not self.base:
            return None
        q = urllib.parse.urlencode([("point", f"{a[0]},{a[1]}"), ("point", f"{b[0]},{b[1]}"),
                                    ("profile", "bus"), ("points_encoded", "false"),
                                    ("instructions", "false"), ("calc_points", "true")])
        prefixes = [self.path_prefix] if self.path_prefix else ["route", "api/1/route"]
        for prefix in prefixes:
            self.calls += 1
            try:
                req = urllib.request.Request(self.base + prefix + "?" + q,
                                             headers={"User-Agent": "gtfs-manizales"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = json.load(r)
                pts = [[round(c[1], 6), round(c[0], 6)]
                       for c in data["paths"][0]["points"]["coordinates"]]
                self.path_prefix = prefix
                self.cache[key] = pts
                return pts
            except Exception:  # noqa: BLE001 - try next prefix, then fall back
                continue
        self.failures += 1
        self.cache[key] = None
        return None

    def save(self):
        if self.cache_path and self.base:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(self.cache, sort_keys=True) + "\n")


# ---------------------------------------------------------------- helpers
def write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_csv(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def hms(seconds):
    seconds = int(round(seconds))
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def to_s(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 3600 + int(m) * 60


def clean_name(text):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return re.sub(r"\s*-\s*", " - ", text)


LOWER_WORDS = {"de", "del", "la", "las", "los", "el", "y", "e", "a", "al", "en", "por"}
KEEP_UPPER = {"SENA", "II", "III", "IV", "CAI", "UAM", "ESAP", "EPS", "IPS"}


def nice(text):
    """Title-case an ALL-CAPS name (validator: mixed_case_recommended_field)."""
    text = clean_name(text)
    if not text or text != text.upper():
        return text
    words = []
    for i, w in enumerate(text.split(" ")):
        if w in KEEP_UPPER:
            words.append(w)
        elif i and w.lower() in LOWER_WORDS and words[-1] != "-":
            words.append(w.lower())
        else:
            words.append("-".join(x[:1].upper() + x[1:].lower() for x in w.split("-")))
    return " ".join(words)


def slug(text):
    return re.sub(r"[^a-z0-9]+", "", text.lower())


class Feed:
    def __init__(self):
        self.agencies, self.routes, self.stops, self.trips = {}, [], {}, []
        self.stop_times, self.frequencies, self.shapes = [], [], []
        self.est_stops = []  # (stop_id, (lat, lon)) for reuse of estimated stops
        self.route_vehicle = {}  # route_id -> vehicle type (for fares)

    def add_stop(self, stop_id, name, lat, lon, **extra):
        if stop_id not in self.stops:
            self.stops[stop_id] = {"stop_id": stop_id, "stop_name": nice(name) or stop_id,
                                   "stop_lat": round(lat, 6), "stop_lon": round(lon, 6), **extra}
        return stop_id

    def estimated_stop(self, pt, merge_m, name):
        """Reuse any existing stop within merge_m, else create an estimated stop."""
        best = None
        for stop in self.stops.values():
            if abs(stop["stop_lat"] - pt[0]) > 0.001 or abs(stop["stop_lon"] - pt[1]) > 0.001:
                continue
            d = hav((stop["stop_lat"], stop["stop_lon"]), pt)
            if d <= merge_m and (best is None or d < best[0]):
                best = (d, stop["stop_id"])
        if best:
            return best[1]
        sid = f"est_{len(self.est_stops) + 1:04d}"
        self.est_stops.append((sid, pt))
        return self.add_stop(sid, name, pt[0], pt[1])


# ---------------------------------------------------------------- OSM stops
def load_osm_stops(path):
    stops = []
    if not path.exists():
        return stops
    for el in json.loads(path.read_text())["elements"]:
        tags = el.get("tags", {})
        if tags.get("public_transport") == "stop_position":
            continue  # use platforms / highway=bus_stop only
        if "lat" in el:
            lat, lon = el["lat"], el["lon"]
        elif "center" in el:
            lat, lon = el["center"]["lat"], el["center"]["lon"]
        else:
            continue
        stops.append({"id": f"osm_{el['type'][0]}{el['id']}", "name": tags.get("name"),
                      "pt": (lat, lon)})
    return stops


def stops_on_path(path, cum, osm_stops, snap_m, min_sep_m=300):
    """OSM stops within snap_m of the path, as (along_m, stop) sorted by along."""
    lat0 = path[0][0]
    found = []
    for stop in osm_stops:
        cands = []
        for i in range(1, len(path)):
            a, b = path[i - 1], path[i]
            # cheap bounding check (~snap_m in degrees)
            pad = snap_m / 100000
            if not (min(a[0], b[0]) - pad <= stop["pt"][0] <= max(a[0], b[0]) + pad
                    and min(a[1], b[1]) - pad <= stop["pt"][1] <= max(a[1], b[1]) + pad):
                continue
            d, t = project(stop["pt"], a, b, lat0)
            if d <= snap_m:
                cands.append((cum[i - 1] + t * (cum[i] - cum[i - 1]), d))
        cands.sort()
        cluster = []
        for along, d in cands:  # one occurrence per pass along the path
            if cluster and along - cluster[-1][0] > min_sep_m:
                found.append((min(cluster, key=lambda c: c[1])[0], stop))
                cluster = []
            cluster.append((along, d))
        if cluster:
            found.append((min(cluster, key=lambda c: c[1])[0], stop))
    return sorted(found, key=lambda x: x[0])


def load_reference_stops(path):
    """Located Socobuses reference points as stop candidates for every operator."""
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [{"id": f"socobuses:ref_{r['reference_point_id']}", "name": r["name"],
                 "pt": (float(r["lat"]), float(r["lon"]))}
                for r in csv.DictReader(f)
                if r["status"] in ("verified", "approximate") and r["lat"] and r["lon"]]


# ---------------------------------------------------------------- ArcGIS
def arcgis_routes(path):
    by_route = defaultdict(list)
    for f in json.loads(path.read_text())["features"]:
        by_route[(f["properties"]["EMPRESA"], f["properties"]["RUTA"])].append(f)
    return by_route


def feature_parts(f):
    g = f.get("geometry") or {}
    coords = [g["coordinates"]] if g.get("type") == "LineString" else g.get("coordinates", [])
    return [[(c[1], c[0]) for c in part] for part in coords]


def reconstruct_all(arcgis_path, router):
    """(operator, ruta) -> (features, path, gaps) for every bus route."""
    out = {}
    for key, feats in sorted(arcgis_routes(arcgis_path).items()):
        if key[0] == "CABLE AEREO":
            continue
        path, gaps = chain_features(feats, router)
        path = [pt for i, pt in enumerate(path) if i == 0 or pt != path[i - 1]]
        out[key] = (feats, path, gaps)
    return out


def stop_sequence(feed, bus, path, cum, osm_stops):
    """[(along_m, stop_id, "osm"|"estimated")] with strictly increasing along."""
    # stops: OSM where available, estimated in between
    osm_hits = stops_on_path(path, cum, osm_stops, bus["stop_snap_m"])
    seq = [(along, feed.add_stop(s["id"], s["name"] or "Parada (OSM)", *s["pt"]), "known")
           for along, s in osm_hits]
    spacing = bus["estimated_stop_spacing_m"]
    marks = [0.0] + [d for d in frange(spacing, cum[-1], spacing)] + [cum[-1]]
    for along in marks:
        if any(abs(along - a) < spacing / 2 for a, _, _ in seq):
            continue
        pt = point_at(path, cum, along)
        sid = feed.estimated_stop(pt, bus["estimated_stop_merge_m"], "Parada estimada")
        seq.append((along, sid, "estimated"))
    seq.sort(key=lambda x: x[0])
    dedup = []
    for item in seq:
        if dedup and dedup[-1][1] == item[1]:
            continue
        dedup.append(item)
    seq = []
    for along, sid, kind in dedup:  # shape_dist_traveled must strictly increase
        if seq and along <= seq[-1][0]:
            along = seq[-1][0] + 0.5
        seq.append((along, sid, kind))
    return seq


def build_arcgis_bus(feed, cfg, recon, osm_stops, skip_operators, report, speed_kmh):
    bus = cfg["bus"]
    speed = speed_kmh / 3.6
    routes = {k: v[0] for k, v in recon.items()}
    nonzero = defaultdict(list)
    for (op, _), feats in routes.items():
        h = feats[0]["properties"].get("HEADWAY") or 0
        if h > 0:
            nonzero[op].append(h)
    for (op, ruta), feats in sorted(routes.items()):
        if op in skip_operators:
            continue
        props = feats[0]["properties"]
        opcfg = cfg["operators"][op]
        agency = opcfg["agency_id"]
        feed.agencies[agency] = opcfg
        parts = [p for f in feats for p in feature_parts(f)]
        _, path, gaps = recon[(op, ruta)]
        entry = {"source": "arcgis-2016", "operator": op, "ruta": ruta,
                 "name": nice(props.get("NOMBRE_RUT")), "vehicle": props.get("VEHICULO"),
                 "features": len(feats), "parts": len(parts), "gaps_m": gaps}
        if len(path) < 2:
            entry["status"] = "skipped: no geometry"
            report.append(entry)
            continue
        cum = cumulative(path)
        source_m = sum(cumulative(part)[-1] for f in feats for part in feature_parts(f)
                       if len(part) > 1)
        bridged_share = max(0.0, 1 - source_m / cum[-1]) if cum[-1] else 1.0
        confidence = ("high" if bridged_share < 0.10 else
                      "medium" if bridged_share < 0.30 else "low")
        straight = [g for g, how in gaps if how.endswith("straight")]
        if straight and max(straight) > bus["max_bridge_gap_m"]:
            entry["status"] = f"skipped: unrouted gap {max(straight)} m above max_bridge_gap_m"
            report.append(entry)
            continue
        route_id = f"{agency}-{ruta}"
        name = entry["name"]
        desc = ("Trazado aproximado a partir de datos municipales de 2016 "
                f"(confianza {'alta' if confidence == 'high' else 'media' if confidence == 'medium' else 'baja'}); "
                "paradas y horarios estimados.")
        feed.routes.append({"route_id": route_id, "agency_id": agency,
                            "route_short_name": str(ruta), "route_long_name": name,
                            "route_desc": desc, "route_type": 3})
        feed.route_vehicle[route_id] = props.get("VEHICULO")
        shape_id = f"shp_{route_id}"
        feed.shapes.extend({"shape_id": shape_id, "shape_pt_lat": round(p[0], 6),
                            "shape_pt_lon": round(p[1], 6), "shape_pt_sequence": i + 1,
                            "shape_dist_traveled": round(cum[i], 1)}
                           for i, p in enumerate(path))
        seq = stop_sequence(feed, bus, path, cum, osm_stops)
        headway = props.get("HEADWAY") or 0
        headway_src = "arcgis HEADWAY"
        if headway <= 0:
            headway = (statistics.median(nonzero[op]) if nonzero[op]
                       else bus["default_headway_min"])
            headway_src = "operator median (HEADWAY missing)" if nonzero[op] else "default"
        headsign = name.split(" - ")[-1] if " - " in name else name
        for service in SERVICES:
            start, end = bus["service_windows"][service]
            trip_id = f"{route_id}_{service}"
            feed.trips.append({"route_id": route_id, "service_id": service, "trip_id": trip_id,
                               "shape_id": shape_id, "direction_id": 0,
                               "trip_headsign": headsign})
            for n, (along, sid, _) in enumerate(seq):
                t = hms(to_s(start) + along / speed)
                feed.stop_times.append({"trip_id": trip_id, "arrival_time": t,
                                        "departure_time": t, "stop_id": sid,
                                        "stop_sequence": n + 1,
                                        "shape_dist_traveled": round(along, 1),
                                        "timepoint": 0})
            feed.frequencies.append({"trip_id": trip_id, "start_time": hms(to_s(start)),
                                     "end_time": hms(to_s(end)),
                                     "headway_secs": int(round(headway * 60)),
                                     "exact_times": 0})
        entry.update({"status": "built", "route_id": route_id,
                      "length_m": round(cum[-1]), "run_time_min": round(cum[-1] / speed / 60, 1),
                      "bridged_share": round(bridged_share, 2), "confidence": confidence,
                      "stops_known": sum(1 for x in seq if x[2] == "known"),
                      "stops_estimated": sum(1 for x in seq if x[2] == "estimated"),
                      "headway_min": round(headway, 2), "headway_source": headway_src,
                      "gaps_routed": sum(1 for _, h in gaps if h.endswith("routed")),
                      "closure_m": next((g for g, h in gaps if h.startswith("closure")), 0),
                      "gaps_straight": len(straight)})
        report.append(entry)


def frange(start, stop, step):
    x = start
    while x < stop - step / 2:
        yield x
        x += step


# ---------------------------------------------------------------- Socobuses
def merge_socobuses(feed, cfg, src, report):
    routes = read_csv(src / "routes.txt")
    if not routes:
        return False
    opcfg = cfg["operators"]["SOCOBUSES"]
    feed.agencies[opcfg["agency_id"]] = opcfg
    p = "socobuses"
    for r in routes:
        feed.routes.append({**r, "route_id": f"{p}-{r['route_id']}", "agency_id": opcfg["agency_id"],
                            "route_long_name": nice(r.get("route_long_name"))})
        feed.route_vehicle[f"{p}-{r['route_id']}"] = "BUSETA"
        report.append({"source": "socobuses-api", "operator": "SOCOBUSES",
                       "ruta": r["route_short_name"], "status": "built",
                       "route_id": f"{p}-{r['route_id']}"})
    for s in read_csv(src / "stops.txt"):
        feed.add_stop(f"{p}:{s['stop_id']}", s["stop_name"], float(s["stop_lat"]),
                      float(s["stop_lon"]))
    for t in read_csv(src / "trips.txt"):
        feed.trips.append({**t, "route_id": f"{p}-{t['route_id']}", "trip_id": f"{p}:{t['trip_id']}",
                           "trip_headsign": nice(t.get("trip_headsign")),
                           "shape_id": f"{p}:{t['shape_id']}" if t.get("shape_id") else ""})
    for st in read_csv(src / "stop_times.txt"):
        feed.stop_times.append({**st, "trip_id": f"{p}:{st['trip_id']}",
                                "stop_id": f"{p}:{st['stop_id']}", "timepoint": 0})
    for fr in read_csv(src / "frequencies.txt"):
        feed.frequencies.append({**fr, "trip_id": f"{p}:{fr['trip_id']}"})
    for sh in read_csv(src / "shapes.txt"):
        feed.shapes.append({**sh, "shape_id": f"{p}:{sh['shape_id']}"})
    return True


# ---------------------------------------------------------------- cable
def build_cable(feed, cfg, aerialways_path, report):
    cc = cfg["cable"]
    opcfg = cfg["operators"]["CABLE AEREO"]
    elements = {(e["type"], e["id"]): e for e in json.loads(aerialways_path.read_text())["elements"]}

    def center(osm_id):
        e = elements.get(("way", osm_id)) or elements.get(("node", osm_id))
        if e is None:
            raise KeyError(f"OSM station {osm_id} missing from snapshot")
        if "lat" in e:
            return (e["lat"], e["lon"]), e.get("tags", {}).get("name")
        geom = e["geometry"]
        return ((sum(g["lat"] for g in geom) / len(geom), sum(g["lon"] for g in geom) / len(geom)),
                e.get("tags", {}).get("name"))
    feed.agencies[opcfg["agency_id"]] = opcfg
    start, end = cc["hours"]
    for line in cc["lines"]:
        try:
            stations = [(sid, *center(sid)) for sid in line["stations"]]
            way = elements[("way", line["osm_way"])]
        except KeyError as exc:
            report.append({"source": "osm", "operator": "CABLE AEREO", "ruta": line["id"],
                           "status": f"skipped: {exc}"})
            continue
        route_id = f"cable-{line['id']}"
        feed.routes.append({"route_id": route_id, "agency_id": opcfg["agency_id"],
                            "route_short_name": line["id"], "route_long_name": line["name"],
                            "route_type": 6})
        feed.route_vehicle[route_id] = "CABINA"
        geom = [(g["lat"], g["lon"]) for g in way["geometry"]]
        if hav(geom[0], stations[0][1]) > hav(geom[-1], stations[0][1]):
            geom.reverse()
        for direction, order in ((0, stations), (1, list(reversed(stations)))):
            shape_id = f"shp_{route_id}_{direction}"
            g = geom if direction == 0 else list(reversed(geom))
            feed.shapes.extend({"shape_id": shape_id, "shape_pt_lat": p[0], "shape_pt_lon": p[1],
                                "shape_pt_sequence": i + 1} for i, p in enumerate(g))
            for service in SERVICES:
                trip_id = f"{route_id}_{direction}_{service}"
                feed.trips.append({"route_id": route_id, "service_id": service,
                                   "trip_id": trip_id, "shape_id": shape_id,
                                   "direction_id": direction, "trip_headsign": order[-1][2]})
                t = to_s(start)
                for n, (osm_id, pt, name) in enumerate(order):
                    if n:
                        t += hav(order[n - 1][1], pt) / cc["speed_ms"]
                    sid = feed.add_stop(f"cable_{osm_id}", f"Estación {name}", pt[0], pt[1])
                    arr = t
                    dep = t + (cc["dwell_s"] if 0 < n < len(order) - 1 else 0)
                    feed.stop_times.append({"trip_id": trip_id, "arrival_time": hms(arr),
                                            "departure_time": hms(dep), "stop_id": sid,
                                            "stop_sequence": n + 1, "timepoint": 0})
                    t = dep
                feed.frequencies.append({"trip_id": trip_id, "start_time": hms(to_s(start)),
                                         "end_time": hms(to_s(end)),
                                         "headway_secs": cc["headway_min"] * 60, "exact_times": 0})
        report.append({"source": "osm", "operator": "CABLE AEREO", "ruta": line["id"],
                       "name": line["name"], "status": "built", "route_id": route_id,
                       "stations": [s[2] for s in stations]})


# ---------------------------------------------------------------- manual routes
def build_manual(feed, cfg, manual_path, router, osm_stops, speed_kmh, report):
    """Routes described by the municipality but absent from the 2016 layer."""
    if not manual_path.exists():
        return
    bus = cfg["bus"]
    for r in json.loads(manual_path.read_text(encoding="utf-8")).get("routes", []):
        ag = r["agency"]
        feed.agencies[ag["agency_id"]] = ag
        route_id = r["route_id"]
        legs_ok = True
        directions = []
        for direction, wps in ((0, r["waypoints"]), (1, r.get("return_waypoints") or [])):
            if len(wps) < 2:
                continue
            path = []
            for a, b in zip(wps, wps[1:]):
                pa, pb = (a["lat"], a["lon"]), (b["lat"], b["lon"])
                leg = router(pa, pb) if router else None
                if not leg:
                    legs_ok = False
                    leg = [pa, pb]
                leg = [tuple(x) for x in leg]
                path.extend(leg if not path else leg[1:])
            path = [pt for i, pt in enumerate(path) if i == 0 or pt != path[i - 1]]
            directions.append((direction, wps[-1]["name"], path))
        if not directions:
            continue
        feed.routes.append({"route_id": route_id, "agency_id": ag["agency_id"],
                            "route_short_name": r["short_name"], "route_long_name": r["long_name"],
                            "route_desc": "Ruta piloto; trazado aproximado a partir de la "
                                          "descripción municipal (confianza baja); paradas estimadas.",
                            "route_type": 3})
        feed.route_vehicle[route_id] = r.get("vehicle")
        speed = speed_kmh / 3.6
        total = 0
        for direction, headsign, path in directions:
            cum = cumulative(path)
            total += cum[-1]
            shape_id = f"shp_{route_id}_{direction}"
            feed.shapes.extend({"shape_id": shape_id, "shape_pt_lat": round(pt[0], 6),
                                "shape_pt_lon": round(pt[1], 6), "shape_pt_sequence": i + 1,
                                "shape_dist_traveled": round(cum[i], 1)}
                               for i, pt in enumerate(path))
            seq = stop_sequence(feed, bus, path, cum, osm_stops)
            for service, windows in r["service"].items():
                trip_id = f"{route_id}_{direction}_{service}"
                feed.trips.append({"route_id": route_id, "service_id": service,
                                   "trip_id": trip_id, "shape_id": shape_id,
                                   "direction_id": direction, "trip_headsign": headsign})
                t0 = to_s(windows[0][0])
                for n, (along, sid, _) in enumerate(seq):
                    t = hms(t0 + along / speed)
                    feed.stop_times.append({"trip_id": trip_id, "arrival_time": t,
                                            "departure_time": t, "stop_id": sid,
                                            "stop_sequence": n + 1,
                                            "shape_dist_traveled": round(along, 1),
                                            "timepoint": 0})
                for start, end, headway in windows:
                    feed.frequencies.append({"trip_id": trip_id, "start_time": hms(to_s(start)),
                                             "end_time": hms(to_s(end)),
                                             "headway_secs": headway * 60, "exact_times": 0})
        report.append({"source": "manual", "operator": ag["name"], "ruta": r["short_name"],
                       "name": r["long_name"], "status": "built", "route_id": route_id,
                       "vehicle": r.get("vehicle"), "confidence": "low",
                       "length_m": round(total), "run_time_min": round(total / speed / 60, 1),
                       "gaps_straight": 0 if legs_ok else "unrouted legs"})


# ---------------------------------------------------------------- calibration
def _grid(points, cell=0.0004):
    g = defaultdict(list)
    for pt in points:
        g[(int(pt[0] / cell), int(pt[1] / cell))].append(pt)
    return g


def _near(grid, pt, dist_m, cell=0.0004):
    gx, gy = int(pt[0] / cell), int(pt[1] / cell)
    return any(hav(pt, q) <= dist_m for dx in (-1, 0, 1) for dy in (-1, 0, 1)
               for q in grid.get((gx + dx, gy + dy), ()))


def _densify(path, step=25):
    out = []
    for a, b in zip(path, path[1:]):
        n = max(1, int(hav(a, b) // step))
        out.extend((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n))
    return out + path[-1:]


def calibrate(feed, arcgis_paths, out_csv, near_m=40):
    """Match every ArcGIS-built route to the Socobuses API lines by geometry.

    Socobuses renumbered its routes after 2016 (API uses 6xx, the 2016 layer
    5xx; Unitrans used 6xx in 2016), so matching is by overlap, not number.
    For each ArcGIS route: share of its path within near_m of the best API
    line (both directions), plus that line's length, run time and speed.
    """
    shapes = defaultdict(list)
    for sh in feed.shapes:
        if sh["shape_id"].startswith("socobuses:"):
            shapes[sh["shape_id"]].append((int(sh["shape_pt_sequence"]),
                                           (float(sh["shape_pt_lat"]), float(sh["shape_pt_lon"]))))
    shapes = {k: [p for _, p in sorted(v)] for k, v in shapes.items()}
    times = {}
    for st in feed.stop_times:
        if st["trip_id"].startswith("socobuses:") and st["trip_id"].endswith("WEEKDAY_template"):
            h, m, sec = map(int, st["arrival_time"].split(":"))
            t = h * 3600 + m * 60 + sec
            lo, hi = times.get(st["trip_id"], (t, t))
            times[st["trip_id"]] = (min(lo, t), max(hi, t))
    lines = defaultdict(lambda: {"shapes": set(), "run_s": 0, "heads": set()})
    for t in feed.trips:
        if t["route_id"].startswith("socobuses-"):
            d = lines[t["route_id"].split("-", 1)[1]]
            if t["shape_id"] in shapes and t["shape_id"] not in d["shapes"]:
                d["shapes"].add(t["shape_id"])
                lo, hi = times.get(t["trip_id"], (0, 0))
                d["run_s"] += hi - lo
                d["heads"].add(t.get("trip_headsign") or "")
    for d in lines.values():
        pts = [p for sid in d["shapes"] for p in shapes[sid]]
        d["grid"] = _grid(_densify(pts) if pts else [])
        d["length_m"] = sum(cumulative(shapes[sid])[-1] for sid in d["shapes"])
    rows = []
    for (op, ruta), path in sorted(arcgis_paths.items()):
        dense = _densify(path)[::2]
        best = max(((sum(_near(d["grid"], pt, near_m) for pt in dense) / len(dense), line)
                    for line, d in lines.items()), default=(0, None))
        d = lines.get(best[1], {})
        length = cumulative(path)[-1]
        rows.append({"operator": op, "ruta": ruta, "arcgis_length_m": round(length),
                     "best_api_line": best[1], "overlap_share": round(best[0], 2),
                     "api_headsigns": " / ".join(sorted(d.get("heads", []))),
                     "api_length_m": round(d.get("length_m", 0)),
                     "length_ratio": round(length / d["length_m"], 2) if d.get("length_m") else "",
                     "api_run_time_min": round(d.get("run_s", 0) / 60, 1),
                     "api_speed_kmh": round(d["length_m"] / d["run_s"] * 3.6, 1)
                     if d.get("run_s") else ""})
    write_csv(out_csv, list(rows[0]) if rows else ["operator"], rows)
    good = [r for r in rows if r["overlap_share"] >= 0.8 and r["length_ratio"]]
    speeds = [r["api_speed_kmh"] for r in rows if r["api_speed_kmh"]]
    # Speed that turns a reconstructed 2016 path into the observed API run time.
    eff = [r["arcgis_length_m"] / (r["api_run_time_min"] * 60) * 3.6
           for r in good if r["api_run_time_min"]]
    return {"effective_speed_kmh": round(statistics.median(eff), 1) if len(eff) >= 5 else None,
            "effective_speed_routes": len(eff),
            "arcgis_routes_compared": len(rows),
            "arcgis_routes_overlapping_api_line_80pct": len(good),
            "median_length_ratio_when_overlapping": statistics.median(
                [r["length_ratio"] for r in good]) if good else None,
            "median_api_speed_kmh": statistics.median(speeds) if speeds else None}


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path, default=Path("config/network.json"))
    ap.add_argument("--arcgis", type=Path, default=Path("data/arcgis/rutas_servicio_publico.geojson"))
    ap.add_argument("--osm-stops", type=Path, default=Path("data/osm/bus_stops.json"))
    ap.add_argument("--osm-aerialways", type=Path, default=Path("data/osm/aerialways.json"))
    ap.add_argument("--socobuses-feed", type=Path,
                    help="Directory with the Socobuses experimental GTFS (optional)")
    ap.add_argument("--manual-routes", type=Path, default=Path("config/manual_routes.json"))
    ap.add_argument("--reference-points", type=Path,
                    default=Path("data/socobuses/reference_point_locations.csv"))
    ap.add_argument("--routing-cache", type=Path, default=Path("data/routing/graphhopper_bridges.json"))
    ap.add_argument("--output", type=Path, default=Path("build/gtfs"))
    ap.add_argument("--report", type=Path, default=Path("build/report"))
    ap.add_argument("--start-date", type=date.fromisoformat, required=True)
    ap.add_argument("--end-date", type=date.fromisoformat, required=True)
    a = ap.parse_args()
    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    feed, report = Feed(), []
    skip = set()
    socobuses_from_api = bool(a.socobuses_feed and merge_socobuses(feed, cfg, a.socobuses_feed, report))
    if socobuses_from_api:
        skip.add("SOCOBUSES")
    router = Router(os.environ.get("GRAPHHOPPER_URL", ""), a.routing_cache)
    recon = reconstruct_all(a.arcgis, router)
    calibration = None
    speed_kmh, speed_source = cfg["bus"]["average_speed_kmh"], "config average_speed_kmh"
    if socobuses_from_api:
        try:
            calibration = calibrate(feed, {k: v[1] for k, v in recon.items() if len(v[1]) > 1},
                                    a.report / "calibration_socobuses.csv")
            if calibration.get("effective_speed_kmh"):
                speed_kmh = calibration["effective_speed_kmh"]
                speed_source = ("calibrated: reconstructed 2016 Socobuses paths vs current "
                                "Socobuses API run times")
        except Exception as exc:  # noqa: BLE001 - report, never break the feed build
            calibration = {"error": repr(exc)[:300]}
    known_stops = load_osm_stops(a.osm_stops) + load_reference_stops(a.reference_points)
    build_arcgis_bus(feed, cfg, recon, known_stops, skip, report, speed_kmh)
    # Manual routes are routed directly on the road network, so they get the real
    # observed bus speed (Socobuses API median), not the reconstruction-corrected one.
    manual_speed = ((calibration or {}).get("median_api_speed_kmh")
                    or cfg["bus"]["average_speed_kmh"])
    build_manual(feed, cfg, a.manual_routes, router, known_stops, manual_speed, report)
    build_cable(feed, cfg, a.osm_aerialways, report)
    router.save()

    out = a.output
    write_csv(out / "agency.txt", ["agency_id", "agency_name", "agency_url", "agency_timezone",
                                   "agency_lang"],
              [{"agency_id": c["agency_id"], "agency_name": c["name"], "agency_url": c["url"],
                "agency_timezone": "America/Bogota", "agency_lang": "es"}
               for c in sorted(feed.agencies.values(), key=lambda c: c["agency_id"])])
    write_csv(out / "routes.txt", ["route_id", "agency_id", "route_short_name", "route_long_name",
                                   "route_desc", "route_type"], feed.routes)
    write_csv(out / "stops.txt", ["stop_id", "stop_name", "stop_lat", "stop_lon"],
              sorted(feed.stops.values(), key=lambda s: s["stop_id"]))
    used_services = {t["service_id"] for t in feed.trips}
    write_csv(out / "trips.txt", ["route_id", "service_id", "trip_id", "trip_headsign",
                                  "direction_id", "shape_id"], feed.trips)
    write_csv(out / "stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id",
                                       "stop_sequence", "shape_dist_traveled", "timepoint"],
              feed.stop_times)
    write_csv(out / "frequencies.txt", ["trip_id", "start_time", "end_time", "headway_secs",
                                        "exact_times"], feed.frequencies)
    used_shapes = {t["shape_id"] for t in feed.trips}
    write_csv(out / "shapes.txt", ["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence",
                                   "shape_dist_traveled"],
              [sh for sh in feed.shapes if sh["shape_id"] in used_shapes])
    generate_calendar(a.start_date, a.end_date, out)
    f = cfg["feed"]
    write_csv(out / "feed_info.txt", ["feed_publisher_name", "feed_publisher_url", "feed_lang",
                                      "feed_start_date", "feed_end_date", "feed_version",
                                      "feed_contact_url"],
              [{"feed_publisher_name": f["publisher_name"], "feed_publisher_url": f["publisher_url"],
                "feed_contact_url": f["publisher_url"] + "/issues",
                "feed_lang": f["lang"], "feed_start_date": a.start_date.strftime("%Y%m%d"),
                "feed_end_date": a.end_date.strftime("%Y%m%d"),
                "feed_version": "experimental-" + date.today().isoformat()}])
    assert used_services <= set(SERVICES)
    fc = cfg.get("fares")
    if fc:
        agency_of = {r["route_id"]: r["agency_id"] for r in feed.routes}
        fare_of = {}
        for rid, vehicle in feed.route_vehicle.items():
            tier = fc["by_vehicle"].get(vehicle)
            if tier and rid in agency_of:
                fare_of[rid] = (agency_of[rid], tier)
        used = sorted(set(fare_of.values()))
        write_csv(out / "fare_attributes.txt", ["fare_id", "price", "currency_type",
                                                "payment_method", "transfers", "agency_id"],
                  [{"fare_id": f"{ag}_{tier}", "price": fc["fares"][tier],
                    "currency_type": fc["currency"], "payment_method": 0, "transfers": 0,
                    "agency_id": ag} for ag, tier in used])
        write_csv(out / "fare_rules.txt", ["fare_id", "route_id"],
                  [{"fare_id": f"{ag}_{tier}", "route_id": rid}
                   for rid, (ag, tier) in sorted(fare_of.items())])

    rep = a.report
    rep.mkdir(parents=True, exist_ok=True)
    built = [r for r in report if r["status"] == "built"]
    by_op = defaultdict(lambda: {"built": 0, "skipped": 0})
    for r in report:
        by_op[r["operator"]]["built" if r["status"] == "built" else "skipped"] += 1
    est = sum(1 for s in feed.stops if s.startswith("est_"))
    summary = {
        "warning": "EXPERIMENTAL: geometry from 2016 municipal data, estimated stops and run "
                   "times, assumed service windows. Not an official timetable.",
        "socobuses_source": "socobuses-api" if socobuses_from_api else "arcgis-2016",
        "routes_built": len(built), "routes_skipped": len(report) - len(built),
        "arcgis_confidence": {c: sum(1 for r in built if r.get("confidence") == c)
                              for c in ("high", "medium", "low")},
        "by_operator": by_op, "agencies": len(feed.agencies), "routes": len(feed.routes),
        "trips": len(feed.trips), "stops": len(feed.stops),
        "stops_estimated": est, "stops_osm": sum(1 for s in feed.stops if s.startswith("osm_")),
        "stops_socobuses_located": sum(1 for s in feed.stops if s.startswith("socobuses:ref_")),
        "calibration": calibration,
        "bus_speed_kmh": speed_kmh, "bus_speed_source": speed_source,
        "routing": {"graphhopper": bool(router.base), "cache_entries": len(router.cache),
                    "calls": router.calls, "failures": router.failures},
        "assumptions": {"bus": cfg["bus"], "cable": cfg["cable"]["source_note"]},
    }
    (rep / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                                      encoding="utf-8")
    write_csv(rep / "routes.csv", ["operator", "ruta", "name", "source", "status", "route_id",
                                   "vehicle", "confidence", "bridged_share", "length_m", "run_time_min", "headway_min",
                                   "headway_source", "stops_known", "stops_estimated", "features",
                                   "parts", "gaps_routed", "gaps_straight", "closure_m", "gaps_m"],
              [{**r, "gaps_m": " ".join(f"{g}{'r' if h.endswith('routed') else 's'}"
                                        for g, h in r.get("gaps_m", []))} for r in report])
    print(json.dumps({k: v for k, v in summary.items() if k != "assumptions"}, indent=2,
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
