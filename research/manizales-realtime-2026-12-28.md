# Manizales / Villamaría — GTFS-Realtime research

Research date: 2026-12-28. **Decision: no production GTFS-RT feed yet.**
A public Socobuses route-information API is confirmed; no observed moving vehicle,
timestamped stop prediction, or public machine-readable disruption feed.
This is a scoped finding, not proof that no private or undiscovered feed exists.

## 1. Passenger-facing sources

| Source | Evidence | Classification |
| --- | --- | --- |
| [Socobuses routes](https://socobuses.co/routes) | HTTP 200; Angular route controller and JSON responses directly inspected | Static route, timetable, accessibility catalogue; dated special departures candidate |
| [Punto Ruta](https://play.google.com/store/apps/details?id=com.coddifica.puntoruta) | Manizales-focused app, initial release Aug 13 2026, university project, offline maps/stops with background sync | Static data candidate, no confirmed live telemetry |
| [TuRuta](https://play.google.com/store/apps/details?id=pe.tumicro.android) | Peru-based app focused on Lima; [Spanish listing (es)](https://play.google.com/store/apps/details?hl=es&id=pe.tumicro.android) lists Manizales in beta and makes a general GPS claim; [Spanish Peru (es-PE)](https://play.google.com/store/apps/details?hl=es-PE&id=pe.tumicro.android) and [English listing](https://play.google.com/store/apps/details?hl=en&id=pe.tumicro.android) omit Manizales | Unverified, lower-priority cross-city APK candidate, no city-specific coverage or GPS confirmed |
| [Cable Aéreo Manizales](https://play.google.com/store/apps/details?id=gov.cableaereomanizales) | QR tickets, reloads, account, notifications and passenger info | Service-notice candidate only; no verified public alert or telemetry endpoint |
| [Cable Aéreo official site](https://www.cableaereomanizales.gov.co/) | Three cable lines and official information; contact info@cableaereomanizales.gov.co | Request permission and structured operational line status; do not query private ticket/account functions |
| [Municipal open data](https://datos-abiertos-alcaldia-manizales-sigalcmzl.hub.arcgis.com/) | Municipality directs residents to [route layer](https://geodata-manizales-sigalcmzl.opendata.arcgis.com/datasets/54eeb145d33a4033995bc61a0c35c436/explore); existing harvest documented in docs/sources/manizales-arcgis-harvest.md | Static cartography, not current GPS |
| [Centro de Gestión de Movilidad](https://centrodeinformacion.manizales.gov.co/ministerio-de-transporte-destaca-al-centro-de-gestion-de-movilidad-de-manizales-como-ejemplo-nacional-en-materia-de-transito-inteligente-e-innovador/) | City describes real-time traffic information and incident response | Not evidence of public transit vehicle positions |
| [Ludial university project](https://ridum.umanizales.edu.co/items/64b12035-28bd-4e58-acb3-a34ce13e0e27) | GPS fleet monitoring, operational records and role-based SaaS | Possible operator contact lead, not evidence of current production deployment or public access |
| [2016 GTFS research](https://ridum.umanizales.edu.co/items/d8c2e0df-c3bc-41d1-93a7-7e57497151ef) | University project about GTFS and routing in Google Maps | Historic study, not proof of an active GTFS-RT endpoint |

TuRuta's [official site](https://turuta.pe/) advertises realtime buses without specifying Manizales; its [company profile](https://pe.linkedin.com/company/tumicro) identifies Lima, Peru as its principal market. The Android package `pe.tumicro.android` is the same across locale listings. Neither the published GPS route/bus totals nor the beta label establish actual operational coverage in Colombia. Medellín is also mentioned as beta, so if an APK becomes available, test city selection and actual public route/vehicle responses for both cities separately; do not assume coverage.

No APK for these three apps was found in the accessible project files/library.
Store descriptions were inspected, not the APK contents or live app traffic.
No credentials, account information, private fleet interfaces, or payment APIs were used.

## 2. Socobuses: confirmed public frontend API

Public HTML and relevant JS returned HTTP 200. Exact fetched scripts:

| Script path relative to https://socobuses.co/ | Bytes | SHA-256 |
| --- | ---: | --- |
| js/application/controllers/site/routeManagerController.js | 41628 | 55678dad41cbda4e189037725834a2d490eb15ce3e3cb8c0e1e716acef8bac15 |
| js/application/controllers/site/visualRoute.js | 13101 | 77f8ec3bcaa5170d560accb262514fdc71e3d26661909e8859131eeec4087e79 |
| js/application/services/httpService.js | 2997 | d1192775cc0291db81fbbe0dbe899cf42e8d7ced836e084badbbeb9fef768e10 |

One normal anonymous UI-equivalent search, using a fresh session and its ordinary
page CSRF token (no token or session saved in the research evidence):

| Method and path (same origin) | Result |
| --- | --- |
| GET site/routes/getPointsReference | 200; 216 reference points, fields referencePointId and name |
| POST site/routes/getPointsReferenceDestination | 200; 126 destinations from Villa Pilar (62) |
| POST site/routes/getFilteredRoutes | 200; Villa Pilar to Kennedy (61), one route: routeId 33, routeNumber 602i; fields waitTime, hasBikeRack, hasElevator |
| POST site/routes/getRouteById | 200; routeId 33, routeNumber 602i, 30 reference points, 72 ordered geometry vertices, weekday/Saturday time fields 30, Sunday/holiday field 0, specialRoutes empty |

Payload keys, aggregate counts and hashes are preserved in
[HTTP evidence](manizales-socobuses-http-2026-12-28.json). Request bodies match the
frontend: origin destination lookup uses referencePointIdOrigin; filtered route
lookup uses idReferencePointOrigin, idReferencePointDestination and wheelchair;
detail uses routeId. Other public UI paths seen but not called in this audit:
getNearestReferencePointByPosition and obtainServiceType.

**Do not treat latitude/longitude in locations as vehicle positions**: each is a
route-ordered geometry vertex, not a moving vehicle with an observation time.
The visualRoute code computes relative running times from reference-point timeDifference.
The existence of waitTime does not establish a GPS-derived ETA: the sample proves
neither its origin nor a prediction timestamp. It is not safe to map it to
TripUpdates.

The most promising additional information is specialRoutes. The frontend displays
scheduled elevator/bicycle-rack departures with busCode and departure_time, using
start_date and specialService. The one route sampled has an empty list. The
60-second interval only updates the JavaScript local clock for filtering already
loaded departures; it does not refresh buses or predictions. Even a nonempty
specialRoutes list would be dated planned accessibility service, not proof of
vehicle location, actual departure or disruption. A follow-up operator inquiry
could establish whether these are maintained/changed during service. No harvesting
of vehicle codes or polling was performed.

## 3. Match against the published static feed

Downloaded and independently hashed
[release v2026.12.23-2](https://github.com/ColombiaTransit/gtfs-manizales/releases/tag/v2026.12.23-2)
(asset gtfs-manizales.zip, 1,040,899 bytes; SHA-256
2ebf96adbfd8c42cacdc2b66749d5eccdadf2f3e3d75a39ba52b410c3ceae496).
Feed validity: 2026-12-23 through 2027-03-22; publisher ColombiaTransit, not an
official static operator feed.

66 routes: 63 bus (Socobuses 30, Unitrans 10, Sideral 9, Gran Caldas 7,
Autolegal 4, Serviturismo 2, Metropolitana 1) and 3 cable (L1, L2, L3).
384 trips, 911 stops, 12,916 stop times, 396 frequency rows; all exact_times=0.
No orphan route references from trips or orphan trip references from frequencies.
See [audit JSON](manizales-realtime-audit-2026-12-28.json).
Existing repository provenance documents 33 other-operator routes using older
municipal geometry with estimated schedules; do not infer current coverage from
these alone. Historical route numbers can collide across operators.

Source sample 33 / 602i corresponds to route-number family 602 (Villa Pilar–Kennedy)
in the feed, not to route_id 33. This is a candidate route-level link, not a proven
direction or trip mapping. Confirm suffix i/v, endpoints, direction and geometry;
do not strip suffixes indiscriminately, as 613v/614v/626v are distinct feed routes.
Join future data on agency + authoritative source ID + direction/geometry; never
use short name alone across all agencies. Stop/reference-point IDs require an
explicit mapping; reference points may not be actual boarding stops.
For frequency-based service, actual instance start_date/start_time and direction
are needed before linking a prediction to a trip; do not fabricate these from
the timetable.

## 4. Readiness and next steps

| GTFS-RT message | Status | Requirement |
| --- | --- | --- |
| VehiclePositions | Not verified | Authorized real vehicle coordinates, timestamp, stable non-personal vehicle ID and route/direction matching; compare two or more snapshots |
| TripUpdates | Not verified | Live predictions or delay tied to a real trip instance and a mapped stop |
| ServiceAlerts | Not verified | Operator-published operational incidents and affected line/time mapping; cable status is most attractive |
| Static enhancement | Verified public catalogue, partial sample | Prioritize Punto Ruta data provenance and Socobuses dated accessibility departures separately from realtime |

1. Prioritize a verified local source (Punto Ruta or an operator); obtain the TuRuta APK only as an exploratory cross-city lead; optionally Cable Aéreo for the public notice
   functionality only. Preserve version, SHA-256 and exact package, inspect public
   passenger resources, and test a Manizales query rather than assuming coverage.
2. Ask Socobuses, the municipality and cable operator about public GPS/ETA feeds,
   service alerts, data license, update interval, timezone and IDs; request explicit
   authorization for ongoing redistribution/polling.
3. Only after a source is verified, build an adapter with freshness checks and
   source-to-GTFS mappings. Use America/Bogota and preserve original observation time.
4. No synthetic VehiclePositions, TripUpdates or Alerts, no scheduled production
   polling, no changes to the existing GTFS generator or release.

Offline reproducibility (Python standard library):

```sh
python3 research/tools/audit_manizales_realtime.py gtfs-manizales.zip
MANIZALES_GTFS_ZIP=gtfs-manizales.zip python3 -m unittest discover -s research/tools -p test_manizales_realtime.py -v
```

All four pinned-release audit checks passed locally.
