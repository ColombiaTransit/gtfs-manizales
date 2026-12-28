"""Offline inventory of a Manizales GTFS ZIP; does not create realtime data."""
import argparse
import collections
import csv
import hashlib
import io
import json
from pathlib import Path
import zipfile


def audit(path):
    path = Path(path)
    with zipfile.ZipFile(path) as archive:
        def rows(name):
            with archive.open(name + ".txt") as source:
                return list(csv.DictReader(io.TextIOWrapper(source, encoding="utf-8-sig")))
        routes = rows("routes")
        trips = rows("trips")
        frequencies = rows("frequencies")
        route_ids = {r["route_id"] for r in routes}
        trip_ids = {t["trip_id"] for t in trips}
        return {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "counts": {name: len(rows(name)) for name in (
                "agency", "routes", "trips", "stops", "stop_times", "shapes",
                "frequencies", "calendar", "calendar_dates")},
            "route_types": dict(sorted(collections.Counter(r["route_type"] for r in routes).items())),
            "routes_by_agency": dict(sorted(collections.Counter(r["agency_id"] for r in routes).items())),
            "socobuses_route_ids": sorted(r["route_id"] for r in routes if r["agency_id"] == "socobuses"),
            "cable_route_ids": sorted(r["route_id"] for r in routes if r["agency_id"] == "cable"),
            "frequency_exact_times": dict(sorted(collections.Counter(f.get("exact_times", "") for f in frequencies).items())),
            "unmatched_trip_route_ids": sorted({t["route_id"] for t in trips} - route_ids),
            "unmatched_frequency_trip_ids": sorted({f["trip_id"] for f in frequencies} - trip_ids),
            "feed_info": rows("feed_info"),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.zip), ensure_ascii=False, indent=2))
