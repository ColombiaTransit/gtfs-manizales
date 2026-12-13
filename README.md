# GTFS Manizales

ColombiaTransit research for public transport in Manizales and Villamaría, Caldas, Colombia.

## Scope

1. Conventional urban collective buses, busetas and microbuses (TPC): about 84 routes, 7 operators (municipal figure, Dec 2025).
2. Cable Aéreo Manizales (aerial gondola, GTFS route_type 6): 3 lines.
3. Manizales – Villamaría services (including the La Florida pilot microbus route).

Socobuses urban routes are already built in `ColombiaTransit/gtfs-socobuses`; this repo covers the other operators and the cable and reuses that work. Intercity operators that only pass through are out of scope (see `ColombiaTransit/colombia-intercity-gtfs`).

## Status

Research only. No feed has been built yet. See `research/` for sources and open questions.

Keep nominal routes (authorizations, open-data geometry) separate from current operation. The open-data route layer is old (fares of COP 950/1,200), and the 10 August 2026 earthquake caused temporary route diversions in the centre until 23 October 2026.

Timezone America/Bogota. Research started 2026-12-13.
