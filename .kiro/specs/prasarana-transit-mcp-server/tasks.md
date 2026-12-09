# Implementation Plan

- [x] 1. Set up the Python project environment
  - Create `prasarana-mcp/` with a dedicated virtual environment
  - Install `mcp`, `gtfs-realtime-bindings`, `requests`, `geopy`
  - _Requirements: 3.1_

- [x] 2. Implement the shared live-feed fetch helper
  - [x] 2.1 Build `_fetch_vehicle_positions(category)` to call
        `https://api.data.gov.my/gtfs-realtime/vehicle-position/prasarana`
        and parse the GTFS-Realtime protobuf response
    - _Requirements: 1.1, 1.6, 1.7_
  - [x] 2.2 Validate `category` against the three supported values and raise
        a clear error otherwise
    - _Requirements: 1.2_
  - [x] 2.3 Project each feed entity into a plain dict with vehicle id, route,
        trip, position, bearing, speed (m/s and km/h), and timestamp
    - _Requirements: 1.5_
  - [x] 2.4 Add a short-lived (15s) in-memory cache keyed by category
    - _Requirements: 1.8_

- [x] 3. Implement `get_live_bus_locations` tool
  - [x] 3.1 Wire the tool to `_fetch_vehicle_positions`
    - _Requirements: 1.1_
  - [x] 3.2 Add optional `route_id` and `vehicle_id` filtering
    - _Requirements: 1.3, 1.4_
  - [x] 3.3 Return `{category, count, vehicles}`
    - _Requirements: 1.5_

- [x] 4. Implement `estimate_arrival_time` tool
  - [x] 4.1 Look up the requested vehicle from the live feed; return a soft
        error result if not found
    - _Requirements: 2.1, 2.2_
  - [x] 4.2 Compute geodesic distance to the destination with `geopy`
    - _Requirements: 2.3_
  - [x] 4.3 Choose the vehicle's own speed when positive, else the fallback
        average speed, and flag which was used
    - _Requirements: 2.4, 2.5_
  - [x] 4.4 Compute ETA minutes and an absolute UTC ETA timestamp
    - _Requirements: 2.6, 2.7_

- [x] 5. Register the MCP server with Kiro
  - [x] 5.1 Confirm the server runs over `stdio` via
        `mcp_server.run(transport="stdio")`
    - _Requirements: 3.1, 3.2_
  - [x] 5.2 Add a `prasarana-transit` entry to the workspace
        `.kiro/settings/mcp.json`
    - _Requirements: 3.3_
  - [x] 5.3 Add the same entry to the global `~/.kiro/settings/mcp.json`
    - _Requirements: 3.4_
  - [x] 5.4 Validate both config files as syntactically correct JSON (a stray
        brace in the global file was found and fixed)
    - _Requirements: 3.5_

- [x] 6. Verify end-to-end against the live feed
  - [x] 6.1 Confirm both tools register with complete input schemas
  - [x] 6.2 Exercise `get_live_bus_locations` and `estimate_arrival_time`
        against the real upstream feed (not mocked)
  - [x] 6.3 Exercise the invalid-category and unknown-vehicle error paths
    - _Requirements: 1.2, 2.2_

- [ ] 7. (Optional, not yet started) Add route/stop resolution helper
  - Resolve rider-facing route numbers and stop codes (e.g. "640" →
    `U6400`, "KL1306" → coordinates) from the static GTFS feed, so this
    doesn't need to be done manually per query
  - _Requirements: 4.1, 4.2, 4.3_
