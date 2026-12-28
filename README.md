# GTFS Manizales

GTFS feed for Manizales and Villamaría, Caldas, Colombia: the buses of seven companies and the Cable Aéreo.

**Download:** https://github.com/ColombiaTransit/gtfs-manizales/releases/latest/download/gtfs-manizales.zip

This feed is unofficial. It has 63 bus routes and three cable car lines, in both directions. The 30 routes of Socobuses are current. **The routes of the six other companies are much less certain:** their lines are from a municipal map of 2016 and their headways are estimates. Some may have changed or stopped. Bus stops are partly estimated. The [release notes](https://github.com/ColombiaTransit/gtfs-manizales/releases/latest) list all assumptions.

## Building and releasing

```sh
pip install 'holidays>=0.60,<1'
python scripts/build_gtfs.py
```

This writes `build/gtfs-manizales.zip` from the tables in `data/`. The calendar covers three months from the build date; use `--start` for another date. [PROVENANCE.md](data/PROVENANCE.md) describes every table and how it was made.

*Build and validate GTFS* does the same with tests and the MobilityData validator. *Release GTFS* publishes the feed when the data or scripts change on `main`, and every month to extend the calendar. The download address stays the same.

## Research

- [Newest source per route of the six other companies](research/other_companies_2026-12-23.csv)
- [Sources and operators](research/sources-2026-12-13.md)
- [Socobuses service hours](docs/socobuses/service-calendar-sources.md) and [running times](docs/socobuses/route-timing-methodology.md)
- [Location of the reference points](docs/socobuses/stop-locations.md)
- [Earlier network build](docs/network-build.md), with the municipal route map of 2016

These notes describe workflows, scripts and data that are no longer in the repository. They are in the history, up to commit `0debc4a`.

## Next steps

- Ask the Secretaría de Movilidad for the current routes and headways of all companies, including its GPS inventory of 66 routes.
- Confirm whether the pilot route La Florida continues, and which routes of 2016 still run.
- Add the missing routes, such as those of Unitrans to La Violeta, Altos de Granada and Quiebra de Vélez.
- Add the 2027 fares.

## Realtime research

[Manizales GTFS-Realtime research (2026-12-28)](research/manizales-realtime-2026-12-28.md): public Socobuses route API, Android app candidates, release audit and outstanding realtime requirements. No production realtime feed is configured.
