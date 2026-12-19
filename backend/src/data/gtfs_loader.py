"""Loads the curated North Hyderabad GTFS corridor graph from S3 or local JSON fallback."""

from __future__ import annotations

import contextlib
import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from config import Settings, get_settings
from models import StopNode

logger = logging.getLogger(__name__)
_S3_CFG = Config(connect_timeout=1.5, read_timeout=3.0, retries={"max_attempts": 1})

LOCAL_GRAPH_PATH = Path(__file__).resolve().parent / "corridor_graph.json"


@dataclass(frozen=True)
class CorridorEdge:
    """Static edge definition between two stops."""

    from_id: str
    to_id: str
    distance_km: float
    base_duration_min: float
    route_label: str
    service_type: str
    fare_inr: float


@dataclass(frozen=True)
class CorridorGraph:
    """Immutable in-memory representation of stops and edges."""

    stops: dict[str, StopNode]
    edges: dict[tuple[str, str], CorridorEdge]
    default_trunk_fare_inr: float


def _parse_graph(raw: dict[str, Any]) -> CorridorGraph:
    stops: dict[str, StopNode] = {}
    for item in raw.get("stops", []):
        node = StopNode(
            id=str(item["id"]),
            name=str(item["name"]),
            lat=float(item["lat"]),
            lon=float(item["lon"]),
            role=item["role"],
            modes=list(item.get("modes", [])),
        )
        stops[node.id] = node

    edges: dict[tuple[str, str], CorridorEdge] = {}
    for seg in raw.get("segments", []):
        edge = CorridorEdge(
            from_id=str(seg["from_id"]),
            to_id=str(seg["to_id"]),
            distance_km=float(seg["distance_km"]),
            base_duration_min=float(seg["base_duration_min"]),
            route_label=str(seg.get("route_label", "")),
            service_type=str(seg.get("service_type", "ordinary")),
            fare_inr=float(seg.get("fare_inr", 0.0)),
        )
        edges[(edge.from_id, edge.to_id)] = edge

    default_fare = float(raw.get("metadata", {}).get("default_trunk_fare_inr", 430.0))
    return CorridorGraph(stops=stops, edges=edges, default_trunk_fare_inr=default_fare)


def _fetch_from_s3(settings: Settings) -> dict[str, Any] | None:
    if not settings.s3_bucket:
        return None
    try:
        client = boto3.client("s3", region_name=settings.aws_region, config=_S3_CFG)
        resp = client.get_object(Bucket=settings.s3_bucket, Key=settings.corridor_s3_key)
        with contextlib.closing(resp["Body"]) as body:
            payload = body.read().decode("utf-8")
        return dict(json.loads(payload))
    except (BotoCoreError, ClientError, ValueError, KeyError) as exc:
        logger.warning("Failed to load corridor graph from S3: %s", type(exc).__name__)
        return None


@lru_cache(maxsize=1)
def load_corridor_graph() -> CorridorGraph:
    """Load corridor graph once per Lambda warm container from S3 with local JSON fallback."""
    settings = get_settings()
    raw = _fetch_from_s3(settings)
    if raw is None:
        raw = json.loads(LOCAL_GRAPH_PATH.read_text(encoding="utf-8"))
    return _parse_graph(raw)
