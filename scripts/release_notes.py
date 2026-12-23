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
        agencies = rows("agency")
        routes, stops, info, trips, bands = rows("routes"), rows("stops"), rows("feed_info")[0], rows("trips"), rows("frequencies")
    day = lambda d: f"{d[:4]}-{d[4:6]}-{d[6:]}"
    trip = {t["trip_id"]: t for t in trips}
    minutes = defaultdict(set)
    for f in bands:
        t = trip[f["trip_id"]]
        minutes[t["route_id"], t["service_id"]].add(int(f["headway_secs"]) // 60)
    cell = lambda v: "/".join(map(str, sorted(v))) + " min" if v else "no service"
    with (Path(__file__).resolve().parents[1] / "data/routes.csv").open(encoding="utf-8", newline="") as f:
        evidence = {r["route_id"]: r["evidence"] for r in csv.DictReader(f)}
    agency = {a["agency_id"]: a["agency_name"] for a in agencies}
    print("""GTFS feed for Manizales and Villamaría, Caldas: the buses and the Cable Aéreo. Unofficial: made by ColombiaTransit, not by the operators.

**Not all routes are equally certain.** Socobuses and the Cable Aéreo are current. The 32 routes of six other companies come from a municipal map of 2016: their stops, times and headways are estimates, and **some of these routes may have changed or stopped**.

**Download:** https://github.com/ColombiaTransit/gtfs-manizales/releases/latest/download/gtfs-manizales.zip

## Socobuses and Cable Aéreo

| Route | Course | Weekdays | Saturday | Sunday and public holidays |
|---|---|---|---|---|""")
    line = lambda r: " | ".join(cell(minutes[r["route_id"], s]) for s in ("weekday", "saturday", "sunday"))
    for r in routes:
        if not evidence[r["route_id"]]:
            print(f"| {r['route_short_name']} | {r['route_long_name']} | {line(r)} |")
    print("""
## The other bus companies

The route numbers of 2016 are not in the feed, because Socobuses now uses some of them. The last column shows the newest source that names the route.

| Company | Course | Weekdays | Saturday | Sunday and public holidays | Newest source |
|---|---|---|---|---|---|""")
    for r in routes:
        if evidence[r["route_id"]]:
            print(f"| {agency[r['agency_id']]} | {r['route_long_name']} | {line(r)} | {evidence[r['route_id']]} |")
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
- **Lines of the six other companies:** the municipal map of 2016, followed over the streets of today in both directions. As a check, 22 of the 24 Socobuses routes on that map still run almost the same way.
- **Headways of the six other companies:** the headway on the map times 2.7, because Socobuses runs that much less often than the map says. Where the map has no useful number, every 20 minutes, the median of Socobuses. Sundays are less frequent, as at Socobuses.
- **Hours of the six other companies:** the general hours of Socobuses.
- **Running times of the six other companies:** the speed of Socobuses on the same streets, or its average elsewhere.
- **Stops of the six other companies:** stops that the feed already had, and otherwise estimated stops about every 400 m. Those have an ID that starts with `est-`.
- **La Florida - Glorieta de Verlón:** a pilot route of Gran Caldas since 27 May 2026, planned for six months. No source says if it still runs. Hours and headways are from the municipality; the times of the rush hour are assumed.
- **Cable Aéreo:** cabins leave continuously. The feed uses one every 3 minutes, and run times based on 5 m/s.

**Not included:**
- **About 20 routes.** The municipality counted 84 routes in February 2026; this feed has 63 bus routes. Among the missing ones are Unitrans to La Violeta, Altos de Granada and Quiebra de Vélez, and Gran Caldas between Turín and El Cable.
- **Four routes on the map of 2016:** Universidad de Manizales - La Pradera and Universidad de Manizales - La Floresta (no longer named by Gran Caldas), Veracruz - La Carola (not on the list of Unitrans) and a short loop of Autolegal around Galán.
- **Fares:** COP 3,000 (basic) and COP 3,250 (executive and cable car) in 2026. The 2027 fares are not known yet.

Corrections are welcome as an [issue](https://github.com/ColombiaTransit/gtfs-manizales/issues), in Spanish or English. [PROVENANCE.md](https://github.com/ColombiaTransit/gtfs-manizales/blob/main/data/PROVENANCE.md) describes how the data was made.

Lines, stops and stop names contain data © OpenStreetMap contributors, available under the [ODbL](https://www.openstreetmap.org/copyright).

> **En español:** feed no oficial. Los recorridos y las frecuencias de Socobuses provienen de socobuses.co. Los de las demás empresas provienen de un mapa municipal de 2016 y sus frecuencias son estimadas; algunas rutas pueden haber cambiado o ya no operar. Los paraderos y las horas de paso son aproximados.""")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
