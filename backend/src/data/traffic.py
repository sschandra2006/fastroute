"""Google Routes API, TomTom & OSRM live traffic routing client with caching."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime
from typing import Any

import httpx

from config import Settings
from data.aws_location import fetch_aws_routes
from data.aws_services import ddb_cache_get, ddb_cache_put
from data.google_maps import LiveRoadRoute, fetch_google_routes
from data.gtfs_loader import CorridorEdge, CorridorGraph
from data.multimodal_hubs import dist_km
from models import SegmentState, StopNode

_MEMORY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_OSRM_CACHE: dict[
    tuple[str, str], tuple[float, float, float, list[tuple[float, float]]]
] = {}
_GOOGLE_LEG_CACHE: dict[tuple[str, str], tuple[float, LiveRoadRoute]] = {}
_CORRIDOR_SEG_CACHE: dict[str, tuple[float, list[SegmentState]]] = {}


def _cache_get(key: str, settings: Settings) -> dict[str, Any] | None:
    now = time.time()
    cached = _MEMORY_CACHE.get(key)
    if cached and cached[0] > now:
        return cached[1]
    payload = ddb_cache_get(key, settings)
    if payload is not None:
        _MEMORY_CACHE[key] = (now + settings.cache_ttl_seconds, payload)
    return payload


def _cache_put(key: str, payload: dict[str, Any], settings: Settings) -> None:
    _MEMORY_CACHE[key] = (time.time() + settings.cache_ttl_seconds, payload)
    ddb_cache_put(key, payload, settings.cache_ttl_seconds, settings)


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
    depart_dt: datetime | None = None,
) -> LiveRoadRoute | None:
    if not settings.google_maps_api_key:
        return None
    slot = depart_dt.strftime("%Y%m%d%H") if depart_dt else "now"
    key = (f"{edge.from_id}:{slot}", edge.to_id)
    now = time.time()
    cached = _GOOGLE_LEG_CACHE.get(key)
    if cached and cached[0] > now:
        return cached[1]
    origin = graph.stops[edge.from_id]
    dest = graph.stops[edge.to_id]
    routes = await fetch_google_routes(
        client,
        origin.lat,
        origin.lon,
        dest.lat,
        dest.lon,
        settings.google_maps_api_key,
        depart_dt=depart_dt,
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
    cached = await asyncio.to_thread(_cache_get, cache_key, settings)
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
        await asyncio.to_thread(
            _cache_put,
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


def _build_segment(
    edge: CorridorEdge,
    distance_km: float,
    base_duration_min: float,
    live_duration_min: float,
    source: str,
    geometry: list[tuple[float, float]],
) -> SegmentState:
    delay = round(max(0.0, live_duration_min - base_duration_min), 1)
    effective = round(max(live_duration_min, base_duration_min), 1)
    return SegmentState(
        from_id=edge.from_id,
        to_id=edge.to_id,
        distance_km=distance_km,
        base_duration_min=base_duration_min,
        traffic_delay_min=delay,
        effective_duration_min=effective,
        geometry=geometry,
        source=source,  # type: ignore[arg-type]
    )


async def _fetch_aws_edge(
    edge: CorridorEdge,
    graph: CorridorGraph,
    settings: Settings,
    depart_dt: datetime | None = None,
) -> LiveRoadRoute | None:
    if not settings.aws_use_location:
        return None
    origin = graph.stops[edge.from_id]
    dest = graph.stops[edge.to_id]
    routes = await fetch_aws_routes(
        origin.lat,
        origin.lon,
        dest.lat,
        dest.lon,
        settings,
        alternatives=False,
        depart_dt=depart_dt,
    )
    return routes[0] if routes else None


def _road_provider_order(settings: Settings) -> tuple[str, str]:
    if settings.routing_provider_priority == "aws":
        return ("aws", "google")
    return ("google", "aws")


async def _fetch_tomtom_pair(
    client: httpx.AsyncClient,
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    settings: Settings,
) -> LiveRoadRoute | None:
    if not settings.tomtom_api_key:
        return None
    url = (
        f"https://api.tomtom.com/routing/1/calculateRoute/"
        f"{origin_lat},{origin_lon}:{dest_lat},{dest_lon}/json"
    )
    try:
        resp = await client.get(
            url,
            params={"key": settings.tomtom_api_key, "traffic": "true", "travelMode": "car"},
        )
        resp.raise_for_status()
        route = resp.json()["routes"][0]
        summary = route["summary"]
        dist_val = round(float(summary["lengthInMeters"]) / 1000.0, 2)
        dur_min = round(float(summary["travelTimeInSeconds"]) / 60.0, 1)
        no_traf_sec = float(summary.get("noTrafficTravelTimeInSeconds") or 0.0)
        static_min = round(no_traf_sec / 60.0, 1) if no_traf_sec > 0 else dur_min
        leg_points = route.get("legs", [{}])[0].get("points", [])
        pts = [
            (round(float(p["latitude"]), 5), round(float(p["longitude"]), 5))
            for p in leg_points
        ]
        if dist_val > 0 and dur_min > 0 and len(pts) >= 2:
            return LiveRoadRoute(
                distance_km=dist_val,
                live_duration_min=dur_min,
                static_duration_min=min(dur_min, static_min),
                points=pts,
                summary="TomTom Live Traffic Route",
                source="tomtom_live",
            )
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return None
    return None


async def fetch_corridor_segments(
    graph: CorridorGraph,
    settings: Settings,
    depart_dt: datetime | None = None,
) -> list[SegmentState]:
    """Return live road-snapped segments respecting routing_provider_priority."""
    now = time.time()
    slot = depart_dt.strftime("%Y%m%d%H") if depart_dt else "now"
    cache_key = (
        f"{settings.routing_provider_priority}:{settings.aws_use_location}:"
        f"{bool(settings.google_maps_api_key)}:{bool(settings.tomtom_api_key)}:"
        f"{len(graph.edges)}:{slot}"
    )
    cached_segs = _CORRIDOR_SEG_CACHE.get(cache_key)
    if cached_segs and cached_segs[0] > now:
        return cached_segs[1]

    edges = list(graph.edges.values())
    primary_results: list[LiveRoadRoute | None] = [None] * len(edges)
    tomtom_results: list[tuple[float, float, str, list[tuple[float, float]] | None] | None] = [
        None
    ] * len(edges)

    async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
        for prov in _road_provider_order(settings):
            if any(r is not None for r in primary_results):
                break
            if prov == "google" and settings.google_maps_api_key:
                primary_results = list(
                    await asyncio.gather(
                        *[
                            _fetch_google_edge(client, edge, graph, settings, depart_dt=depart_dt)
                            for edge in edges
                        ]
                    )
                )
            elif prov == "aws" and settings.aws_use_location:
                primary_results = list(
                    await asyncio.gather(
                        *[
                            _fetch_aws_edge(edge, graph, settings, depart_dt=depart_dt)
                            for edge in edges
                        ]
                    )
                )

        if not any(r is not None for r in primary_results) and settings.tomtom_api_key:
            tomtom_results = list(
                await asyncio.gather(
                    *[_fetch_tomtom_leg(client, edge, graph, settings) for edge in edges]
                )
            )

        need_osrm = [
            idx
            for idx, (p_res, tt_res) in enumerate(
                zip(primary_results, tomtom_results, strict=True)
            )
            if p_res is None and (tt_res is None or tt_res[3] is None)
        ]
        osrm_by_idx: dict[int, tuple[float, float, list[tuple[float, float]], str]] = {}
        if need_osrm:
            osrm_fetched = await asyncio.gather(
                *[_fetch_osrm_leg(client, edges[idx], graph, settings) for idx in need_osrm]
            )
            osrm_by_idx = dict(zip(need_osrm, osrm_fetched, strict=True))

    segments: list[SegmentState] = []
    for idx, (edge, p_res, tt_res) in enumerate(
        zip(edges, primary_results, tomtom_results, strict=True)
    ):
        if p_res is not None:
            static_dur = p_res.static_duration_min
            if (
                static_dur >= p_res.live_duration_min
                and edge.distance_km <= 40.0
                and edge.base_duration_min > 0
            ):
                static_dur = min(static_dur, edge.base_duration_min)
            segments.append(
                _build_segment(
                    edge,
                    p_res.distance_km,
                    static_dur,
                    p_res.live_duration_min,
                    p_res.source,
                    p_res.points,
                )
            )
        elif tt_res is not None:
            dist_km, dur_min, src, tomtom_geom = tt_res
            fallback_geom = osrm_by_idx[idx][2] if idx in osrm_by_idx else []
            segments.append(
                _build_segment(
                    edge,
                    dist_km,
                    edge.base_duration_min,
                    dur_min,
                    src,
                    tomtom_geom or fallback_geom,
                )
            )
        else:
            osrm_dist, osrm_dur, osrm_geom, osrm_src = osrm_by_idx[idx]
            segments.append(
                _build_segment(
                    edge,
                    osrm_dist,
                    edge.base_duration_min,
                    osrm_dur,
                    osrm_src,
                    osrm_geom,
                )
            )
    has_live = any(s.source != "baseline_fallback" for s in segments)
    seg_ttl = settings.cache_ttl_seconds if has_live else 30
    _CORRIDOR_SEG_CACHE[cache_key] = (now + seg_ttl, segments)
    return segments


async def fetch_live_pair_routes(
    origin: StopNode,
    dest: StopNode,
    settings: Settings,
    depart_dt: datetime | None = None,
) -> list[LiveRoadRoute]:
    """Fetch real-time road route alternatives between any two arbitrary coordinates."""
    async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
        for prov in _road_provider_order(settings):
            if prov == "google" and settings.google_maps_api_key:
                google_routes = await fetch_google_routes(
                    client,
                    origin.lat,
                    origin.lon,
                    dest.lat,
                    dest.lon,
                    settings.google_maps_api_key,
                    alternatives=True,
                    depart_dt=depart_dt,
                )
                if google_routes:
                    return google_routes
            elif prov == "aws" and settings.aws_use_location:
                aws_routes = await fetch_aws_routes(
                    origin.lat,
                    origin.lon,
                    dest.lat,
                    dest.lon,
                    settings,
                    alternatives=True,
                    depart_dt=depart_dt,
                )
                if aws_routes:
                    if (
                        aws_routes[0].distance_km >= 45.0
                        and aws_routes[0].toll_inr == 0.0
                        and settings.google_maps_api_key
                    ):
                        g_toll_chk = await fetch_google_routes(
                            client,
                            origin.lat,
                            origin.lon,
                            dest.lat,
                            dest.lon,
                            settings.google_maps_api_key,
                            alternatives=False,
                            depart_dt=depart_dt,
                        )
                        if g_toll_chk and g_toll_chk[0].toll_inr > 0:
                            from dataclasses import replace

                            aws_routes[0] = replace(
                                aws_routes[0], toll_inr=g_toll_chk[0].toll_inr
                            )
                    return aws_routes

        tomtom_rt = await _fetch_tomtom_pair(
            client, origin.lat, origin.lon, dest.lat, dest.lon, settings
        )
        if tomtom_rt is not None:
            return [tomtom_rt]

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

    ddb_pair = await asyncio.to_thread(
        ddb_cache_get, f"pair:{key[0]}:{key[1]}:{key[2]}:{key[3]}", settings
    )
    if ddb_pair is not None:
        try:
            loaded = LiveRoadRoute(
                distance_km=float(ddb_pair["distance_km"]),
                live_duration_min=float(ddb_pair["live_duration_min"]),
                static_duration_min=float(ddb_pair["static_duration_min"]),
                points=[(float(p[0]), float(p[1])) for p in ddb_pair["points"]],
                summary=str(ddb_pair["summary"]),
                source=str(ddb_pair["source"]),
                toll_inr=float(ddb_pair.get("toll_inr", 0.0)),
            )
            if loaded.distance_km >= min_physical_km:
                _PAIR_CACHE[key] = (now + settings.cache_ttl_seconds, loaded)
                return loaded
        except (KeyError, TypeError, ValueError):
            pass

    for prov in _road_provider_order(settings):
        if prov == "google" and settings.google_maps_api_key:
            g_routes = await fetch_google_routes(
                client, a_lat, a_lon, b_lat, b_lon, settings.google_maps_api_key
            )
            valid_g = [r for r in g_routes if r.distance_km >= min_physical_km]
            if valid_g:
                _PAIR_CACHE[key] = (now + settings.cache_ttl_seconds, valid_g[0])
                return valid_g[0]
        elif prov == "aws" and settings.aws_use_location:
            try:
                aws_r = await asyncio.wait_for(
                    fetch_aws_routes(a_lat, a_lon, b_lat, b_lon, settings),
                    timeout=3.5,
                )
            except TimeoutError:
                aws_r = []
            valid_a = [r for r in aws_r if r.distance_km >= min_physical_km]
            if valid_a:
                _PAIR_CACHE[key] = (now + settings.cache_ttl_seconds, valid_a[0])
                return valid_a[0]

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
            await asyncio.to_thread(
                ddb_cache_put,
                f"pair:{key[0]}:{key[1]}:{key[2]}:{key[3]}",
                {
                    "distance_km": res.distance_km,
                    "live_duration_min": res.live_duration_min,
                    "static_duration_min": res.static_duration_min,
                    "points": res.points,
                    "summary": res.summary,
                    "source": res.source,
                },
                settings.cache_ttl_seconds,
                settings,
            )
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

    sem = asyncio.Semaphore(5)

    async def _guarded_fetch(
        client: httpx.AsyncClient, a_lat: float, a_lon: float, b_lat: float, b_lon: float
    ) -> LiveRoadRoute | None:
        async with sem:
            return await _fetch_single_road_pair(client, a_lat, a_lon, b_lat, b_lon, settings)

    async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
        results = await asyncio.gather(
            *[
                _guarded_fetch(client, a_lat, a_lon, b_lat, b_lon)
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
    depart_dt: datetime | None = None,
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
            alternatives=True,
            travel_mode="TRANSIT",
            depart_dt=depart_dt,
        )
