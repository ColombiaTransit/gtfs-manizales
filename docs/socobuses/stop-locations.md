# Socobuses: real reference point locations (2026-12-13)

## Method

The Socobuses API endpoint `site/routes/getNearestReferencePointByPosition` returns, for a query position, the nearest reference point **and its distance** (planar, in degrees: `sqrt(dlat² + dlon²)`). That makes the location of every reference point computable by trilateration. `scripts/socobuses/locate_reference_points.py`:

1. samples all Socobuses route geometries every 200 m (deduplicated on a ~200 m grid) and records the nearest point and distance;
2. for each reference point used by a route, queries extra positions on circles around its best hit (2 rings of 3 directions);
3. for points without hits, searches from their expected position along the route, then adds rings at 0.3×, 0.7× and 1.3× the distance;
4. solves least squares (linearised, then Gauss–Newton) and **verifies** by querying the solution: a correct location returns the same ID at (near) zero distance. Status `verified` means ≤ 5 m.

All answers are cached in the Actions cache (`socobuses-api-*`), so runs resume. The workflow `Socobuses locate reference points` commits only the derived locations: `data/socobuses/reference_point_locations.csv` (id, name, lat, lon, number of circles, check distance, status).

## Result

- 165 reference points are used by the 60 route directions. **154 verified**, every one within 0.2 m on the check query. 11 have no hits: they are never the nearest point along any sampled route geometry (likely off-route or replaced by a closer point).
- About 1,400 API requests in total, at one per second.

## Use in the feeds

`scripts/socobuses/build_experimental_gtfs.py` places stops per route direction:

| Case | Stop |
|---|---|
| Located point within 30 m of the shape | Shared stop `ref_<id>` at the real location |
| Located point 30–150 m from the shape (landmark one street away) | Projected onto the shape (earliest pass, closest point), shared `ref_<id>_<n>` when within 30 m |
| Not located, or farther than 150 m | Interpolated along the shape between the located neighbours (`<route>_<n>`) |
| Type 3 reference point | Not a stop (see `route-timing-methodology.md`) |

Times stay as before: interpolated between the API's timing checkpoints. In the network feed, located points are also stop candidates for the other operators' routes (within 25 m), so routes of different operators share real stops.

## Caveat

A reference point is a named landmark used by Socobuses on its route page. Its position is now exact, but it is still not proof of an official boarding stop.
