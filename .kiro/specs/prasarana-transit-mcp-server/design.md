# Design Document

## Overview

A single-file Python MCP server (`prasarana-mcp/server.py`) that wraps
Malaysia's official GTFS-Realtime open data API for Prasarana bus networks
and exposes two MCP tools: `get_live_bus_locations` and
`estimate_arrival_time`. The server has no persistent storage; every call
re-derives its answer from a live (optionally short-cached) upstream fetch.

## Architecture

```mermaid
flowchart LR
    subgraph Kiro
        A[Kiro Agent]
    end
    subgraph "prasarana-mcp/server.py (stdio MCP server)"
        B[get_live_bus_locations]
        C[estimate_arrival_time]
        D[_fetch_vehicle_positions]
        E[(15s in-memory cache)]
    end
    F[api.data.gov.my\nGTFS-Realtime feed]

    A -- MCP tool call --> B
    A -- MCP tool call --> C
    B --> D
    C --> D
    D <--> E
    D -- HTTPS GET + protobuf --> F
```

- **Transport:** `stdio`, launched by Kiro as a child process using the
  project's venv interpreter (`prasarana-mcp/.venv/bin/python3 server.py`).
- **Framework:** `mcp` Python SDK v2 (`mcp.server.mcpserver.MCPServer`), which
  replaced the v1 `FastMCP` class. Tools are registered with the
  `@mcp_server.tool()` decorator; the SDK derives each tool's JSON schema from
  the function's type hints and docstring.
- **Upstream data:** `https://api.data.gov.my/gtfs-realtime/vehicle-position/prasarana?category=<category>`,
  a public, unauthenticated, CC BY 4.0-licensed endpoint returning a
  GTFS-Realtime `FeedMessage` protobuf. Decoded with the
  `gtfs-realtime-bindings` package.

## Components and Interfaces

### `_fetch_vehicle_positions(category: str) -> list[dict]`

Internal helper shared by both tools.

1. Validates `category` against `VALID_CATEGORIES` =
   `("rapid-bus-kl", "rapid-bus-mrtfeeder", "rapid-bus-penang")`; raises
   `ValueError` otherwise.
2. Checks an in-memory `_cache: dict[category -> (monotonic_time, vehicles)]`
   with a 15-second TTL. The upstream feed itself only updates every 30
   seconds (per the official docs), so a short local cache avoids redundant
   calls when both tools are invoked back-to-back without serving stale data
   for more than half the feed's own refresh interval.
3. On a cache miss, performs `requests.get(..., timeout=10)`, raises
   `RuntimeError` on any `requests.exceptions.RequestException` or non-2xx
   status.
4. Parses the response body with
   `gtfs_realtime_pb2.FeedMessage().ParseFromString(...)`, raising
   `RuntimeError` on decode failure.
5. Projects each `FeedEntity.vehicle` into a plain dict: `entity_id`,
   `vehicle_id`, `vehicle_label`, `route_id`, `trip_id`, `latitude`,
   `longitude`, `bearing`, `speed_mps`, `speed_kmh` (derived, ×3.6), `timestamp`
   (ISO 8601, UTC), `category`.

### Tool: `get_live_bus_locations(category, route_id=None, vehicle_id=None) -> dict`

Calls `_fetch_vehicle_positions`, then applies optional equality filters on
`route_id` and `vehicle_id`. Returns `{category, count, vehicles}`.

### Tool: `estimate_arrival_time(vehicle_id, destination_latitude, destination_longitude, category="rapid-bus-kl", average_speed_kmh=20.0) -> dict`

1. Fetches live vehicles for `category` and finds the one matching
   `vehicle_id`. If absent, returns `{"error": "..."}` (a soft failure the
   caller can display, not an exception — the vehicle simply not currently
   reporting is an expected, common case, not a bug).
2. Computes distance with `geopy.distance.geodesic((vehicle_lat, vehicle_lon),
   (dest_lat, dest_lon)).km`.
3. Chooses the speed to use: the vehicle's own `speed_kmh` if it is truthy and
   positive, otherwise `average_speed_kmh`, flagging `used_fallback_speed`.
4. `eta_minutes = distance_km / speed_kmh * 60`.
5. Returns vehicle position, destination, distance, speed used, fallback flag,
   ETA in minutes, and an absolute ISO 8601 UTC ETA timestamp.

This is a straight-line estimate; it does not account for road geometry,
traffic, or intermediate stops, and the docstring/response are explicit about
that limitation so callers (Kiro, and through it the user) don't overstate its
precision.

## Data Models

Vehicle dict (shared shape returned by both tools):

| Field         | Type          | Notes                                   |
|---------------|---------------|------------------------------------------|
| `entity_id`   | str           | GTFS-Realtime feed entity id            |
| `vehicle_id`  | str \| None   | Vehicle identifier from the feed        |
| `vehicle_label` | str \| None | Often empty in this feed                |
| `route_id`    | str \| None   | Realtime feed's own route code          |
| `trip_id`     | str \| None   | Realtime feed's own trip code           |
| `latitude`    | float         |                                          |
| `longitude`   | float         |                                          |
| `bearing`     | float \| None | Degrees                                 |
| `speed_mps`   | float \| None | As reported by the feed                 |
| `speed_kmh`   | float \| None | Derived (`speed_mps * 3.6`)             |
| `timestamp`   | str \| None   | ISO 8601 UTC                             |
| `category`    | str           | Echoes the requested category           |

## Route and Stop Identifier Resolution

The realtime feed's `route_id` is **not** the rider-facing route number, and
the mapping differs by network:

- **rapid-bus-kl:** the static feed's `routes.txt` `route_id` (e.g. `U6400`
  for route "640") is used directly as the realtime `route_id`.
- **rapid-bus-mrtfeeder:** the static feed's numeric `route_id` is
  *not* what appears in the realtime feed; instead the realtime feed uses the
  static feed's `route_long_name` (e.g. `T589`) as its `route_id`. This was
  discovered empirically while exercising the tools and is not documented by
  the upstream API.
- **Stop codes** (e.g. `KL1308`) live in the static feed's `stops.txt`
  (`stop_code` column for MRT feeder; embedded in `stop_name` for rapid-bus-kl,
  which has no separate `stop_code` column) and must be resolved to
  lat/lon before calling `estimate_arrival_time`.

This resolution step is **not implemented inside `server.py`** — the server's
tools only operate on realtime `route_id`/`vehicle_id` and raw coordinates.
Resolution from rider-facing numbers is done ad hoc by fetching and grepping
the static GTFS ZIP (`https://api.data.gov.my/gtfs-static/prasarana?category=<category>`)
when needed. A future enhancement could add a `resolve_route` /
`resolve_stop` tool backed by a cached copy of the static feed (see Future
Enhancements below).

## Error Handling

| Condition                               | Behavior                                      |
|------------------------------------------|------------------------------------------------|
| Invalid `category`                       | `ValueError` with the list of valid values     |
| Upstream network/HTTP failure            | `RuntimeError` describing the failure          |
| Unparseable protobuf response            | `RuntimeError` describing the parse failure    |
| `vehicle_id` not found (estimate tool)   | Soft `{"error": "..."}` return, no exception   |
| Zero/negative computed speed             | `eta_minutes` returned as `None`               |

Exceptions propagate to the MCP framework, which surfaces them to Kiro as
tool-call errors; soft errors (missing vehicle) are returned as normal tool
results so Kiro can relay a clear message without treating the call as
failed.

## Configuration

The server must be registered as an MCP server entry pointing at the venv
interpreter and `server.py`, in:

- **Workspace config:** `.kiro/settings/mcp.json` (this project only)
- **Global config:** `~/.kiro/settings/mcp.json` (all workspaces)

```json
{
  "mcpServers": {
    "prasarana-transit": {
      "command": "<abs path>/prasarana-mcp/.venv/bin/python3",
      "args": ["<abs path>/prasarana-mcp/server.py"],
      "disabled": false,
      "autoApprove": []
    }
  }
}
```

Both files are edited by the user directly — Kiro's tool-level permission
policy denies direct writes to MCP config files from within an agent session,
by design, since these files define commands the IDE will execute.

## Testing Strategy

No automated test suite is required for this feature at this time (not
requested). Verification performed during implementation:

- Imported `server.py` directly and called
  `mcp_server.list_tools()` to confirm both tools register with correct,
  schema-complete inputs.
- Called `get_live_bus_locations` and `estimate_arrival_time` directly
  against the live upstream feed (not mocked) to confirm end-to-end decoding,
  filtering, and ETA math produce sane results.
- Exercised the error paths explicitly: an invalid `category` and an unknown
  `vehicle_id`, confirming the documented error shapes.
- Validated both `mcp.json` files with a JSON parser after edits.

If automated tests are wanted later, the natural seams are: mock
`requests.get` to return a captured protobuf fixture and assert
`_fetch_vehicle_positions`'s parsed output; and unit-test the ETA arithmetic
in `estimate_arrival_time` with synthetic vehicle dicts (no network).

## Future Enhancements (not in scope)

- A `resolve_route`/`resolve_stop` tool backed by a locally cached static
  GTFS feed, so rider-facing numbers/codes can be resolved without manual
  grepping.
- Support for KTMB and BAS.MY realtime feeds, which the same upstream API
  exposes under different `<agency>`/`<category>` values.
- Trip updates / service alerts, once data.gov.my ships them (planned 2026
  per the official docs).
