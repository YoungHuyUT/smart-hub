# GBFS and Plug Charging data for the Operator demo

Research checked 2026-12-03 against first-party provider pages and the GBFS specification/catalog.

## Findings

- GBFS 3.1 `vehicle_status` can expose available shared vehicles, `is_reserved`, `is_disabled`, `station_id`, `current_range_meters`, and optional `current_fuel_percent` (battery/fuel remaining, 0–1). Battery is optional, so a GBFS endpoint must be inspected before promising SoC. Feed freshness target is at most five minutes. Active-rental vehicles are excluded, and `vehicle_id` is rotated after each trip for privacy. See the [GBFS vehicle and station reference](https://gbfs.org/documentation/reference/).
- GBFS `station_status` can expose available vehicle and dock counts, not a count of people currently inside a Hub. The standard's systems catalog marks auth per feed; blank auth fields indicate no auth in that catalog entry. The [MobilityData systems catalog](https://raw.githubusercontent.com/MobilityData/gbfs/master/systems.csv) contained no `VN`, `Vietnam`, `HCMC`, or `Ho Chi Minh` entries when checked. The catalog is community-maintained and explicitly incomplete, so absence is not proof that no private or unlisted feed exists.
- TNGo's [official user manual](https://tngo.vn/usermanual) documents electric bicycles in HCMC and GPS on its shared bicycles, but the pages reviewed did not document a public API/GBFS endpoint. Do not scrape the mobile app's private endpoints; request an official feed/API from the operator if TNGo is the desired local source.
- The [PLUG Charging open-data page](https://plugcharging.co.uk/open-data) documents an OCPI 2.2.1 API. It publishes locations, EVSEs/connectors, opening hours, rated power, tariffs, and live availability. API access requires a registered key in `Authorization: Token …`; key issuance is free, rate limit is 120 requests/minute, availability changes appear within 30 seconds, and the published data uses Open Government Licence v3.0 with attribution. This is charger-network data, not vehicle BMS telemetry or Hub population.
- On 2026-12-03 the configured Plug endpoint returned HTTP 403 with Cloudflare Error 1010 (`browser_signature_banned`) from this client. This identifies client signature blocking, not a confirmed bad API key. Do not retry until the provider allows the client.
- GBFS and PLUG are separate public systems. Their locations are not necessarily co-located. Do not join them into one existing Hub on name or proximity alone.

## Candidate GBFS endpoints

The catalog lists these public discovery URLs with no auth value recorded. The configured Dott Dubai feed was fetched during implementation on 2026-12-03 and returned 6,543 normalized records, including battery, range, and vehicle-status metrics. Careem and Lime remain candidates, not verified battery feeds:

| System | Discovery URL | Catalog versions |
| --- | --- | --- |
| Careem BIKE, Dubai | <https://careem.publicbikesystem.net/customer/gbfs/v3.0/gbfs.json> | 3.0 |
| Dott, Dubai | <https://gbfs.api.ridedott.com/public/v2/dubai/gbfs.json> | 2.3; live payload fetched, battery/status/range present |
| Lime, Brussels | <https://data.lime.bike/api/partners/v2/gbfs/brussels/gbfs.json> | 2.2 |

The [Levy Fleets GBFS integration page](https://fleets.levyelectric.com/google-maps) documents a real-time sample including `current_fuel_percent: 0.88`, `current_range_meters`, vehicle type, and `ttl: 0`, but its public page elides the concrete fleet URL. It demonstrates that providers can publish those fields; it is not a ready-to-use feed for this project.

## Normalization and Hub integrity

Keep the current `HUB-01`–`HUB-05` records unchanged. Normalize incoming records at the adapter boundary, retaining provider IDs and timestamps:

```text
source, source_hub_id, source_vehicle_id, hub_id,
vehicle_type, battery_percent, status, latitude, longitude,
observed_at, fetched_at, quality
```

Convert GBFS `current_fuel_percent` from 0–1 to 0–100 only when present. Map provider station IDs to existing Hub IDs through an explicit, reviewed crosswalk. If a real provider location is not one of the existing project Hubs, preserve it as an external source record rather than assigning it falsely to a local Hub. Keep the provider's original status and source ID alongside project labels.

## Hub population

GBFS vehicle/station counts and charger occupancy are not people counts. Because GBFS excludes vehicles in active rentals, it cannot count current riders either. A real number of people requires an occupancy source such as a gate/IR counter or authorized aggregate facility counter. Without that, expose an explicitly labelled proxy (for example, parked vehicles or active plug sessions) and do not call it people present.
