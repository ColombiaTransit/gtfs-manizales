#!/usr/bin/env python3
"""Inventory ArcGIS sources that may hold Manizales transit data.

- ArcGIS Online items owned by the municipality (owner alcaldiamanizales) and
  keyword searches (rutas, paraderos, transporte) around Manizales;
- the municipal ArcGIS Server (sig.manizales.gov.co), folders and services.

For every feature/map service: layer names, geometry type, feature count and
last edit date. Inventory only; no features are downloaded.
"""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

S = requests.Session()
S.headers.update({"User-Agent": "ColombiaTransit-gtfs-manizales/1.0 (catalog)"})
SEARCH = "https://www.arcgis.com/sharing/rest/search"
QUERIES = [
    "owner:alcaldiamanizales",
    "manizales ruta",
    "manizales rutas transporte",
    "manizales paraderos",
    "manizales transporte publico",
    "manizales SETP",
    "villamaria rutas",
]
MUNICIPAL = "https://sig.manizales.gov.co/wadmzl/rest/services"
KEYWORDS = ("ruta", "parad", "transp", "movil", "bus", "setp", "cable", "vial")


def get(url, params=None, timeout=60):
    for attempt in range(3):
        try:
            r = S.get(url, params={**(params or {}), "f": "json"}, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError):
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


def ts(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).date().isoformat() if ms else None


def describe_service(url):
    svc = get(url)
    layers = []
    for lyr in (svc.get("layers") or []) + (svc.get("tables") or []):
        entry = {"id": lyr.get("id"), "name": lyr.get("name")}
        try:
            info = get(f"{url}/{lyr['id']}")
            entry["geometry"] = info.get("geometryType")
            entry["last_edit"] = ts((info.get("editingInfo") or {}).get("lastEditDate"))
            entry["fields"] = [f["name"] for f in info.get("fields") or []][:30]
            cnt = get(f"{url}/{lyr['id']}/query", {"where": "1=1", "returnCountOnly": "true"})
            entry["count"] = cnt.get("count")
        except Exception as exc:  # noqa: BLE001
            entry["error"] = str(exc)[:200]
        layers.append(entry)
    return layers


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=Path("reports/sources/arcgis_catalog.json"))
    a = ap.parse_args()
    items = {}
    for q in QUERIES:
        start = 1
        while start > 0 and start < 1000:
            res = get(SEARCH, {"q": q, "num": 100, "start": start, "sortField": "modified",
                               "sortOrder": "desc"})
            for it in res.get("results") or []:
                items.setdefault(it["id"], {
                    "id": it["id"], "title": it.get("title"), "type": it.get("type"),
                    "owner": it.get("owner"), "modified": ts(it.get("modified")),
                    "url": it.get("url"), "tags": it.get("tags"), "found_by": []})
                items[it["id"]]["found_by"].append(q)
            start = res.get("nextStart", -1)
    relevant = []
    for it in items.values():
        text = " ".join([it["title"] or "", " ".join(it["tags"] or [])]).lower()
        it["transit_keyword"] = any(k in text for k in KEYWORDS)
        if it["type"] in ("Feature Service", "Map Service") and it["url"] and (
                it["transit_keyword"] or it["owner"] == "alcaldiamanizales"):
            try:
                url = it["url"].rstrip("/")
                if url.split("/")[-1].isdigit():
                    url = url.rsplit("/", 1)[0]
                it["layers"] = describe_service(url)
            except Exception as exc:  # noqa: BLE001
                it["service_error"] = str(exc)[:200]
            relevant.append(it["id"])
    municipal = {"url": MUNICIPAL, "services": []}
    try:
        root = get(MUNICIPAL, timeout=90)
        folders = [""] + (root.get("folders") or [])
        for folder in folders:
            listing = root if not folder else get(f"{MUNICIPAL}/{folder}", timeout=90)
            for svc in listing.get("services") or []:
                name, kind = svc["name"], svc["type"]
                entry = {"name": name, "type": kind}
                if any(k in name.lower() for k in KEYWORDS) and kind in ("MapServer", "FeatureServer"):
                    try:
                        entry["layers"] = describe_service(f"{MUNICIPAL}/{name}/{kind}")
                    except Exception as exc:  # noqa: BLE001
                        entry["error"] = str(exc)[:200]
                municipal["services"].append(entry)
    except Exception as exc:  # noqa: BLE001
        municipal["error"] = str(exc)[:300]
    out = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "queries": QUERIES, "items": sorted(items.values(), key=lambda i: i["modified"] or "",
                                               reverse=True),
           "described_items": relevant, "municipal_server": municipal}
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"items {len(items)}, described {len(relevant)}, municipal services "
          f"{len(municipal['services'])} {municipal.get('error', '')}")
    for it in out["items"]:
        if it.get("transit_keyword"):
            print(it["modified"], it["owner"], it["type"], it["title"])


if __name__ == "__main__":
    main()
