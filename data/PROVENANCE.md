# Where the data comes from

Made on 22 December 2026 from:

- **Socobuses:** the route data behind [socobuses.co/routes](https://socobuses.co/routes): route points, reference points, running times and headways.
- **Cable Aéreo:** stations and lines in OpenStreetMap.
- **Streets and bus stops:** OpenStreetMap.

| File | Contents |
|---|---|
| `routes.csv` | Route names, and the headsign for direction 0 and 1 |
| `stops.csv` | Stops. `osm-…` is a bus stop in OpenStreetMap, `cable-…` a cable car station, and a plain number a Socobuses reference point |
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

The older scripts and data, including the municipal route layer of 2016, are in the repository history up to commit `0debc4a`.
