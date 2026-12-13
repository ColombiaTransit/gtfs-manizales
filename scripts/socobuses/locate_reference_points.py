#!/usr/bin/env python3
"""Locate Socobuses reference points by trilateration on the nearest-point API.

getNearestReferencePointByPosition returns, for a query position, the nearest
reference point and its distance. The distance is planar in degrees
(sqrt(dlat^2 + dlon^2)); the verification step checks that assumption.

1. Sample the cached route geometries every --spacing-m metres and ask for the
   nearest reference point (finds an initial hit for most points).
2. For every reference point used by a route, query extra positions on the
   circle around its best hit until at least 3 non-collinear circles agree.
3. Solve least squares for the location, then query the solution itself:
   a correct location returns the same ID at (near) zero distance.

All API answers are cached (resumable). Output: CSV with id, name, lat, lon,
verification distance in metres, number of circles and status.
"""
import argparse
import csv
import json
import math
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE = "https://socobuses.co"
M_PER_DEG = 111195.0


def hav_m(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(min(1.0, h)))


class Api:
    def __init__(self, cache_path, delay, budget):
        self.cache_path = cache_path
        self.cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
        self.delay, self.budget, self.calls = delay, budget, 0
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": "ColombiaTransit-gtfs-manizales/1.0 (research, limited)",
                               "Accept": "application/json", "X-Requested-With": "XMLHttpRequest",
                               "Referer": BASE + "/routes"})
        self.ready = False

    def _init(self):
        page = self.s.get(BASE + "/routes", timeout=30)
        page.raise_for_status()
        csrf = BeautifulSoup(page.text, "html.parser").find("meta", attrs={"name": "csrf-token"})
        if csrf:
            self.s.headers["X-CSRF-TOKEN"] = csrf.get("content", "")
        self.ready = True

    def nearest(self, lat, lon):
        key = f"{lat:.6f},{lon:.6f}"
        if key in self.cache:
            return self.cache[key]
        if self.calls >= self.budget:
            raise TimeoutError("request budget used")
        if not self.ready:
            self._init()
        time.sleep(self.delay)
        self.calls += 1
        r = self.s.post(BASE + "/site/routes/getNearestReferencePointByPosition",
                        json={"latitute": round(lat, 6), "longitude": round(lon, 6)}, timeout=30)
        if r.status_code in (403, 429):
            raise TimeoutError(f"HTTP {r.status_code}")
        r.raise_for_status()
        n = (r.json() or {}).get("nearestReferencePoint") or {}
        val = [n.get("referencePointId"), n.get("distance")] if n else None
        self.cache[key] = val
        if self.calls % 50 == 0:
            self.save()
        return val

    def save(self):
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(self.cache))


def samples_along(coords, spacing_m):
    out = [coords[0]]
    carry = 0.0
    for a, b in zip(coords, coords[1:]):
        seg = hav_m(a, b)
        if seg > 2000:
            out.append(b)
            carry = 0
            continue
        pos = spacing_m - carry
        while pos <= seg:
            t = pos / seg
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
            pos += spacing_m
        carry = (carry + seg) % spacing_m
    return out


def solve(circles):
    """Least squares point from circles [(lat, lon, r_deg)] (planar degrees)."""
    if len(circles) < 3:
        return None
    x0, y0, r0 = circles[0]
    A, b = [], []
    for x, y, r in circles[1:]:
        A.append((2 * (x - x0), 2 * (y - y0)))
        b.append(r0 ** 2 - r ** 2 + x ** 2 - x0 ** 2 + y ** 2 - y0 ** 2)
    s11 = sum(a[0] * a[0] for a in A)
    s12 = sum(a[0] * a[1] for a in A)
    s22 = sum(a[1] * a[1] for a in A)
    t1 = sum(a[0] * v for a, v in zip(A, b))
    t2 = sum(a[1] * v for a, v in zip(A, b))
    det = s11 * s22 - s12 * s12
    if abs(det) < 1e-18:
        return None
    x, y = (s22 * t1 - s12 * t2) / det, (s11 * t2 - s12 * t1) / det
    for _ in range(10):  # Gauss-Newton refinement on the true circle equations
        j11 = j12 = j22 = g1 = g2 = 0.0
        for cx, cy, r in circles:
            d = math.hypot(x - cx, y - cy) or 1e-12
            res = d - r
            jx, jy = (x - cx) / d, (y - cy) / d
            j11 += jx * jx
            j12 += jx * jy
            j22 += jy * jy
            g1 += jx * res
            g2 += jy * res
        det = j11 * j22 - j12 * j12
        if abs(det) < 1e-24:
            break
        dx, dy = (j22 * g1 - j12 * g2) / det, (j11 * g2 - j12 * g1) / det
        x, y = x - dx, y - dy
        if math.hypot(dx, dy) < 1e-9:
            break
    return x, y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--details", type=Path, default=Path("output/route_details.json"))
    ap.add_argument("--cache", type=Path, default=Path("cache/nearest_reference.json"))
    ap.add_argument("--output", type=Path, default=Path("data/socobuses/reference_point_locations.csv"))
    ap.add_argument("--spacing-m", type=float, default=200)
    ap.add_argument("--max-requests", type=int, default=1800)
    ap.add_argument("--delay", type=float, default=1.0)
    a = ap.parse_args()
    if a.delay < 1.0:
        ap.error("delay must be >= 1 s")
    details = json.loads(a.details.read_text(encoding="utf-8"))
    names, coords_by_route, seeds = {}, {}, {}
    for key, item in details.items():
        route = item.get("getRouteById") or {}
        refs = sorted(route.get("referencePoints") or [], key=lambda x: x.get("sequence", 0))
        for ref in refs:
            names[ref["referencePointId"]] = ref.get("name")
        pts = []
        for loc in sorted(route.get("locations") or [], key=lambda x: x.get("sequence", 0)):
            try:
                lat, lon = float(loc["latitude"]), float(loc["longitude"])
            except (KeyError, TypeError, ValueError):
                continue
            if 4.5 < lat < 6 and -76 < lon < -74:
                pts.append((lat, lon))
        if len(pts) > 1:
            coords_by_route[key] = pts
            # expected position by sequence (proportional along geometry): search seed
            for i, ref in enumerate(refs):
                j = round(i * (len(pts) - 1) / max(1, len(refs) - 1))
                seeds.setdefault(ref["referencePointId"], []).append(pts[j])
    api = Api(a.cache, a.delay, a.max_requests)
    hits = {}  # ref id -> list of (lat, lon, dist_deg)
    stopped = None

    def record(lat, lon):
        res = api.nearest(lat, lon)
        if res and res[0] is not None and res[1] is not None:
            hits.setdefault(res[0], []).append((lat, lon, float(res[1])))
        return res

    try:
        # 1. coarse sampling, round-robin over routes so a cut-off still covers all
        queues = [samples_along(c, a.spacing_m) for _, c in sorted(coords_by_route.items())]
        seen = set()
        while any(queues):
            for q in queues:
                if q:
                    lat, lon = q.pop(0)
                    k = (round(lat / 0.0018), round(lon / 0.0018))
                    if k not in seen:
                        seen.add(k)
                        record(lat, lon)
        # 2. refine every used reference point
        for rid in sorted(names):
            for ring in (0, 1):
                own = hits.get(rid, [])
                if not own:
                    break
                if len({(round(x, 6), round(y, 6)) for x, y, _ in own}) >= 4:
                    break
                bx, by, bd = min(own, key=lambda h: h[2])
                r = max(bd, 0.0003)
                for k in range(3):
                    ang = math.radians(90 * ring + 120 * k + 30)
                    record(bx + r * math.cos(ang), by + r * math.sin(ang))
                    record(bx + r * 0.5 * math.cos(ang), by + r * 0.5 * math.sin(ang))
        # 3. unresolved points: search from expected positions, then wider rings
        def resolved(rid):
            own = {(round(x, 6), round(y, 6)) for x, y, _ in hits.get(rid, [])}
            return len(own) >= 4
        for rid in sorted(names):
            if resolved(rid):
                continue
            if not hits.get(rid):
                for sx, sy in seeds.get(rid, [])[:3]:
                    for dx, dy in ((0, 0), (0.0015, 0), (-0.0015, 0), (0, 0.0015), (0, -0.0015)):
                        record(sx + dx, sy + dy)
                        if hits.get(rid):
                            break
                    if hits.get(rid):
                        break
            for factor in (0.3, 0.7, 1.3):
                if resolved(rid) or not hits.get(rid):
                    break
                bx, by, bd = min(hits[rid], key=lambda h: h[2])
                r = max(bd, 0.0002) * factor
                for k in range(6):
                    ang = math.radians(60 * k + 15)
                    record(bx + r * math.cos(ang), by + r * math.sin(ang))
    except TimeoutError as exc:
        stopped = str(exc)
    rows = []
    for rid in sorted(names):
        own = hits.get(rid, [])
        uniq = list({(round(x, 6), round(y, 6)): (x, y, d) for x, y, d in own}.values())
        sol = solve(uniq)
        row = {"reference_point_id": rid, "name": names[rid], "lat": "", "lon": "",
               "circles": len(uniq), "check_distance_m": "", "status": "no hits"}
        if sol:
            row.update({"lat": round(sol[0], 6), "lon": round(sol[1], 6)})
            try:
                chk = api.nearest(*sol)
                if chk and chk[0] == rid:
                    dist_m = float(chk[1]) * M_PER_DEG
                    row["check_distance_m"] = round(dist_m, 1)
                    row["status"] = "verified" if dist_m <= 5 else "approximate"
                else:
                    row["status"] = f"check returned {chk[0] if chk else None}"
            except TimeoutError as exc:
                stopped = stopped or str(exc)
                row["status"] = "unverified (budget)"
        elif uniq:
            row["status"] = f"too few circles ({len(uniq)})"
        rows.append(row)
    api.save()
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    summary = {"reference_points_used_by_routes": len(names), "api_calls_this_run": api.calls,
               "cached_queries": len(api.cache), "stopped": stopped,
               "status": {s: sum(1 for r in rows if r["status"] == s)
                          for s in sorted({r["status"] for r in rows})}}
    (a.output.parent / "reference_point_locations.summary.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
