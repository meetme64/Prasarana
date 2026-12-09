"""MCP server exposing live Prasarana (RapidKL) bus data to Kiro.

Tools:
  - get_live_bus_locations: fetch current vehicle positions from the official
    GTFS-Realtime feed published at https://api.data.gov.my/gtfs-realtime
  - estimate_arrival_time: estimate when a specific bus will reach a
    destination, based on its live position and speed.

Data source: Malaysia's official Open API (data.gov.my), GTFS-Realtime feed
for Prasarana, licensed under CC BY 4.0. No API key required.
Docs: https://developer.data.gov.my/realtime-api/gtfs-realtime
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Literal, Optional

import requests
from geopy.distance import geodesic
from google.transit import gtfs_realtime_pb2
from mcp.server.mcpserver import MCPServer

GTFS_RT_URL = "https://api.data.gov.my/gtfs-realtime/vehicle-position/prasarana"
VALID_CATEGORIES = ("rapid-bus-kl", "rapid-bus-mrtfeeder", "rapid-bus-penang")

# Average urban bus speed (km/h) used as a fallback when a vehicle's feed
# entry does not report its own speed.
DEFAULT_AVERAGE_SPEED_KMH = 20.0

# The feed is only refreshed every 30s server-side (per the official docs),
# so a short local cache avoids hammering the public API when both tools are
# called back-to-back.
_CACHE_TTL_SECONDS = 15
_cache: dict[str, tuple[float, list[dict]]] = {}

mcp_server = MCPServer(
    name="prasarana-transit",
    instructions=(
        "Tools for querying live Prasarana (RapidKL) bus positions and "
        "estimating arrival times from Malaysia's official GTFS-Realtime "
        "open data feed."
    ),
)


def _fetch_vehicle_positions(category: str) -> list[dict]:
    """Fetch and parse the GTFS-Realtime vehicle position feed for a category.

    Returns a list of plain dicts (one per vehicle) so both tools can share
    this logic. Results are cached briefly since the upstream feed only
    updates every ~30 seconds.
    """
    if category not in VALID_CATEGORIES:
        raise ValueError(
            f"Invalid category '{category}'. Must be one of: {', '.join(VALID_CATEGORIES)}"
        )

    now = time.monotonic()
    cached = _cache.get(category)
    if cached and now - cached[0] < _CACHE_TTL_SECONDS:
        return cached[1]

    try:
        response = requests.get(
            GTFS_RT_URL, params={"category": category}, timeout=10
        )
        response.raise_for_status()
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(f"Failed to fetch GTFS-Realtime feed: {exc}") from exc

    feed = gtfs_realtime_pb2.FeedMessage()
    try:
        feed.ParseFromString(response.content)
    except Exception as exc:  # protobuf raises generic DecodeError
        raise RuntimeError(f"Failed to parse GTFS-Realtime feed: {exc}") from exc

    vehicles: list[dict] = []
    for entity in feed.entity:
        if not entity.HasField("vehicle"):
            continue
        vp = entity.vehicle
        position = vp.position

        timestamp_iso = None
        if vp.HasField("timestamp") and vp.timestamp:
            timestamp_iso = datetime.fromtimestamp(
                vp.timestamp, tz=timezone.utc
            ).isoformat()

        vehicles.append(
            {
                "entity_id": entity.id,
                "vehicle_id": vp.vehicle.id if vp.HasField("vehicle") else None,
                "vehicle_label": vp.vehicle.label if vp.HasField("vehicle") else None,
                "route_id": vp.trip.route_id if vp.HasField("trip") else None,
                "trip_id": vp.trip.trip_id if vp.HasField("trip") else None,
                "latitude": position.latitude,
                "longitude": position.longitude,
                "bearing": position.bearing if position.HasField("bearing") else None,
                # GTFS-Realtime speed is in meters/second; expose km/h too.
                "speed_mps": position.speed if position.HasField("speed") else None,
                "speed_kmh": (
                    position.speed * 3.6 if position.HasField("speed") else None
                ),
                "timestamp": timestamp_iso,
                "category": category,
            }
        )

    _cache[category] = (now, vehicles)
    return vehicles


@mcp_server.tool()
def get_live_bus_locations(
    category: Literal["rapid-bus-kl", "rapid-bus-mrtfeeder", "rapid-bus-penang"] = "rapid-bus-kl",
    route_id: Optional[str] = None,
    vehicle_id: Optional[str] = None,
) -> dict:
    """Fetch live bus locations from Prasarana's official GTFS-Realtime feed.

    Args:
        category: Which Prasarana bus network to query. One of
            "rapid-bus-kl", "rapid-bus-mrtfeeder", or "rapid-bus-penang".
        route_id: Optional GTFS route_id to filter results to a single route.
        vehicle_id: Optional vehicle id to filter results to a single bus.

    Returns:
        A dict with the category queried, the count of vehicles returned,
        and a list of vehicles with their id, route, trip, latitude,
        longitude, bearing, speed (m/s and km/h), and feed timestamp.
    """
    vehicles = _fetch_vehicle_positions(category)

    if route_id is not None:
        vehicles = [v for v in vehicles if v["route_id"] == route_id]
    if vehicle_id is not None:
        vehicles = [v for v in vehicles if v["vehicle_id"] == vehicle_id]

    return {
        "category": category,
        "count": len(vehicles),
        "vehicles": vehicles,
    }


@mcp_server.tool()
def estimate_arrival_time(
    vehicle_id: str,
    destination_latitude: float,
    destination_longitude: float,
    category: Literal["rapid-bus-kl", "rapid-bus-mrtfeeder", "rapid-bus-penang"] = "rapid-bus-kl",
    average_speed_kmh: float = DEFAULT_AVERAGE_SPEED_KMH,
) -> dict:
    """Estimate when a specific bus will reach a destination point.

    Looks up the bus's live position from the GTFS-Realtime feed, computes
    the great-circle distance to the destination with geopy, and divides by
    the bus's own reported speed (if available and moving) or the supplied
    fallback average speed to estimate travel time. This is a straight-line
    estimate, not a road/route-aware ETA.

    Args:
        vehicle_id: The GTFS-Realtime vehicle id of the bus to track.
        destination_latitude: Latitude of the destination (e.g. a bus stop).
        destination_longitude: Longitude of the destination.
        category: Which Prasarana bus network the vehicle belongs to.
        average_speed_kmh: Fallback speed (km/h) used when the vehicle isn't
            currently reporting a nonzero speed. Defaults to 20 km/h, a
            typical urban bus average.

    Returns:
        A dict with the vehicle's current position, distance to the
        destination (km), the speed used for the estimate, the estimated
        time of arrival in minutes, and an ISO timestamp for that ETA.
    """
    vehicles = _fetch_vehicle_positions(category)
    vehicle = next((v for v in vehicles if v["vehicle_id"] == vehicle_id), None)

    if vehicle is None:
        return {
            "error": (
                f"Vehicle '{vehicle_id}' not found in the live '{category}' feed. "
                "It may be offline, out of service, or the id may be incorrect."
            )
        }

    origin = (vehicle["latitude"], vehicle["longitude"])
    destination = (destination_latitude, destination_longitude)
    distance_km = geodesic(origin, destination).km

    speed_kmh = vehicle["speed_kmh"]
    used_fallback_speed = not speed_kmh or speed_kmh <= 0
    if used_fallback_speed:
        speed_kmh = average_speed_kmh

    eta_minutes = (distance_km / speed_kmh) * 60 if speed_kmh > 0 else None
    eta_iso = None
    if eta_minutes is not None:
        eta_iso = datetime.now(timezone.utc).fromtimestamp(
            time.time() + eta_minutes * 60, tz=timezone.utc
        ).isoformat()

    return {
        "vehicle_id": vehicle_id,
        "category": category,
        "vehicle_position": {
            "latitude": vehicle["latitude"],
            "longitude": vehicle["longitude"],
            "timestamp": vehicle["timestamp"],
        },
        "destination": {
            "latitude": destination_latitude,
            "longitude": destination_longitude,
        },
        "distance_km": round(distance_km, 3),
        "speed_kmh_used": round(speed_kmh, 1),
        "used_fallback_speed": used_fallback_speed,
        "eta_minutes": round(eta_minutes, 1) if eta_minutes is not None else None,
        "eta_timestamp_utc": eta_iso,
    }


if __name__ == "__main__":
    mcp_server.run(transport="stdio")
