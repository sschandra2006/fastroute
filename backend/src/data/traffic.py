"""TomTom Routing API client with in-memory/DynamoDB TTL caching and simulated overrides."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import boto3
import httpx
from botocore.exceptions import BotoCoreError, ClientError

from config import Settings
from data.gtfs_loader import CorridorEdge, CorridorGraph
from models import SegmentState

_MEMORY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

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


async def _fetch_tomtom_leg(
    client: httpx.AsyncClient,
    edge: CorridorEdge,
    graph: CorridorGraph,
    settings: Settings,
) -> tuple[float, float, str] | None:
    origin = graph.stops[edge.from_id]
    dest = graph.stops[edge.to_id]
    cache_key = f"tomtom:{edge.from_id}->{edge.to_id}"
    cached = _cache_get(cache_key, settings)
    if cached is not None:
        return (
            float(cached["distance_km"]),
            float(cached["duration_min"]),
            "tomtom_live",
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
        summary = resp.json()["routes"][0]["summary"]
        distance_km = round(float(summary["lengthInMeters"]) / 1000.0, 2)
        duration_min = round(float(summary["travelTimeInSeconds"]) / 60.0, 1)
        _cache_put(
            cache_key,
            {"distance_km": distance_km, "duration_min": duration_min},
            settings,
        )
        return distance_km, duration_min, "tomtom_live"
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return None


def _apply_simulation(
    edge: CorridorEdge,
    distance_km: float,
    live_duration_min: float,
    source: str,
    simulated_delay_min: float,
) -> SegmentState:
    base_delay = max(0.0, live_duration_min - edge.base_duration_min)
    extra_delay = 0.0
    final_source = source
    if simulated_delay_min > 0:
        final_source = "simulated"
        if (edge.from_id, edge.to_id) in _SEC_CONGESTION_LEGS:
            # Split jam across ALWL->SEC and SEC->GDM so total corridor disruption matches slider.
            extra_delay = round(simulated_delay_min * 0.55, 1)
        elif edge.from_id in {"ALWL", "SUCH"} and edge.to_id in {"SUCH", "GDM"}:
            # Minor spillover on lateral Ring/Outer approaches.
            extra_delay = round(simulated_delay_min * _LATERAL_SPILLOVER_FACTOR * 0.4, 1)

    total_delay = round(base_delay + extra_delay, 1)
    effective = round(edge.base_duration_min + total_delay, 1)
    return SegmentState(
        from_id=edge.from_id,
        to_id=edge.to_id,
        distance_km=distance_km,
        base_duration_min=edge.base_duration_min,
        traffic_delay_min=total_delay,
        effective_duration_min=effective,
        source=final_source,  # type: ignore[arg-type]
    )


async def fetch_corridor_segments(
    graph: CorridorGraph,
    settings: Settings,
    simulated_delay_min: float = 0.0,
) -> list[SegmentState]:
    """Return live TomTom travel times for corridor legs, falling back deterministically."""
    edges = list(graph.edges.values())
    live_results: list[tuple[float, float, str] | None] = [None] * len(edges)

    if settings.tomtom_api_key:
        async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
            tasks = [_fetch_tomtom_leg(client, edge, graph, settings) for edge in edges]
            live_results = list(await asyncio.gather(*tasks))

    segments: list[SegmentState] = []
    for edge, live in zip(edges, live_results, strict=True):
        if live is not None:
            dist_km, dur_min, src = live
        else:
            dist_km, dur_min, src = edge.distance_km, edge.base_duration_min, "baseline_fallback"
        segments.append(_apply_simulation(edge, dist_km, dur_min, src, simulated_delay_min))
    return segments
