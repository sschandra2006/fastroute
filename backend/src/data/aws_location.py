"""Amazon Location Service v2 (geo-places SearchText & geo-routes CalculateRoutes)."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from config import Settings
from data.google_maps import LiveRoadRoute
from models import PlacePoint

_IST = ZoneInfo("Asia/Kolkata")
_LOC_CFG = Config(
    connect_timeout=1.5,
    read_timeout=3.0,
    retries={"max_attempts": 1},
    max_pool_connections=32,
)
_ORIG_BOTO_CLIENT = boto3.client
_LOC_CLIENTS: dict[tuple[str, str], Any] = {}


def _get_loc_client(service: str, region: str) -> Any:
    if boto3.client is not _ORIG_BOTO_CLIENT:
        return boto3.client(service, region_name=region, config=_LOC_CFG)
    key = (service, region)
    client = _LOC_CLIENTS.get(key)
    if client is None:
        client = boto3.client(service, region_name=region, config=_LOC_CFG)
        _LOC_CLIENTS[key] = client
    return client


def _search_places_sync(
    query: str,
    bias_lat: float | None,
    bias_lon: float | None,
    settings: Settings,
) -> list[PlacePoint]:
    try:
        client = _get_loc_client("geo-places", settings.aws_region)
        req_kwargs: dict[str, object] = {
            "QueryText": query,
            "BiasPosition": (
                [bias_lon, bias_lat]
                if bias_lat is not None and bias_lon is not None
                else [78.9629, 20.5937]
            ),
            "Filter": {"IncludeCountries": ["IND"]},
            "MaxResults": 5,
            "Language": "en",
        }
        resp = client.search_text(**req_kwargs)
        out: list[PlacePoint] = []
        for item in resp.get("ResultItems", []):
            pos = item.get("Position") or []
            if len(pos) < 2:
                continue
            title = str(item.get("Title") or query).strip()
            short_title = (title.split(",")[0].strip() or title) if "," in title else title
            addr_obj = item.get("Address") or {}
            label = str(
                addr_obj.get("Label")
                or ", ".join(
                    str(v)
                    for v in (
                        addr_obj.get("Locality"),
                        addr_obj.get("Region", {}).get("Name")
                        if isinstance(addr_obj.get("Region"), dict)
                        else None,
                        "India",
                    )
                    if v
                )
            )
            out.append(
                PlacePoint(
                    id="CUSTOM",
                    name=short_title,
                    lat=round(float(pos[1]), 5),
                    lon=round(float(pos[0]), 5),
                    address=label or title,
                )
            )
        return out
    except (BotoCoreError, ClientError, KeyError, TypeError, ValueError):
        return []


async def search_aws_places(
    query: str,
    settings: Settings,
    bias_lat: float | None = None,
    bias_lon: float | None = None,
) -> list[PlacePoint]:
    """Search Indian places via Amazon Location geo-places SearchText."""
    if not settings.aws_use_location:
        return []
    return await asyncio.to_thread(_search_places_sync, query, bias_lat, bias_lon, settings)


def _reverse_geocode_sync(
    lat: float,
    lon: float,
    settings: Settings,
) -> PlacePoint | None:
    try:
        client = _get_loc_client("geo-places", settings.aws_region)
        resp = client.reverse_geocode(
            QueryPosition=[lon, lat],
            MaxResults=1,
            Language="en",
        )
        items = resp.get("ResultItems", [])
        if not items:
            return None
        item = items[0]
        title = str(item.get("Title") or "").strip()
        addr_obj = item.get("Address") or {}
        locality = str(addr_obj.get("Locality") or addr_obj.get("District") or "").strip()
        label = str(addr_obj.get("Label") or title).strip()
        name = (title.split(",")[0].strip() if "," in title else title) or locality
        if not name:
            return None
        return PlacePoint(
            id="CUSTOM",
            name=name[:120],
            lat=round(lat, 5),
            lon=round(lon, 5),
            address=(label or name)[:256],
        )
    except (BotoCoreError, ClientError, KeyError, TypeError, ValueError):
        return None


async def reverse_geocode_aws(
    lat: float,
    lon: float,
    settings: Settings,
) -> PlacePoint | None:
    """Reverse-geocode live GPS coordinates via Amazon Location geo-places ReverseGeocode."""
    if not settings.aws_use_location:
        return None
    return await asyncio.to_thread(_reverse_geocode_sync, lat, lon, settings)


def _extract_toll_inr(summary: dict[str, object], dist_km: float) -> float:
    tolls = summary.get("Tolls")
    if not isinstance(tolls, dict):
        return 0.0
    total = tolls.get("Total")
    if not isinstance(total, dict):
        return 0.0
    toll_val = 0.0
    val = total.get("Value")
    if isinstance(val, (int, float)):
        toll_val = round(float(val), 2)
    else:
        rng = total.get("RangeValue")
        if isinstance(rng, dict):
            low = float(rng.get("Min") or 0.0)
            high = float(rng.get("Max") or low)
            toll_val = round((low + high) / 2.0, 2)
    # Guard against anomalous AWS India multi-state toll booth summations (> ₹4.5/km).
    max_sane_toll = max(120.0, dist_km * 4.5)
    if toll_val <= 0 or toll_val > max_sane_toll:
        return 0.0
    return toll_val


def _parse_aws_routes(
    raw_routes: list[dict[str, object]],
    label_prefix: str,
    free_flow_min: float | None = None,
) -> list[LiveRoadRoute]:
    out: list[LiveRoadRoute] = []
    for idx, route in enumerate(raw_routes):
        summary = route.get("Summary")
        if not isinstance(summary, dict):
            continue
        dist_km = round(float(summary.get("Distance", 0.0)) / 1000.0, 2)
        dur_min = round(float(summary.get("Duration", 0.0)) / 60.0, 1)
        static_min = dur_min
        if idx == 0 and free_flow_min is not None and free_flow_min > 0:
            static_min = round(min(dur_min, free_flow_min), 1)
        toll_inr = _extract_toll_inr(summary, dist_km)

        pts: list[tuple[float, float]] = []
        instructions: list[str] = []
        legs = route.get("Legs")
        if isinstance(legs, list):
            for leg in legs:
                if not isinstance(leg, dict):
                    continue
                geom = leg.get("Geometry") or {}
                if isinstance(geom, dict):
                    for coord in geom.get("LineString", []):
                        if isinstance(coord, (list, tuple)) and len(coord) >= 2:
                            pts.append((round(float(coord[1]), 5), round(float(coord[0]), 5)))
                for det_key in ("VehicleLegDetails", "PedestrianLegDetails"):
                    det = leg.get(det_key)
                    if isinstance(det, dict):
                        for step in det.get("TravelSteps", []):
                            if not isinstance(step, dict):
                                continue
                            instr = str(step.get("Instruction") or "").strip()
                            if instr:
                                s_m = float(step.get("Distance") or 0.0)
                                d_lbl = (
                                    f" ({round(s_m / 1000.0, 1)} km)"
                                    if s_m >= 1000
                                    else (f" ({int(s_m)} m)" if s_m > 0 else "")
                                )
                                instructions.append(f"{instr}{d_lbl}")
        if dist_km > 0 and dur_min > 0 and len(pts) >= 2:
            out.append(
                LiveRoadRoute(
                    distance_km=dist_km,
                    live_duration_min=dur_min,
                    static_duration_min=static_min,
                    points=pts,
                    summary=f"{label_prefix} {idx + 1}",
                    source="aws_location_routes",
                    toll_inr=toll_inr,
                    instructions=tuple(instructions[:18]),
                )
            )
    return out


def _effective_aws_departure_iso(depart_dt: datetime | None) -> str:
    now = datetime.now(_IST)
    if depart_dt is not None:
        normalized = (
            depart_dt.astimezone(_IST) if depart_dt.tzinfo else depart_dt.replace(tzinfo=_IST)
        )
        if normalized > now:
            return normalized.isoformat()
    return now.isoformat()


def _calc_routes_sync(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    alternatives: bool,
    settings: Settings,
    travel_mode: Literal["Car", "Scooter", "Pedestrian"] = "Car",
    depart_dt: datetime | None = None,
) -> list[LiveRoadRoute]:
    dep_iso = _effective_aws_departure_iso(depart_dt)
    try:
        client = _get_loc_client("geo-routes", settings.aws_region)
        calc_kwargs: dict[str, object] = {
            "Origin": [origin_lon, origin_lat],
            "Destination": [dest_lon, dest_lat],
            "TravelMode": travel_mode,
            "DepartureTime": dep_iso,
            "Tolls": {"Currency": "INR"},
            "LegGeometryFormat": "Simple",
            "MaxAlternatives": 2 if alternatives else 0,
            "OptimizeRoutingFor": "FastestRoute",
        }
        if alternatives:
            calc_kwargs["TravelStepType"] = "TurnByTurn"
            calc_kwargs["LegAdditionalFeatures"] = ["TravelStepInstructions"]
        resp = client.calculate_routes(**calc_kwargs)
        raw_routes = resp.get("Routes", [])
        free_flow_min: float | None = None
        if alternatives and raw_routes:
            try:
                ff_resp = client.calculate_routes(
                    Origin=[origin_lon, origin_lat],
                    Destination=[dest_lon, dest_lat],
                    TravelMode=travel_mode,
                    Traffic={"Usage": "IgnoreTrafficData"},
                    LegGeometryFormat="Simple",
                    MaxAlternatives=0,
                    OptimizeRoutingFor="FastestRoute",
                )
                ff_routes = ff_resp.get("Routes", [])
                if ff_routes:
                    ff_sec = float((ff_routes[0].get("Summary") or {}).get("Duration", 0.0))
                    if ff_sec > 0:
                        free_flow_min = ff_sec / 60.0
            except (BotoCoreError, ClientError, KeyError, TypeError, ValueError):
                free_flow_min = None

        parsed = _parse_aws_routes(raw_routes, f"AWS {travel_mode} Route", free_flow_min)

        if alternatives and len(parsed) == 1:
            try:
                short_resp = client.calculate_routes(
                    Origin=[origin_lon, origin_lat],
                    Destination=[dest_lon, dest_lat],
                    TravelMode=travel_mode,
                    DepartureTime=dep_iso,
                    Tolls={"Currency": "INR"},
                    LegGeometryFormat="Simple",
                    MaxAlternatives=0,
                    OptimizeRoutingFor="ShortestRoute",
                )
                short_parsed = _parse_aws_routes(short_resp.get("Routes", []), "AWS Shortest Route")
                if short_parsed and abs(short_parsed[0].distance_km - parsed[0].distance_km) >= 0.8:
                    parsed.append(short_parsed[0])
            except (BotoCoreError, ClientError, KeyError, TypeError, ValueError):
                pass
        return parsed
    except (BotoCoreError, ClientError, KeyError, TypeError, ValueError):
        return []


async def fetch_aws_routes(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    settings: Settings,
    alternatives: bool = False,
    travel_mode: Literal["Car", "Scooter", "Pedestrian"] = "Car",
    depart_dt: datetime | None = None,
) -> list[LiveRoadRoute]:
    """Calculate live road paths via Amazon Location geo-routes CalculateRoutes."""
    if not settings.aws_use_location:
        return []
    return await asyncio.to_thread(
        _calc_routes_sync,
        origin_lat,
        origin_lon,
        dest_lat,
        dest_lon,
        alternatives,
        settings,
        travel_mode,
        depart_dt,
    )
