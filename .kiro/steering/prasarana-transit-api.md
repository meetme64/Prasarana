# Prasarana / data.gov.my Transit API Notes

Reference notes for the upstream API that `prasarana-mcp/server.py` wraps.
Source: Malaysia's official Open API, documented at
https://developer.data.gov.my/realtime-api/gtfs-realtime and
https://developer.data.gov.my/realtime-api/gtfs-static. Licensed CC BY 4.0.
No API key required for any endpoint below.

## Endpoints

- **Realtime vehicle positions:**
  `GET https://api.data.gov.my/gtfs-realtime/vehicle-position/prasarana?category=<category>`
  → returns a GTFS-Realtime `FeedMessage` protobuf. Updated every ~30s
  upstream.
- **Static schedule data:**
  `GET https://api.data.gov.my/gtfs-static/prasarana?category=<category>`
  → returns a ZIP of GTFS text files (`routes.txt`, `stops.txt`, `trips.txt`,
  `stop_times.txt`, etc). Updated "as required" (no fixed cadence).
- Both endpoints **301-redirect** to a trailing-slash form
  (`/gtfs-realtime/vehicle-position/prasarana/?category=...`); follow
  redirects (`curl -L`, or `requests` default behavior) when fetching
  directly.

## Valid `category` values

`rapid-bus-kl`, `rapid-bus-mrtfeeder`, `rapid-bus-penang`. (`rapid-rail-kl`
has a static feed but no stable realtime feed yet.)

## Route ID resolution differs per category — this is the main gotcha

The realtime feed's `route_id` field is **not** the rider-facing route number
printed on the bus, and it is not even derived the same way across networks:

- **rapid-bus-kl:** realtime `route_id` == static `routes.txt` `route_id`
  (e.g. rider route "640" → static `route_id` `U6400` → realtime `route_id`
  `U6400`). Look up by matching `route_short_name` in `routes.txt`.
- **rapid-bus-mrtfeeder:** realtime `route_id` is the static feed's
  `route_long_name` (e.g. rider/internal code "T589"), **not** its numeric
  `route_id` (e.g. `30000171`). This was found empirically, not documented
  upstream — don't assume it's consistent with rapid-bus-kl's scheme.
- **rapid-bus-penang:** the official docs warn of known `trip_id`/`route_id`
  mismatches between the realtime and static feeds (errors E003/E004). Expect
  to need the same "match by substring after the service-id prefix" workaround
  the docs describe if working with this network.

When a user gives a rider-facing route number, resolve it against the static
`routes.txt` for the right category before querying live positions — don't
guess the realtime `route_id` format.

## Stop code resolution

Stop codes like `KL1308` live in `stops.txt`:

- **rapid-bus-mrtfeeder:** `stops.txt` has a dedicated `stop_code` column
  (e.g. `KL1308`, `PJ785`).
- **rapid-bus-kl:** `stops.txt` has **no** `stop_code` column — the rider
  code is embedded as a prefix inside `stop_name` instead (e.g.
  `"KL1306 ZON J, BANDAR BARU SRI PETALING (UTARA)"`). Match on that prefix.

Always resolve a stop code to `stop_lat`/`stop_lon` before calling
`estimate_arrival_time`.

## Data quality caveats (don't over-trust the numbers)

- `position.speed` is in **meters/second** per the GTFS-Realtime spec; the
  server converts to km/h for convenience, but verify unit assumptions before
  adding new fields.
- Reported speeds are sometimes clearly erroneous (observed values like
  80–160 km/h for urban buses). The official docs acknowledge occasional bad
  GPS/transponder data (validator rule E028: position outside the static
  coverage area). Flag implausible speeds to the user rather than presenting
  ETA estimates as precise.
- A vehicle not appearing in the live feed for a given route just means no
  bus on that route is currently reporting — it's a normal, common state, not
  an error. Most of a network's routes have zero live vehicles at any given
  moment.
- Downloading the static GTFS ZIP for a category is relatively heavy (the
  full feed, not a filtered query) — don't do it on every single tool call;
  fetch once per session/task and reuse the extracted files if resolving
  multiple routes or stops.
