#!/usr/bin/env python3
"""Snapshot open source data for the Manizales urban network into data/.

Sources:
- ArcGIS Online item 54eeb145d33a4033995bc61a0c35c436 "Rutas Servicio Publico"
  (Geoportal Alcaldía de Manizales): all features as WGS84 GeoJSON plus layer
  and item metadata (including licence text).
- OpenStreetMap via Overpass (ODbL): bus route relations with geometry, bus
  stops/platforms, and aerialway lines and stations in Manizales/Villamaría.

Raw source snapshots only. Nothing here is GTFS-approved; the network builder
decides what to use. A source that fails keeps its previous snapshot and is
reported in data/manifest.json.
"""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

ITEM_ID = "54eeb145d33a4033995bc61a0c35c436"
KNOWN_ROUTE_LAYER = ("https://services6.arcgis.com/PtpS85InlUyG2Gqs/arcgis/rest/services/"
                     "Rutas_Servicio_Publico/FeatureServer/0")
OVERPASS = ("https://overpass-api.de/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter")
# Manizales + Villamaría urban areas (south, west, north, east).
# named_places: landmarks on manually described routes (config/manual_routes.json).
BBOX = (5.00, -75.58, 5.12, -75.42)
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "ColombiaTransit-gtfs-manizales/1.0 (source snapshot)"})


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_json(url, params=None, timeout=60):
    last = None
    for attempt in range(4):
        try:
            r = SESSION.get(url, params=params, timeout=timeout)
            r.raise_for_status()
            obj = r.json()
            if isinstance(obj, dict) and "error" in obj:
                raise RuntimeError(str(obj["error"]))
            return obj
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            last = exc
            time.sleep(2 ** attempt)
    raise RuntimeError(f"{url}: {last}")


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                    encoding="utf-8")


def snapshot_arcgis(out):
    item = get_json(f"https://www.arcgis.com/sharing/rest/content/items/{ITEM_ID}", {"f": "json"})
    url = (item.get("url") or "").rstrip("/")
    if not url or not urlparse(url).hostname.endswith("arcgis.com"):
        url = KNOWN_ROUTE_LAYER
    if not url.split("/")[-1].isdigit():
        url += "/0"
    layer = get_json(url, {"f": "json"})
    ids = sorted(get_json(url + "/query", {"f": "json", "where": "1=1",
                                           "returnIdsOnly": "true"}).get("objectIds") or [])
    features = []
    for i in range(0, len(ids), 100):
        batch = get_json(url + "/query", {"f": "geojson", "outFields": "*", "outSR": "4326",
                                          "returnGeometry": "true",
                                          "objectIds": ",".join(map(str, ids[i:i + 100]))})
        features.extend(batch.get("features") or [])
    if len(features) != len(ids):
        raise RuntimeError(f"incomplete: expected {len(ids)} features, got {len(features)}")
    features.sort(key=lambda f: f.get("id") or 0)
    write(out / "arcgis" / "rutas_servicio_publico.geojson",
          {"type": "FeatureCollection", "features": features})
    keep = ("title", "snippet", "description", "licenseInfo", "accessInformation", "owner",
            "created", "modified", "tags", "url")
    write(out / "arcgis" / "rutas_servicio_publico.meta.json", {
        "item_id": ITEM_ID, "layer_url": url, "retrieved_at": now(),
        "item": {k: item.get(k) for k in keep},
        "layer": {k: layer.get(k) for k in ("name", "geometryType", "fields", "editingInfo",
                                            "copyrightText", "description")},
    })
    return {"layer_url": url, "features": len(features)}


def overpass(query):
    last = None
    for endpoint in OVERPASS:
        for attempt in range(2):
            try:
                r = SESSION.post(endpoint, data={"data": query}, timeout=240)
                r.raise_for_status()
                try:
                    obj = r.json()
                except ValueError:
                    raise ValueError(f"{endpoint} HTTP {r.status_code}: {r.text[:300]!r}")
                obj.pop("osm3s", None)
                return obj
            except (requests.RequestException, ValueError) as exc:
                last = exc
                time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"overpass: {last}")


def snapshot_osm(out):
    s, w, n, e = BBOX
    bbox = f"{s},{w},{n},{e}"
    queries = {
        "bus_routes": f"""[out:json][timeout:180];
relation["type"="route"]["route"~"^(bus|minibus|share_taxi|trolleybus)$"]({bbox});
out body geom;""",
        "bus_stops": f"""[out:json][timeout:120];
(node["highway"="bus_stop"]({bbox});
 node["public_transport"~"^(platform|stop_position)$"]({bbox});
 way["public_transport"="platform"]({bbox}););
out body center;""",
        "named_places": f"""[out:json][timeout:120];
nwr["name"~"Florida|Verl[oó]n|San Marcel|Parque del Agua|Pintucales|Tronio|Batall[oó]n|Alberto Mendoza|Bernardo Arango|El Retiro|Terminal de Transportes",i]({bbox});
out center tags;""",
        "aerialways": f"""[out:json][timeout:120];
(way["aerialway"]({bbox});
 node["aerialway"="station"]({bbox});
 way["aerialway"="station"]({bbox});
 relation["route"="aerialway"]({bbox}););
out body geom;""",
    }
    result = {}
    for name, query in queries.items():
        obj = overpass(query)
        obj["elements"].sort(key=lambda el: (el["type"], el["id"]))
        write(out / "osm" / f"{name}.json", obj)
        result[name] = len(obj["elements"])
    (out / "osm" / "LICENSE.md").write_text(
        "Data in this folder © OpenStreetMap contributors, available under the Open Database "
        "License (ODbL) 1.0: https://www.openstreetmap.org/copyright\n", encoding="utf-8")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=Path("data"))
    ap.add_argument("--only", choices=["arcgis", "osm"])
    a = ap.parse_args()
    manifest_path = a.output / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    failures = 0
    for name, fn in (("arcgis", snapshot_arcgis), ("osm", snapshot_osm)):
        if a.only and a.only != name:
            continue
        try:
            manifest[name] = {"status": "ok", "retrieved_at": now(), **fn(a.output)}
        except Exception as exc:  # keep previous snapshot, record error
            failures += 1
            prev = manifest.get(name, {})
            manifest[name] = {**prev, "status": "error", "error": str(exc)[:500],
                              "attempted_at": now()}
        print(name, json.dumps(manifest[name], ensure_ascii=False))
    write(manifest_path, manifest)
    if failures == len([n for n in ("arcgis", "osm") if not a.only or a.only == n]):
        raise SystemExit("all sources failed")


if __name__ == "__main__":
    main()
