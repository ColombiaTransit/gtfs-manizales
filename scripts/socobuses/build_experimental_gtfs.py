#!/usr/bin/env python3
"""EXPERIMENTAL GTFS schedule: synthetic stop positions and service windows.

Never publish this feed as an observed timetable. Route reference points are
landmarks, not confirmed boarding stops. Geometry-based positions are estimates.
"""
import argparse
import csv
import json
from datetime import date
from pathlib import Path

from build_calendar import generate as generate_calendar
from build_gtfs import route_identity


def save(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def hhmm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}:00"


def as_interval(value):
    try:
        number = int(value)
        return number if 1 <= number <= 240 else None
    except (TypeError, ValueError):
        return None


SERVICE_WINDOWS = {"WEEKDAY": (270, 1350), "SATURDAY": (360, 1260), "SUNDAY_HOLIDAY": (360, 1260)}
HOURS_SOURCE = "https://socobuses.com/tourist?language=EN"

def _hav(a, b):
    import math
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(min(1.0, h)))


def _cum(coords):
    out = [0.0]
    for a, b in zip(coords, coords[1:]):
        out.append(out[-1] + _hav(a, b))
    return out


def _projections(pt, coords, cum, max_m):
    """[(along_m, dist_m, (lat, lon))] of pt on each segment within max_m."""
    import math
    lat0 = pt[0]
    kx = 111320 * math.cos(math.radians(lat0))
    out = []
    for i in range(1, len(coords)):
        a, b = coords[i - 1], coords[i]
        ax, ay = a[1] * kx, a[0] * 110540
        bx, by = b[1] * kx, b[0] * 110540
        px, py = pt[1] * kx, pt[0] * 110540
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        t = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
        d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
        if d <= max_m:
            out.append((cum[i - 1] + t * (cum[i] - cum[i - 1]), d,
                        (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))))
    return out


def _point_at(coords, cum, along):
    for i in range(1, len(coords)):
        if cum[i] >= along:
            seg = cum[i] - cum[i - 1]
            t = 0 if seg == 0 else (along - cum[i - 1]) / seg
            a, b = coords[i - 1], coords[i]
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
    return coords[-1]


ON_STREET_M = 30     # located point used as-is when this close to the shape
MAX_PROJECT_M = 150  # landmark farther than this from the shape: treat as unlocated


def load_locations(path):
    """Reference point locations from locate_reference_points.py (verified or approximate)."""
    if not path or not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        return {str(r["reference_point_id"]): (float(r["lat"]), float(r["lon"]))
                for r in csv.DictReader(f)
                if r["status"] in ("verified", "approximate") and r["lat"] and r["lon"]}


def build(source, output, start, end, locations_path=None):
    details = json.loads(source.read_text(encoding="utf-8"))
    located = load_locations(locations_path)
    seen_stops = set()
    projected = {}  # ref id -> [(point, stop_id)] stops projected onto shapes
    stops, trips, times, frequencies, routes, shapes, audit = [], [], [], [], [], [], []
    seen_lines = set()
    services = [("WEEKDAY", "mondayToFridayTimeRoute"),
                ("SATURDAY", "saturdayTimeRoute"),
                ("SUNDAY_HOLIDAY", "sundayAndHolidaysTimeRoute")]
    for key, response in sorted(details.items(), key=lambda item: int(item[0])):
        route = response.get("getRouteById") or {}
        if not route:
            continue
        rid = str(route.get("routeId", key))
        number = str(route.get("routeNumber") or rid)
        geom = sorted(route.get("locations") or [], key=lambda x: x.get("sequence", 0))
        coords = []
        for point in geom:
            try:
                lat, lon = float(point["latitude"]), float(point["longitude"])
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    coords.append((lat, lon))
            except (KeyError, ValueError, TypeError):
                pass
        if len(coords) < 2:
            audit.append({"route_id": rid, "issue": "skipped: insufficient geometry"})
            continue
        refs = sorted(route.get("referencePoints") or [], key=lambda x: x.get("sequence", 0))
        if len(refs) < 2:
            audit.append({"route_id": rid, "issue": "skipped: insufficient reference points"})
            continue
        route_name = f'{route.get("startControl") or ""} - {route.get("endControl") or ""}'.strip(" -")
        line_id, direction_id = route_identity(number)
        if line_id not in seen_lines:
            routes.append({"route_id": line_id, "agency_id": "socobuses",
                           "route_short_name": line_id, "route_long_name": "",
                           "route_type": 3})
            seen_lines.add(line_id)
        for i, (lat, lon) in enumerate(coords):
            shapes.append({"shape_id": f"shape_{rid}", "shape_pt_lat": lat,
                           "shape_pt_lon": lon, "shape_pt_sequence": i + 1})
        controls = [(i, int(p["timeDifference"])) for i, p in enumerate(refs)
                    if str(p.get("type")) == "1" and as_interval(p.get("timeDifference")) is not None]
        if not controls:
            audit.append({"route_id": rid, "issue": "no positive type-1 timing controls"})
            continue
        if any(b[1] < a[1] for a, b in zip(controls, controls[1:])):
            audit.append({"route_id": rid, "issue": "nonmonotonic source timing controls"})
            continue
        checkpoints = [(0, 0)] + [(i, value) for i, value in controls if i > 0]
        # A source may append an untimed waypoint AFTER its explicitly named
        # destination. Trim only when the final positive type-1 checkpoint is
        # that named destination; never infer a missing destination time.
        if checkpoints[-1][0] != len(refs) - 1:
            terminal_idx = checkpoints[-1][0]
            terminal = refs[terminal_idx]
            if (str(terminal.get("type")) == "1"
                    and str(terminal.get("name") or "").strip().casefold()
                    == str(route.get("endControl") or "").strip().casefold()
                    and str(route.get("endControl") or "").strip()):
                audit.append({"route_id": rid, "issue": (
                    f"trimmed {len(refs)-terminal_idx-1} untimed references after "
                    "named destination; no end-time extrapolation")})
                refs = refs[:terminal_idx + 1]
        if checkpoints[-1][0] != len(refs) - 1:
            audit.append({"route_id": rid, "issue": f"last reference point has no timing checkpoint; last timed index={checkpoints[-1][0]+1}/{len(refs)}, last timed minute={checkpoints[-1][1]}; excluded pending source verification"})
            continue
        if any(b[1] < a[1] for a, b in zip(checkpoints, checkpoints[1:])):
            audit.append({"route_id": rid, "issue": "nonmonotonic timing checkpoints"})
            continue
        offsets, emitted = [], []  # emitted: (ref index, stop_id)
        for i in range(len(refs)):
            left = max((p for p in checkpoints if p[0] <= i), key=lambda p: p[0])
            right = min((p for p in checkpoints if p[0] >= i), key=lambda p: p[0])
            offset = left[1] if left[0] == right[0] else round(
                left[1] + (right[1] - left[1]) * (i - left[0]) / (right[0] - left[0]))
            offsets.append(offset)
        # Place stops: located reference points on (or projected onto) the
        # shape, others interpolated along the shape between located neighbours.
        cum = _cum(coords)
        cand = [i for i in range(len(refs)) if str(refs[i].get("type")) != "3"]
        along, place, prev = {}, {}, -1.0
        for i in cand:
            ref_id = str(refs[i].get("referencePointId"))
            if ref_id not in located:
                continue
            projs = _projections(located[ref_id], coords, cum, MAX_PROJECT_M)
            ahead = [x for x in projs if x[0] >= prev]
            if not ahead:
                continue
            first = min(x[0] for x in ahead)  # earliest pass along the shape ...
            same_pass = [x for x in ahead if x[0] <= first + 2 * MAX_PROJECT_M]
            best = min(same_pass, key=lambda x: x[1])  # ... and its closest point
            along[i], prev = best[0], best[0]
            place[i] = ("as_is", located[ref_id]) if best[1] <= ON_STREET_M else ("projected", best[2])
        known = sorted(along)
        for i in cand:
            if i in along:
                continue
            left = max((k for k in known if k < i), default=None)
            right = min((k for k in known if k > i), default=None)
            lo = (left, along[left]) if left is not None else (0, 0.0)
            hi = (right, along[right]) if right is not None else (len(refs) - 1, cum[-1])
            frac = 0 if hi[0] == lo[0] else (i - lo[0]) / (hi[0] - lo[0])
            along[i] = lo[1] + frac * (hi[1] - lo[1])
            place[i] = ("interpolated", _point_at(coords, cum, along[i]))
        for i in cand:
            ref_id = str(refs[i].get("referencePointId"))
            kind, (lat, lon) = place[i]
            if kind == "as_is":
                stop_id = f"ref_{ref_id}"  # real location, shared between routes
            elif kind == "projected":
                reuse = [sid for pt, sid in projected.get(ref_id, []) if _hav(pt, (lat, lon)) <= 30]
                if reuse:
                    stop_id = reuse[0]
                else:
                    stop_id = f"ref_{ref_id}_{len(projected.get(ref_id, [])) + 1}"
                    projected.setdefault(ref_id, []).append(((lat, lon), stop_id))
            else:
                stop_id = f"{rid}_{i+1}"  # estimated position
            emitted.append((i, stop_id))
            if stop_id not in seen_stops:
                seen_stops.add(stop_id)
                stops.append({"stop_id": stop_id,
                              "stop_name": str(refs[i].get("name") or f"Reference {i+1}"),
                              "stop_lat": round(lat, 6), "stop_lon": round(lon, 6)})
        for service_id, field in services:
            interval = as_interval(route.get(field))
            if interval is None:
                audit.append({"route_id": rid, "issue": f"no valid interval: {field}"})
                continue
            window_start, window_end = SERVICE_WINDOWS[service_id]
            trip_id = f"{rid}_{service_id}_template"
            trips.append({"route_id": line_id, "service_id": service_id,
                          "trip_id": trip_id, "shape_id": f"shape_{rid}",
                          "direction_id": direction_id if direction_id is not None else "",
                          "trip_headsign": route.get("endControl") or ""})
            for seq_no, (i, stop_id) in enumerate(emitted, 1):
                t = hhmm(window_start + offsets[i])
                times.append({"trip_id": trip_id, "arrival_time": t, "departure_time": t,
                              "stop_id": stop_id, "stop_sequence": seq_no})
            frequencies.append({"trip_id": trip_id, "start_time": hhmm(window_start),
                                "end_time": hhmm(window_end), "headway_secs": interval * 60,
                                "exact_times": 0})
    save(output / "agency.txt", ["agency_id", "agency_name", "agency_url", "agency_timezone"],
         [{"agency_id": "socobuses", "agency_name": "Socobuses",
           "agency_url": "https://socobuses.co", "agency_timezone": "America/Bogota"}])
    save(output / "routes.txt", ["route_id", "agency_id", "route_short_name", "route_long_name", "route_type"], routes)
    save(output / "shapes.txt", ["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"], shapes)
    save(output / "stops.txt", ["stop_id", "stop_name", "stop_lat", "stop_lon"], stops)
    save(output / "trips.txt", ["route_id", "service_id", "trip_id", "shape_id", "direction_id", "trip_headsign"], trips)
    save(output / "stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"], times)
    save(output / "frequencies.txt", ["trip_id", "start_time", "end_time", "headway_secs", "exact_times"], frequencies)
    generate_calendar(start, end, output)
    save(output.parent / "research" / "estimated_schedule_issues.csv", ["route_id", "issue"], audit)
    (output.parent / "research" / "frequency_windows.json").write_text(
        json.dumps({"source": HOURS_SOURCE, "windows": {
            service: {"start": hhmm(a), "end": hhmm(b)}
            for service, (a, b) in SERVICE_WINDOWS.items()},
            "note": "Official general hours; route-specific departure windows are experimental."
        }, indent=2), encoding="utf-8")
    (output.parent / "research" / "ESTIMATES_README.txt").write_text(
        "EXPERIMENTAL ONLY - DO NOT PUBLISH. All stop coordinates are estimated from route geometry "
        "by relative sequence position, not actual stop locations. Reference points may not be stops. "
        "Time differences are interpreted as cumulative minutes and interpolated between checkpoints. "
        "Daytype windows follow official general hours at https://socobuses.com/tourist?language=EN; applying them to individual departures remains experimental. "
        "Intervals are interpreted as minutes but are not verified. Calendar holiday operation is assumed. "
        "Routes with missing geometry or invalid timing checkpoints are excluded.\n",
        encoding="utf-8")
    print(json.dumps({"routes": len(routes), "stops": len(stops),
                      "located_stops": sum(1 for x in stops if x["stop_id"].startswith("ref_")),
                      "template_trips": len(trips), "frequency_entries": len(frequencies),
                      "issues": len(audit)}, indent=2))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--output", type=Path, default=Path("output/experimental_gtfs"))
    p.add_argument("--start-date", required=True)
    p.add_argument("--end-date", required=True)
    p.add_argument("--locations", type=Path,
                   default=Path("data/socobuses/reference_point_locations.csv"),
                   help="Located reference points; unlocated ones keep proportional placement")
    args = p.parse_args()
    build(args.source, args.output, date.fromisoformat(args.start_date),
          date.fromisoformat(args.end_date), args.locations)


if __name__ == "__main__":
    main()
