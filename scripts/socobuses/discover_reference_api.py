#!/usr/bin/env python3
"""Describe the structure of the Socobuses reference-point endpoints.

Writes field names and two example records for getPointsReference and for a
few getNearestReferencePointByPosition calls (positions taken from cached
route geometry), so the stop-location method can be chosen on evidence.
"""
import argparse
import json
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE = "https://socobuses.co"


def structure(obj, depth=0):
    if depth > 4:
        return "..."
    if isinstance(obj, dict):
        return {k: structure(v, depth + 1) for k, v in obj.items()}
    if isinstance(obj, list):
        return [structure(obj[0], depth + 1)] if obj else []
    return type(obj).__name__


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--details", type=Path, default=Path("output/route_details.json"))
    ap.add_argument("--output", type=Path, default=Path("reports/socobuses/api_structure.json"))
    a = ap.parse_args()
    s = requests.Session()
    s.headers.update({"User-Agent": "ColombiaTransit-gtfs-manizales/1.0 (research, limited)",
                      "Accept": "application/json", "X-Requested-With": "XMLHttpRequest",
                      "Referer": BASE + "/routes"})
    page = s.get(BASE + "/routes", timeout=30)
    page.raise_for_status()
    csrf = BeautifulSoup(page.text, "html.parser").find("meta", attrs={"name": "csrf-token"})
    if csrf:
        s.headers["X-CSRF-TOKEN"] = csrf.get("content", "")
    refs = s.get(BASE + "/site/routes/getPointsReference", timeout=30).json()
    ref_list = next((v for v in refs.values() if isinstance(v, list)), []) if isinstance(refs, dict) else refs
    details = json.loads(a.details.read_text(encoding="utf-8"))
    route = next(iter(details.values())).get("getRouteById") or {}
    locs = sorted(route.get("locations") or [], key=lambda x: x.get("sequence", 0))
    samples = [locs[i] for i in range(0, len(locs), max(1, len(locs) // 5))][:5]
    nearest = []
    for loc in samples:
        time.sleep(1.2)
        r = s.post(BASE + "/site/routes/getNearestReferencePointByPosition",
                   json={"latitute": float(loc["latitude"]), "longitude": float(loc["longitude"])},
                   timeout=30)
        try:
            body = r.json()
        except ValueError:
            body = {"non_json": r.text[:200]}
        nearest.append({"query": {"lat": loc["latitude"], "lon": loc["longitude"]},
                        "status": r.status_code, "response": body})
    out = {
        "getPointsReference": {"count": len(ref_list), "structure": structure(refs),
                               "examples": ref_list[:2]},
        "getNearestReferencePointByPosition": {"structure": structure(nearest[0]["response"])
                                               if nearest else None,
                                               "examples": nearest[:3]},
        "getRouteById_referencePoints": {"structure": structure(route.get("referencePoints") or []),
                                         "examples": (route.get("referencePoints") or [])[:2]},
        "getRouteById_keys": sorted(route.keys()),
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1)[:4000])


if __name__ == "__main__":
    main()
