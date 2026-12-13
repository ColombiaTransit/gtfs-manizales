# Manizales network feed: method and assumptions

The workflow `Build Manizales network GTFS (experimental)` builds one GTFS for the urban network of Manizales and Villamaría: the 7 bus operators and the Cable Aéreo. The feed is **experimental** and must not be published as an official timetable. It is uploaded as a CI artifact (`gtfs-manizales-experimental`). Reports are committed to `reports/network/`.

## Sources per part of the network

| Part | Source | Status |
|---|---|---|
| Socobuses | Socobuses route API (`scripts/socobuses/`), downloaded in CI by route ID and cached in the Actions cache | Same experimental method as before the move (see `docs/socobuses/`). Falls back to the ArcGIS layer if the API is unreachable. |
| Unitrans, Sideral, Autolegal, Gran Caldas, Serviturismo, Metropolitana | ArcGIS layer "Rutas Servicio Publico" (`data/arcgis/`, last modified 2016-11) | Geometry, route number, name, vehicle type and headway from 2016. Current routes may differ (the city now reports 84 routes). |
| Cable Aéreo lines 1–3 | OpenStreetMap stations and gondola ways (`data/osm/aerialways.json`) | Stations and geometry observed. Hours and run times assumed. |
| Stops | OpenStreetMap bus stops (`data/osm/bus_stops.json`) | Only about 150 stops are mapped. Everything else is an estimated stop. |

The 7 operators in the 2016 layer (Socobuses, Unitrans, Sideral, Autolegal, Gran Caldas, Serviturismo, Metropolitana) are the same 7 that a municipal study names as the current TPC operators.

## How a bus route is built from the ArcGIS layer

1. All features with the same operator and route number are combined. The layer stores each route as unordered line fragments, sometimes split over 2–3 features, with gaps between fragments.
2. Exact duplicate fragments are dropped. The fragments are chained greedily: start at the most isolated fragment end (likely a terminus), then keep appending the fragment whose end is nearest.
3. Gaps over 30 m are filled by road routing through GraphHopper (`GRAPHHOPPER_URL`, profile `bus`) when that variable is available. Results are cached in `data/routing/graphhopper_bridges.json`. Without routing, gaps become straight lines, and a route with a straight gap above 2.5 km is skipped.
4. The chained path is treated as **one circular trip** (direction 0) from start to end. Most routes in the layer are round trips through different streets, but the start point is a heuristic.
5. Stops: OSM stops within 25 m of the path, in path order. Where no OSM stop lies within 200 m along the path, an estimated stop is placed every 400 m (`est_*`, name "Parada estimada"). Estimated stops within 40 m of each other are shared between routes.
6. Times: distance along the path at an assumed average speed of 14 km/h, `timepoint=0`.
7. Frequency: the layer's `HEADWAY` (minutes). If it is 0 or missing, the operator median is used, otherwise 10 minutes. The same headway is applied to all day types.
8. Service windows: the general Socobuses hours (Mon–Fri 04:30–22:30, Sat/Sun/holidays 06:00–21:00) are applied to every bus operator. This is an assumption.

## Cable Aéreo

- Line 1: Los Cámbulos – Betania – Fundadores. Line 2: Los Cámbulos – Villamaría. Line 3: Los Cámbulos – Fátima – Universidades – El Cable (opened 29-09-2025).
- Run time: station distance at 5 m/s plus 30 s dwell at intermediate stations. Hours 06:00–22:00 (from the 2017 ColombiaInfo feed) and a 3-minute headway are assumptions.

All assumptions are in `config/network.json`.

## Known gaps

- The ArcGIS layer is from 2016. Routes created, changed or cancelled since then are not reflected. The La Florida (Villamaría) pilot route from May 2026 is not included yet.
- Fragment ordering is heuristic; check the shapes on a map before trusting a route.
- No fares yet (2026 fares per vehicle type are in `research/sources-2026-12-13.md`).
- Most stops are estimated. Better stop data (municipal `appTuristica` MapServer, operator data, OSM mapping) would improve the feed the most.
