"""Check the built feed and print the release notes in Markdown."""
import csv
import io
import json
import sys
import zipfile
from collections import defaultdict
from pathlib import Path


def main(directory):
    notices = json.loads((directory / "validation/report.json").read_text())["notices"]
    count = lambda level: sum(n.get("totalNotices", 0) for n in notices if n.get("severity") == level)
    if count("ERROR"):
        raise SystemExit("Validator errors; refusing release")
    with zipfile.ZipFile(directory / "gtfs-manizales.zip") as z:
        rows = lambda name: list(csv.DictReader(io.StringIO(z.read(name + ".txt").decode())))
        routes, stops, info, trips, bands = rows("routes"), rows("stops"), rows("feed_info")[0], rows("trips"), rows("frequencies")
    day = lambda d: f"{d[:4]}-{d[4:6]}-{d[6:]}"
    trip = {t["trip_id"]: t for t in trips}
    minutes = defaultdict(set)
    for f in bands:
        t = trip[f["trip_id"]]
        minutes[t["route_id"], t["service_id"]].add(int(f["headway_secs"]) // 60)
    cell = lambda v: "/".join(map(str, sorted(v))) + " min" if v else "no service"
    print("""GTFS feed for Manizales and Villamaría, Caldas: the Socobuses bus routes and the Cable Aéreo. Unofficial: made by ColombiaTransit, not by the operators.

**The feed does not cover the whole city.** The routes of Unitrans, Expreso Sideral, Autolegal, Gran Caldas, Serviturismo and Flota Metropolitana are not included, because no current route data was found.

**Download:** https://github.com/ColombiaTransit/gtfs-manizales/releases/latest/download/gtfs-manizales.zip

| Route | Course | Weekdays | Saturday | Sunday and public holidays |
|---|---|---|---|---|""")
    for r in routes:
        cells = " | ".join(cell(minutes[r["route_id"], s]) for s in ("weekday", "saturday", "sunday"))
        print(f"| {r['route_short_name']} | {r['route_long_name']} | {cells} |")
    print(f"""
Valid from {day(info['feed_start_date'])} to {day(info['feed_end_date'])}. {len(stops)} stops. MobilityData validator: errors 0, warnings {count('WARNING')}.

## From published sources

- **Socobuses routes, headways and running times:** the route pages on [socobuses.co](https://socobuses.co/routes). The headways are approximate, according to Socobuses. On many routes the published service is more frequent on Saturdays than on weekdays; the feed follows this.
- **Socobuses service hours:** weekdays 04:30–22:30; Saturdays, Sundays and public holidays 06:00–21:00.
- **Cable Aéreo service hours:** 06:00–22:00 every day.

## Assumptions

- **Service hours per route:** Socobuses publishes one general time span. The first and last bus of a route can differ from it.
- **Bus stops:** not published. The feed uses bus stops in OpenStreetMap and the landmarks on Socobuses' route pages, placed on the street the bus uses. Buses may also stop elsewhere.
- **Route 627:** Socobuses gives no line for this route. It was made from the landmarks.
- **Running times of 611, 615 and 625:** partly missing or wrong at the source in one direction, and completed.
- **Cable Aéreo:** cabins leave continuously. The feed uses one every 3 minutes, and run times based on 5 m/s.

**Not included:**
- **The six other bus companies.** The only public route data is a municipal map from 2016.
- **The pilot route La Florida – Glorieta de Verlón.** It started on 27 May 2026 for six months. No confirmation was found that it still runs.
- **Fares:** COP 3,000 (basic) and COP 3,250 (executive and cable car) in 2026. The 2027 fares are not known yet.

Corrections are welcome as an [issue](https://github.com/ColombiaTransit/gtfs-manizales/issues), in Spanish or English. [PROVENANCE.md](https://github.com/ColombiaTransit/gtfs-manizales/blob/main/data/PROVENANCE.md) describes how the data was made.

Lines, stops and stop names contain data © OpenStreetMap contributors, available under the [ODbL](https://www.openstreetmap.org/copyright).

> **En español:** feed no oficial. Incluye solo las rutas de Socobuses y el Cable Aéreo, no las demás empresas de buses. Los recorridos y las frecuencias provienen de socobuses.co. Los paraderos y las horas de paso son aproximados.""")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
