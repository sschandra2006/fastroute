"""Google Routes API, TomTom & OSRM live traffic routing client with caching."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import boto3
import httpx
from botocore.exceptions import BotoCoreError, ClientError

from config import Settings
from data.google_maps import LiveRoadRoute, fetch_google_routes
from data.gtfs_loader import CorridorEdge, CorridorGraph
from data.multimodal_hubs import dist_km
from models import SegmentState, StopNode

_MEMORY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_OSRM_CACHE: dict[
    tuple[str, str], tuple[float, float, float, list[tuple[float, float]]]
] = {}
_GOOGLE_LEG_CACHE: dict[tuple[str, str], tuple[float, LiveRoadRoute]] = {}

# Urban corridor legs affected by Secunderabad/Trimulgherry congestion spikes.
_SEC_CONGESTION_LEGS = {("ALWL", "SEC"), ("SEC", "GDM")}
_LATERAL_SPILLOVER_FACTOR = 0.25


def _cache_get(key: str, settings: Settings) -> dict[str, Any] | None:
    now = time.time()
    cached = _MEMORY_CACHE.get(key)
    if cached and cached[0] > now:
        return cached[1]
    if not settings.ddb_table:
        return None
    try:
        ddb = boto3.resource("dynamodb", region_name=settings.aws_region).Table(settings.ddb_table)
        item = ddb.get_item(Key={"pk": key}).get("Item")
        if item and float(item.get("expires_at", 0)) > now:
            payload = dict(json.loads(str(item["payload"])))
            _MEMORY_CACHE[key] = (float(item["expires_at"]), payload)
            return payload
    except (BotoCoreError, ClientError, ValueError, KeyError):
        return None
    return None


def _cache_put(key: str, payload: dict[str, Any], settings: Settings) -> None:
    expires_at = time.time() + settings.cache_ttl_seconds
    _MEMORY_CACHE[key] = (expires_at, payload)
    if not settings.ddb_table:
        return
    try:
        ddb = boto3.resource("dynamodb", region_name=settings.aws_region).Table(settings.ddb_table)
        ddb.put_item(
            Item={
                "pk": key,
                "expires_at": int(expires_at),
                "payload": json.dumps(payload),
            }
        )
    except (BotoCoreError, ClientError):
        return


def _fallback_geometry(origin: StopNode, dest: StopNode) -> list[tuple[float, float]]:
    return [(origin.lat, origin.lon), (dest.lat, dest.lon)]


async def _fetch_osrm_leg(
    client: httpx.AsyncClient,
    edge: CorridorEdge,
    graph: CorridorGraph,
    settings: Settings,
) -> tuple[float, float, list[tuple[float, float]], str]:
    """Fetch genuine OpenStreetMap road distance, travel time, and geometry from OSRM."""
    key = (edge.from_id, edge.to_id)
    now = time.time()
    cached = _OSRM_CACHE.get(key)
    if cached and cached[0] > now:
        return cached[1], cached[2], cached[3], "osrm_road_live"

    origin = graph.stops[edge.from_id]
    dest = graph.stops[edge.to_id]
    overview = "full" if edge.distance_km < 35.0 else "simplified"
    url = (
        f"https://router.project-osrm.org/route/v1/driving/"
        f"{origin.lon},{origin.lat};{dest.lon},{dest.lat}"
    )
    try:
        resp = await client.get(
            url,
            params={"overview": overview, "geometries": "geojson"},
        )
        resp.raise_for_status()
        route = resp.json()["routes"][0]
        dist_km = round(float(route["distance"]) / 1000.0, 2)
        bus_factor = 1.12 if edge.service_type == "trunk" else 1.18
        dur_min = round((float(route["duration"]) / 60.0) * bus_factor, 1)
        coords = route["geometry"]["coordinates"]
        points = [(round(float(lat), 5), round(float(lon), 5)) for lon, lat in coords]
        if len(points) >= 2:
            _OSRM_CACHE[key] = (now + settings.cache_ttl_seconds, dist_km, dur_min, points)
            return dist_km, dur_min, points, "osrm_road_live"
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        pass

    fallback_pts = _fallback_geometry(origin, dest)
    return edge.distance_km, edge.base_duration_min, fallback_pts, "baseline_fallback"


async def _fetch_google_edge(
    client: httpx.AsyncClient,
    edge: CorridorEdge,
    graph: CorridorGraph,
    settings: Settings,
) -> LiveRoadRoute | None:
    if not settings.google_maps_api_key:
        return None
    key = (edge.from_id, edge.to_id)
    now = time.time()
    cached = _GOOGLE_LEG_CACHE.get(key)
    if cached and cached[0] > now:
        return cached[1]
    origin = graph.stops[edge.from_id]
    dest = graph.stops[edge.to_id]
    routes = await fetch_google_routes(
        client, origin.lat, origin.lon, dest.lat, dest.lon, settings.google_maps_api_key
    )
    if routes:
        _GOOGLE_LEG_CACHE[key] = (now + settings.cache_ttl_seconds, routes[0])
        return routes[0]
    return None


async def _fetch_tomtom_leg(
    client: httpx.AsyncClient,
    edge: CorridorEdge,
    graph: CorridorGraph,
    settings: Settings,
) -> tuple[float, float, str, list[tuple[float, float]] | None] | None:
    origin = graph.stops[edge.from_id]
    dest = graph.stops[edge.to_id]
    cache_key = f"tomtom:{edge.from_id}->{edge.to_id}"
    cached = _cache_get(cache_key, settings)
    if cached is not None:
        raw_pts = cached.get("points")
        pts = (
            [(float(p[0]), float(p[1])) for p in raw_pts]
            if isinstance(raw_pts, list)
            else None
        )
        return (
            float(cached["distance_km"]),
            float(cached["duration_min"]),
            "tomtom_live",
            pts,
        )

    url = (
        f"https://api.tomtom.com/routing/1/calculateRoute/"
        f"{origin.lat},{origin.lon}:{dest.lat},{dest.lon}/json"
    )
    params = {
        "key": settings.tomtom_api_key,
        "traffic": "true",
        "travelMode": "car",
    }
    try:
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        route = resp.json()["routes"][0]
        summary = route["summary"]
        distance_km = round(float(summary["lengthInMeters"]) / 1000.0, 2)
        duration_min = round(float(summary["travelTimeInSeconds"]) / 60.0, 1)
        leg_points = route.get("legs", [{}])[0].get("points", [])
        pts = [
            (round(float(p["latitude"]), 5), round(float(p["longitude"]), 5))
            for p in leg_points
        ]
        _cache_put(
            cache_key,
            {
                "distance_km": distance_km,
                "duration_min": duration_min,
                "points": pts if len(pts) >= 2 else None,
            },
            settings,
        )
        return distance_km, duration_min, "tomtom_live", pts if len(pts) >= 2 else None
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return None


def _apply_simulation(
    edge: CorridorEdge,
    distance_km: float,
    base_duration_min: float,
    live_duration_min: float,
    source: str,
    geometry: list[tuple[float, float]],
    simulated_delay_min: float,
) -> SegmentState:
    base_delay = max(0.0, live_duration_min - base_duration_min)
    extra_delay = 0.0
    final_source = source
    if simulated_delay_min > 0:
        final_source = "simulated"
        if (edge.from_id, edge.to_id) in _SEC_CONGESTION_LEGS:
            extra_delay = round(simulated_delay_min * 0.55, 1)
        elif edge.from_id in {"ALWL", "SUCH"} and edge.to_id in {"SUCH", "GDM"}:
            extra_delay = round(simulated_delay_min * _LATERAL_SPILLOVER_FACTOR * 0.4, 1)

    total_delay = round(base_delay + extra_delay, 1)
    effective = round(max(live_duration_min, base_duration_min) + extra_delay, 1)
    return SegmentState(
        from_id=edge.from_id,
        to_id=edge.to_id,
        distance_km=distance_km,
        base_duration_min=base_duration_min,
        traffic_delay_min=total_delay,
        effective_duration_min=effective,
        geometry=geometry,
        source=final_source,  # type: ignore[arg-type]
    )


async def fetch_corridor_segments(
    graph: CorridorGraph,
    settings: Settings,
    simulated_delay_min: float = 0.0,
) -> list[SegmentState]:
    """Return road-snapped segments using Google Routes API -> TomTom -> OSRM."""
    edges = list(graph.edges.values())
    google_results: list[LiveRoadRoute | None] = [None] * len(edges)
    tomtom_results: list[tuple[float, float, str, list[tuple[float, float]] | None] | None] = [
        None
    ] * len(edges)

    async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
        if settings.google_maps_api_key:
            google_results = list(
                await asyncio.gather(
                    *[_fetch_google_edge(client, edge, graph, settings) for edge in edges]
                )
            )
        elif settings.tomtom_api_key:
            tomtom_results = list(
                await asyncio.gather(
                    *[_fetch_tomtom_leg(client, edge, graph, settings) for edge in edges]
                )
            )
        osrm_results = list(
            await asyncio.gather(
                *[_fetch_osrm_leg(client, edge, graph, settings) for edge in edges]
            )
        )

    segments: list[SegmentState] = []
    for edge, g_res, tt_res, (osrm_dist, osrm_dur, osrm_geom, osrm_src) in zip(
        edges, google_results, tomtom_results, osrm_results, strict=True
    ):
        if g_res is not None:
            segments.append(
                _apply_simulation(
                    edge,
                    g_res.distance_km,
                    g_res.static_duration_min,
                    g_res.live_duration_min,
                    "google_routes_live",
                    g_res.points,
                    simulated_delay_min,
                )
            )
        elif tt_res is not None:
            dist_km, dur_min, src, tomtom_geom = tt_res
            segments.append(
                _apply_simulation(
                    edge,
                    dist_km,
                    edge.base_duration_min,
                    dur_min,
                    src,
                    tomtom_geom or osrm_geom,
                    simulated_delay_min,
                )
            )
        else:
            segments.append(
                _apply_simulation(
                    edge,
                    osrm_dist,
                    edge.base_duration_min,
                    osrm_dur,
                    osrm_src,
                    osrm_geom,
                    simulated_delay_min,
                )
            )
    return segments


async def fetch_live_pair_routes(
    origin: StopNode,
    dest: StopNode,
    settings: Settings,
) -> list[LiveRoadRoute]:
    """Fetch real-time road route alternatives between any two arbitrary coordinates."""
    async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
        if settings.google_maps_api_key:
            google_routes = await fetch_google_routes(
                client,
                origin.lat,
                origin.lon,
                dest.lat,
                dest.lon,
                settings.google_maps_api_key,
                alternatives=True,
            )
            if google_routes:
                return google_routes

        url = (
            f"https://router.project-osrm.org/route/v1/driving/"
            f"{origin.lon},{origin.lat};{dest.lon},{dest.lat}"
        )
        try:
            resp = await client.get(
                url,
                params={"overview": "full", "geometries": "geojson", "alternatives": "true"},
            )
            resp.raise_for_status()
            routes: list[LiveRoadRoute] = []
            for idx, rt in enumerate(resp.json().get("routes", [])[:2]):
                dist_km = round(float(rt["distance"]) / 1000.0, 2)
                dur_min = round(float(rt["duration"]) / 60.0, 1)
                coords = rt["geometry"]["coordinates"]
                pts = [(round(float(lat), 5), round(float(lon), 5)) for lon, lat in coords]
                if dist_km > 0 and len(pts) >= 2:
                    routes.append(
                        LiveRoadRoute(
                            distance_km=dist_km,
                            live_duration_min=dur_min,
                            static_duration_min=dur_min,
                            points=pts,
                            summary=f"Road Route {idx + 1}",
                            source="osrm_road_live",
                        )
                    )
            if routes:
                return routes
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            pass

    return []


CoordPairKey = tuple[float, float, float, float]
_PAIR_CACHE: dict[CoordPairKey, tuple[float, LiveRoadRoute]] = {}


def coord_pair_key(
    a_lat: float,
    a_lon: float,
    b_lat: float,
    b_lon: float,
) -> CoordPairKey:
    """Return a canonical coordinate-pair cache key (never keyed by shared CUSTOM IDs)."""
    return (round(a_lat, 4), round(a_lon, 4), round(b_lat, 4), round(b_lon, 4))


async def _fetch_single_road_pair(
    client: httpx.AsyncClient,
    a_lat: float,
    a_lon: float,
    b_lat: float,
    b_lon: float,
    settings: Settings,
) -> LiveRoadRoute | None:
    direct_km = dist_km(a_lat, a_lon, b_lat, b_lon)
    if direct_km < 0.05:
        return None
    min_physical_km = direct_km * 0.90
    key = coord_pair_key(a_lat, a_lon, b_lat, b_lon)
    now = time.time()
    cached = _PAIR_CACHE.get(key)
    if cached and cached[0] > now and cached[1].distance_km >= min_physical_km:
        return cached[1]

    if settings.google_maps_api_key:
        g_routes = await fetch_google_routes(
            client, a_lat, a_lon, b_lat, b_lon, settings.google_maps_api_key
        )
        valid_g = [r for r in g_routes if r.distance_km >= min_physical_km]
        if valid_g:
            _PAIR_CACHE[key] = (now + settings.cache_ttl_seconds, valid_g[0])
            return valid_g[0]

    url = f"https://router.project-osrm.org/route/v1/driving/{a_lon},{a_lat};{b_lon},{b_lat}"
    try:
        resp = await client.get(url, params={"overview": "simplified", "geometries": "geojson"})
        resp.raise_for_status()
        rt = resp.json()["routes"][0]
        dist_val = round(float(rt["distance"]) / 1000.0, 2)
        dur_min = round(float(rt["duration"]) / 60.0, 1)
        coords = rt["geometry"]["coordinates"]
        pts = [(round(float(lat), 5), round(float(lon), 5)) for lon, lat in coords]
        if dist_val >= min_physical_km and len(pts) >= 2:
            res = LiveRoadRoute(
                distance_km=dist_val,
                live_duration_min=dur_min,
                static_duration_min=dur_min,
                points=pts,
                summary="Road Path",
                source="osrm_road_live",
            )
            _PAIR_CACHE[key] = (now + settings.cache_ttl_seconds, res)
            return res
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        pass
    return None


async def fetch_batch_road_legs(
    pairs: list[tuple[str, float, float, str, float, float]],
    settings: Settings,
) -> dict[CoordPairKey, LiveRoadRoute]:
    """Fetch multiple road legs concurrently, keyed strictly by rounded (lat, lon) pairs."""
    if not pairs:
        return {}
    # Deduplicate coordinate pairs so each physical leg is fetched once.
    unique_coords: list[CoordPairKey] = []
    seen: set[CoordPairKey] = set()
    for _, a_lat, a_lon, _, b_lat, b_lon in pairs:
        ckey = coord_pair_key(a_lat, a_lon, b_lat, b_lon)
        if ckey not in seen:
            seen.add(ckey)
            unique_coords.append(ckey)

    async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
        results = await asyncio.gather(
            *[
                _fetch_single_road_pair(client, a_lat, a_lon, b_lat, b_lon, settings)
                for a_lat, a_lon, b_lat, b_lon in unique_coords
            ]
        )
    out: dict[CoordPairKey, LiveRoadRoute] = {}
    for ckey, res in zip(unique_coords, results, strict=True):
        if res is not None:
            out[ckey] = res
    return out


async def fetch_live_transit_routes(
    origin: StopNode,
    dest: StopNode,
    settings: Settings,
) -> list[LiveRoadRoute]:
    """Fetch live transit routes from Google Routes API when GOOGLE_MAPS_API_KEY is set."""
    if not settings.google_maps_api_key:
        return []
    async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
        return await fetch_google_routes(
            client,
            origin.lat,
            origin.lon,
            dest.lat,
            dest.lon,
            settings.google_maps_api_key,
            alternatives=False,
            travel_mode="TRANSIT",
        )
