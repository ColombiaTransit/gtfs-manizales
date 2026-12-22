# GTFS Manizales

GTFS feed for Manizales and Villamaría, Caldas, Colombia: the bus routes of Socobuses and the Cable Aéreo.

**Download:** https://github.com/ColombiaTransit/gtfs-manizales/releases/latest/download/gtfs-manizales.zip

This feed is unofficial. It has 30 bus routes and three cable car lines, in both directions. **The six other bus companies are not included**, because no current route data was found. Routes, headways and running times come from Socobuses; bus stops are partly estimated. The [release notes](https://github.com/ColombiaTransit/gtfs-manizales/releases/latest) list all assumptions.

## Building and releasing

```sh
pip install 'holidays>=0.60,<1'
python scripts/build_gtfs.py
```

This writes `build/gtfs-manizales.zip` from the tables in `data/`. The calendar covers three months from the build date; use `--start` for another date. [PROVENANCE.md](data/PROVENANCE.md) describes every table and how it was made.

*Build and validate GTFS* does the same with tests and the MobilityData validator. *Release GTFS* publishes the feed when the data or scripts change on `main`, and every month to extend the calendar. The download address stays the same.

## Research

- [Sources and operators](research/sources-2026-12-13.md)
- [Socobuses service hours](docs/socobuses/service-calendar-sources.md) and [running times](docs/socobuses/route-timing-methodology.md)
- [Location of the reference points](docs/socobuses/stop-locations.md)
- [Earlier network build](docs/network-build.md), with the municipal route map of 2016

These notes describe workflows, scripts and data that are no longer in the repository. They are in the history, up to commit `0debc4a`.

## Next steps

- Ask the Secretaría de Movilidad for the current routes of all companies, including its GPS inventory of 66 routes.
- Confirm whether the pilot route La Florida continues.
- Add the 2027 fares.
