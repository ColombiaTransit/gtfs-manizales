# Where the data comes from

Made on 22 December 2026 from:

- **Socobuses:** the route data behind [socobuses.co/routes](https://socobuses.co/routes): route points, reference points, running times and headways.
- **The six other bus companies** (added on 23 December 2026): the layer [Rutas Servicio Publico](https://geodata-manizales-sigalcmzl.opendata.arcgis.com/datasets/rutas-servicio-publico) on the open data portal of the municipality, last changed in 2016. The portal gives no licence for it.
- **Cable Aéreo:** stations and lines in OpenStreetMap.
- **Streets and bus stops:** OpenStreetMap.

| File | Contents |
|---|---|
| `routes.csv` | Route names, and the headsign for direction 0 and 1. `evidence` is the newest source that names a route of the six other companies; see `research/other_companies_2026-12-23.csv` |
| `stops.csv` | Stops. `osm-…` is a bus stop in OpenStreetMap, `cable-…` a cable car station, `est-…` an estimated stop, and a plain number a Socobuses reference point |
| `patterns.csv` | Stop order per route and direction, with the distance along the line in metres and the run time in seconds |
| `shapes.csv` | Route lines |
| `service.csv` | Service hours and headways per route, direction and day type |

## How it was made

- **Lines:** the source has a point every 130 m or so. These points were matched to the streets, respecting one-way streets. The resulting lengths are close to the distances Socobuses publishes.
- **Route 617:** the source has the lines of the two directions swapped. They are switched back: the published distances and the order of the reference points fit only that way.
- **Route 627:** the source has no line. It was made from the reference points. The result is 17.3 and 16.8 km; Socobuses publishes 17.8 and 16.9 km.
- **Stops:** bus stops in OpenStreetMap on the right-hand side of the line, and Socobuses' main and secondary reference points. A reference point is a landmark; it was moved to the street the bus uses. Where a route had more than 700 m without a stop, stops of other routes in the same direction were added.
- **Names:** reference points keep their name. Other stops are named after the nearest street crossing.
- **Run times:** interpolated between Socobuses' own checkpoints. Three directions have incomplete checkpoints: 611 to Villa Pilar uses the 45 minutes of the other direction, 615 to Bengala ignores the time given at its first point, and 625 to Puerta del Sol uses the 30 minutes of the other direction.

## The six other companies

- **What the map holds:** every street of a route once, in loose pieces and without a direction. A street that the bus uses both ways is there only once, so the pieces seem to have gaps.
- **Lines:** the two ends of a route are the points that are furthest apart. From there, the shortest way out and back over the streets of the map was taken, respecting one-way streets in OpenStreetMap, with detours to reach the remaining pieces. The lines cover 88 to 100% of the map.
- **Check:** the same Socobuses routes on the map were compared with their lines of today. Of 24 routes, 22 match for 84 to 97%. Only their numbers changed, from 5xx to 6xx.
- **Names:** Unitrans had the numbers 601 to 650 in 2016, and Socobuses uses them now. The feed therefore shows the company instead of a number. The old number is only in `route_id`. The route of Flota Metropolitana ends at Termales El Otoño, as the municipality calls it since 2026.
- **Headways:** for 18 Socobuses routes the headway of today is 2.7 times that on the map (median). The feed uses this factor, rounded to 5 minutes, with 10 minutes as the least. A headway of 0 or 2 minutes on the map is not used; it becomes 20 minutes.
- **Running times:** the median speed of Socobuses within 28 m and in the same direction, otherwise 16.5 km/h.
- **La Florida:** not on the map. The line follows the [description of May 2026](https://www.bcnoticias.com.co/presentan-nueva-ruta-piloto-entre-la-florida-y-manizales/).

The older scripts and data, including the municipal route layer of 2016, are in the repository history up to commit `0debc4a`.
