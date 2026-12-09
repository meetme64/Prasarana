# Requirements Document

## Introduction

The Prasarana Transit MCP Server gives Kiro direct access to Malaysia's official
GTFS-Realtime open data feed (published by data.gov.my) for Prasarana-operated
bus networks — RapidKL buses, MRT feeder buses, and Rapid Penang buses. It
exposes two tools over the Model Context Protocol: one to fetch live vehicle
positions, and one to estimate when a specific vehicle will reach a given
destination. The server runs locally as a Python process and is registered in
both the workspace and global Kiro MCP configuration so it is available in any
Kiro session for this project (and, via the global config, any session).

## Requirements

### Requirement 1: Fetch live vehicle positions

**User Story:** As a Kiro user, I want to ask for the current locations of
Prasarana buses on a given network, so that I can see where vehicles are right
now without leaving my chat with Kiro.

#### Acceptance Criteria

1. WHEN the `get_live_bus_locations` tool is called with a `category` of
   `rapid-bus-kl`, `rapid-bus-mrtfeeder`, or `rapid-bus-penang` THEN the system
   SHALL fetch the corresponding GTFS-Realtime vehicle position feed from
   `https://api.data.gov.my/gtfs-realtime/vehicle-position/prasarana` and
   return the decoded vehicles.
2. WHEN the tool is called with an unsupported `category` value THEN the
   system SHALL raise a clear error naming the valid category values instead
   of calling the upstream API.
3. WHEN a `route_id` argument is supplied THEN the system SHALL return only
   vehicles whose feed entry matches that route.
4. WHEN a `vehicle_id` argument is supplied THEN the system SHALL return only
   the matching vehicle, if present.
5. WHEN the feed is successfully fetched THEN each returned vehicle SHALL
   include its vehicle id, route id, trip id, latitude, longitude, bearing,
   speed (in both m/s and km/h), and the feed's timestamp for that reading.
6. IF the upstream request fails (network error or non-2xx response) THEN the
   system SHALL raise an error describing the failure rather than returning
   partial or fabricated data.
7. IF the upstream response cannot be parsed as a GTFS-Realtime protobuf
   message THEN the system SHALL raise an error describing the parse failure.
8. WHEN the same category is requested again within 15 seconds of a prior
   successful fetch THEN the system SHALL return the cached result instead of
   re-fetching, since the upstream feed itself only refreshes every 30
   seconds.

### Requirement 2: Estimate arrival time for a specific vehicle

**User Story:** As a Kiro user, I want to ask when a specific bus will reach a
stop or coordinate, so that I can decide when to leave to catch it.

#### Acceptance Criteria

1. WHEN the `estimate_arrival_time` tool is called with a `vehicle_id`,
   destination latitude/longitude, and `category` THEN the system SHALL look
   up that vehicle's current position from the live feed for that category.
2. IF the vehicle id is not present in the current feed THEN the system SHALL
   return a clear error-style result explaining the vehicle was not found,
   rather than raising an unhandled exception.
3. WHEN the vehicle is found THEN the system SHALL compute the geodesic
   (straight-line) distance in kilometers between the vehicle's position and
   the destination.
4. WHEN the vehicle's feed entry reports a positive speed THEN the system
   SHALL use that speed to compute the estimated travel time.
5. IF the vehicle's feed entry reports no speed or a speed of zero THEN the
   system SHALL fall back to a caller-supplied (or default 20 km/h) average
   speed for the estimate, and SHALL indicate in the result that a fallback
   speed was used.
6. WHEN an estimate is computed THEN the system SHALL return the distance,
   the speed used, the estimated minutes to arrival, and an absolute UTC
   timestamp for the estimated arrival.
7. THE acceptance criteria above SHALL make clear to the caller that the
   estimate is a straight-line approximation, not a road-routed ETA.

### Requirement 3: Expose the tools over MCP

**User Story:** As a Kiro user, I want these tools to show up automatically
as callable tools in Kiro, so that I don't need any manual setup per session.

#### Acceptance Criteria

1. THE server SHALL register both tools under an MCP server named
   `prasarana-transit`, runnable via `python3 server.py` using the project's
   virtual environment interpreter.
2. THE server SHALL communicate over the `stdio` MCP transport.
3. THE server SHALL be registered in the workspace MCP configuration
   (`.kiro/settings/mcp.json`) so it is available whenever this workspace is
   open.
4. THE server SHALL also be registered in the user's global MCP configuration
   (`~/.kiro/settings/mcp.json`) so it is available across workspaces.
5. IF either MCP configuration file is malformed JSON THEN Kiro SHALL fail to
   load the affected server, so configuration edits SHALL be validated as
   syntactically correct JSON before being considered complete.

### Requirement 4: Resolve rider-facing route numbers and stop codes

**User Story:** As a Kiro user, I want to refer to buses and stops by the
numbers/codes riders actually see (e.g. route "640", stop "KL1306"), so that I
don't need to know internal GTFS identifiers.

#### Acceptance Criteria

1. WHEN a user supplies a rider-facing route number THEN the system (with
   Kiro's assistance, by cross-referencing the GTFS static feed's
   `routes.txt`) SHALL resolve it to the `route_id` (or, for the MRT feeder
   network, the realtime feed's own route code) used by the realtime feed
   before querying live positions.
2. WHEN a user supplies a stop code THEN the system SHALL resolve it to a
   latitude/longitude via the GTFS static feed's `stops.txt` before calling
   `estimate_arrival_time`.
3. IF a supplied route number or stop code cannot be resolved THEN Kiro SHALL
   report that it was not found and SHALL surface close/candidate matches
   rather than guessing silently.
