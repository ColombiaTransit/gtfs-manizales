# GTFS Manizales

ColombiaTransit GTFS for the urban public transport of Manizales and Villamaría, Caldas, Colombia: the collective bus network (7 operators) and the Cable Aéreo. One repository per city; operator-specific code lives in subfolders.

## Status

**Experimental.** The network feed combines the Socobuses route API, the municipal ArcGIS route layer (2016) and OpenStreetMap, with documented assumptions for stops, run times and service hours. It is published only as a CI artifact. See [docs/network-build.md](docs/network-build.md).

Keep nominal routes (authorizations, open-data geometry) separate from current operation. The 10 August 2026 earthquake caused temporary route diversions in the centre until 23 October 2026.

## Layout

```
config/network.json              assumptions for the network build
data/arcgis/                     snapshot of the municipal route layer (committed by CI)
data/osm/                        OSM bus stops and aerialways (ODbL, committed by CI)
data/routing/                    GraphHopper gap-routing cache (committed by CI)
data/socobuses/                  located Socobuses reference points (committed by CI)
reports/network/                 build and validation reports (committed by CI)
scripts/sources/                 source snapshots and the older full ArcGIS harvest
scripts/network/                 network builder and validation summary
scripts/socobuses/               Socobuses API probe and builders (moved from gtfs-socobuses)
docs/socobuses/                  Socobuses research and methodology
research/                        source inventory
```

## Workflows

- **Snapshot open sources (ArcGIS + OSM)**: weekly and on demand; commits `data/`.
- **Build Manizales network GTFS (experimental)**: after each snapshot, on code changes and on demand. Downloads Socobuses route details, builds the network feed, runs the MobilityData validator, commits `reports/network/` and uploads the feed as artifact `gtfs-manizales-experimental`.
- `socobuses-*`: the original Socobuses research workflows. Those that read an artifact by run ID expect a run from the old `gtfs-socobuses` repository and need a new probe run in this repository first.

## History

The Socobuses work was developed in `ColombiaTransit/gtfs-socobuses` and moved here with its full git history on 2026-12-13.

Timezone America/Bogota. Research started 2026-11-01 (Socobuses) and 2026-12-13 (network).
