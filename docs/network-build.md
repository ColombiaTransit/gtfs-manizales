# Manizales network feed: method and assumptions

The workflow `Build Manizales network GTFS (experimental)` builds one GTFS for the urban network of Manizales and Villamaría: the 7 bus operators and the Cable Aéreo. The feed is **experimental** and must not be published as an official timetable. It is uploaded as a CI artifact (`gtfs-manizales-experimental`). Reports are committed to `reports/network/`.

## Sources per part of the network

| Part | Source | Status |
|---|---|---|
| Socobuses | Socobuses route API (`scripts/socobuses/`), downloaded in CI by route ID and cached in the Actions cache | Same experimental method as before the move (see `docs/socobuses/`). Falls back to the ArcGIS layer if the API is unreachable. |
| Unitrans, Sideral, Autolegal, Gran Caldas, Serviturismo, Metropolitana | ArcGIS layer "Rutas Servicio Publico" (`data/arcgis/`, last modified 2016-11) | Geometry, route number, name, vehicle type and headway from 2016. Current routes may differ (the city now reports 84 routes). |
| Cable Aéreo lines 1–3 | OpenStreetMap stations and gondola ways (`data/osm/aerialways.json`) | Stations and geometry observed. Hours and run times assumed. |
| La Florida pilot route (May 2026) | Municipal route sheet; waypoints from OSM named places (`config/manual_routes.json`), geometry by GraphHopper | Hours and headways as published. Street order partly ambiguous, Glorieta de Verlón position estimated, peak windows assumed, operator not named. |
| Stops | Socobuses reference points located through the API (`data/socobuses/reference_point_locations.csv`, see `docs/socobuses/stop-locations.md`) and OpenStreetMap bus stops (`data/osm/bus_stops.json`) | 154 Socobuses points located to within 0.2 m and used by all operators; about 150 OSM stops. Everything else is an estimated stop. |
| Fares | 2026 municipal fares (bus básico 3,000; bus/buseta ejecutiva 3,250; microbús 3,350; cable 3,250 COP) | `fare_attributes.txt` per agency and tier. The 2016 tiers (bus 950, buseta 1,200 = cable, microbús 1,300) map one-to-one; Socobuses lines are treated as busetas. |

The 7 operators in the 2016 layer (Socobuses, Unitrans, Sideral, Autolegal, Gran Caldas, Serviturismo, Metropolitana) are the same 7 that a municipal study names as the current TPC operators.

## How a bus route is built from the ArcGIS layer

1. The layer stores a route as consecutive features in FID order, which together form a round trip (for example terminus → centre, a loop through the centre, centre → terminus). Overlap between features is real (outbound and return on the same street) and is kept.
2. Features that are a single LineString are already ordered. In MultiLineString features the parts are unordered and incomplete; they are ordered with a greedy nearest-end start followed by 2-opt and relocation moves that minimise the total gap.
3. Gaps over 30 m are filled by road routing through GraphHopper (`GRAPHHOPPER_URL` organisation variable, profile `bus`). Results are cached in `data/routing/graphhopper_bridges.json`. Without routing, gaps become straight lines, and a route with a straight gap above 2.5 km is skipped. A round trip that does not end near its start gets a routed closing leg.
4. The chained path is **one circular trip** (direction 0).
5. Stops: OSM stops within 25 m of the path, in path order. Where no OSM stop lies within 200 m along the path, an estimated stop is placed every 400 m (`est_*`, name "Parada estimada"). Estimated stops within 40 m of each other are shared between routes.
6. Times: distance along the path at a **calibrated** speed, `timepoint=0` (see below).
7. Frequency: the layer's `HEADWAY` (minutes). If it is 0 or missing, the operator median is used, otherwise 10 minutes. The same headway is applied to all day types.
8. Service windows: the general Socobuses hours (Mon–Fri 04:30–22:30, Sat/Sun/holidays 06:00–21:00) are applied to every bus operator. This is an assumption.

## Cable Aéreo

- Line 1: Los Cámbulos – Betania – Fundadores. Line 2: Los Cámbulos – Villamaría. Line 3: Los Cámbulos – Fátima – Universidades – El Cable (opened 29-09-2025).
- Run time: station distance at 5 m/s plus 30 s dwell at intermediate stations. Hours 06:00–22:00 (from the 2017 ColombiaInfo feed) and a 3-minute headway are assumptions.

All assumptions are in `config/network.json`.

## Confidence per route

`reports/network/routes.csv` gives each ArcGIS route a `bridged_share`: the part of the path that is not source geometry but a routed gap or closing leg. Confidence is high below 10%, medium below 30%, low otherwise. The same label is written to `route_desc` in the feed. On 2026-12-13: 3 high, 3 medium, 31 low among the 37 built routes of the other operators. Ordering parts with an end target (the next feature) was tried and gave no gain (554 → 553 km of gaps), so the low scores reflect missing pieces in the 2016 source, not the ordering.

## Calibration against the Socobuses API

The same reconstruction is run for the 2016 Socobuses routes and compared, by geometry overlap, with the current Socobuses API lines (`reports/network/calibration_socobuses.csv`). Results of 2026-12-13:

- **Socobuses renumbered its routes** after 2016: the 2016 layer uses 5xx, the API 6xx (e.g. 2016 route 518 = current 620 Guamal – Villa Pilar, 95% overlap). In 2016 the 6xx numbers belonged to Unitrans. Match routes by geometry, never by number.
- **No double counting:** no route of another operator overlaps a Socobuses API line by 80% or more (range 5–71%, shared corridors through the centre).
- The current Socobuses lines take 75–125 min per round trip, median speed 15 km/h.
- Reconstructed 2016 paths are about **36% longer** than the API shapes (median over the 11 routes with ≥80% overlap), because routed gaps and closing legs add detours.
- The builder therefore uses an **effective speed** on reconstructed paths: the median of reconstructed length ÷ API run time over those routes (19.3 km/h on 2026-12-13). Without the Socobuses feed it falls back to `average_speed_kmh` (14 km/h). Median round trip of the other operators: 113 min.

Shapes of the other operators remain longer than reality in places; check them on a map before using them.

## Known gaps

- The ArcGIS layer is from 2016 (61 routes); the city reports 84 routes and 947 vehicles in 2026. Routes created, changed or cancelled since 2016 are not reflected, except the La Florida pilot route.
- A municipal study mentions a GPS inventory of 66 current routes (349 km, 973 vehicles) with the operators. Obtaining that inventory from the Secretaría de Movilidad would replace most of the 2016 geometry.
- Fragment ordering is heuristic. Routes with very long round trips (e.g. Autolegal 101 with 71 km) are probably mis-chained; see `length_m` and `closure_m` in `reports/network/routes.csv`.
- Most stops are estimated. Better stop data (municipal `appTuristica` MapServer, operator data, OSM mapping) would improve the feed the most.
