"""Google Maps Routes API v2 (TRAFFIC_AWARE) & Places API / Nominatim client."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from config import Settings
from data.aws_services import ddb_cache_get, ddb_cache_put
from data.gtfs_loader import CorridorGraph
from data.multimodal_hubs import (
    AIRPORT_HUBS,
    BUS_HUBS,
    METRO_HUBS,
    RAIL_HUBS,
    dist_km,
)
from models import PlacePoint

_PLACE_CACHE: dict[str, tuple[float, tuple[str, list[PlacePoint]]]] = {}
_CITY_ALIASES: dict[str, str] = {
    "pondicherry": "puducherry",
    "bangalore": "bengaluru",
    "bombay": "mumbai",
    "madras": "chennai",
    "calcutta": "kolkata",
    "trivandrum": "thiruvananthapuram",
    "cochin": "kochi",
    "baroda": "vadodara",
    "benares": "varanasi",
    "poona": "pune",
}
_HIGH_PRIORITY_OSM = frozenset(
    {"city", "town", "village", "district", "locality", "suburb", "railway", "station", "aerodrome"}
)
_LOW_PRIORITY_OSM = frozenset({"amenity", "shop", "office", "bank", "restaurant", "clinic"})


@dataclass(frozen=True)
class LiveTransitStep:
    """Single leg returned by Google Routes API v2 TRANSIT mode."""

    travel_mode: str
    vehicle_type: str
    line_name: str
    from_stop: str
    to_stop: str
    distance_km: float
    duration_min: float
    points: list[tuple[float, float]]
    departure_iso: str = ""
    arrival_iso: str = ""


@dataclass(frozen=True)
class LiveRoadRoute:
    """Single road or transit route returned by Google Routes API or OSRM."""

    distance_km: float
    live_duration_min: float
    static_duration_min: float
    points: list[tuple[float, float]]
    summary: str
    source: str
    transit_steps: tuple[LiveTransitStep, ...] = ()
    fare_inr: float = 0.0
    toll_inr: float = 0.0
    instructions: tuple[str, ...] = ()


def decode_polyline(encoded: str) -> list[tuple[float, float]]:
    """Decode a Google Maps encoded polyline string into (lat, lon) pairs."""
    coords: list[tuple[float, float]] = []
    index = 0
    lat = 0
    lng = 0
    length = len(encoded)

    while index < length:
        for is_lng in (False, True):
            shift = 0
            result = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lng:
                lng += delta
            else:
                lat += delta
        coords.append((round(lat / 1e5, 5), round(lng / 1e5, 5)))
    return coords


def _parse_google_duration_sec(raw: str | None) -> float:
    if not raw:
        return 0.0
    text = raw.strip().rstrip("s")
    try:
        return float(text)
    except ValueError:
        return 0.0


async def fetch_google_routes(
    client: httpx.AsyncClient,
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    api_key: str,
    alternatives: bool = False,
    travel_mode: str = "DRIVE",
    depart_dt: datetime | None = None,
) -> list[LiveRoadRoute]:
    """Call Google Routes API v2 with TRAFFIC_AWARE live routing (DRIVE or TRANSIT)."""
    if not api_key:
        return []

    url = "https://routes.googleapis.com/directions/v2:computeRoutes"
    field_mask = (
        "routes.duration,routes.staticDuration,routes.distanceMeters,"
        "routes.polyline.encodedPolyline,routes.description,"
        "routes.legs.steps.travelMode,routes.legs.steps.staticDuration,"
        "routes.legs.steps.distanceMeters,routes.legs.steps.polyline.encodedPolyline,"
        "routes.legs.steps.transitDetails.stopDetails,"
        "routes.legs.steps.transitDetails.transitLine,"
        "routes.legs.steps.transitDetails.headsign,"
        "routes.travelAdvisory.transitFare"
        if travel_mode == "TRANSIT"
        else (
            "routes.duration,routes.staticDuration,routes.distanceMeters,"
            "routes.polyline.encodedPolyline,routes.description,"
            "routes.travelAdvisory.tollInfo,"
            "routes.legs.steps.navigationInstruction,routes.legs.steps.distanceMeters"
        )
    )
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": field_mask,
    }
    body: dict[str, object] = {
        "origin": {"location": {"latLng": {"latitude": origin_lat, "longitude": origin_lon}}},
        "destination": {"location": {"latLng": {"latitude": dest_lat, "longitude": dest_lon}}},
        "travelMode": travel_mode,
        "units": "METRIC",
    }
    if depart_dt is not None:
        now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
        target_dt = (
            depart_dt.astimezone(ZoneInfo("Asia/Kolkata"))
            if depart_dt.tzinfo
            else depart_dt.replace(tzinfo=ZoneInfo("Asia/Kolkata"))
        )
        if target_dt > now_ist + timedelta(minutes=2):
            body["departureTime"] = target_dt.isoformat()
    if travel_mode == "DRIVE":
        body["routingPreference"] = "TRAFFIC_AWARE"
        body["computeAlternativeRoutes"] = alternatives
        body["extraComputations"] = ["TOLLS"]
    elif travel_mode == "TRANSIT":
        body["computeAlternativeRoutes"] = alternatives

    try:
        resp = await client.post(url, headers=headers, json=body)
        resp.raise_for_status()
        raw_routes = resp.json().get("routes", [])
        results: list[LiveRoadRoute] = []
        for idx, route in enumerate(raw_routes):
            dist_km = round(float(route.get("distanceMeters", 0)) / 1000.0, 2)
            live_min = round(_parse_google_duration_sec(route.get("duration")) / 60.0, 1)
            static_min = round(_parse_google_duration_sec(route.get("staticDuration")) / 60.0, 1)
            if static_min <= 0:
                static_min = live_min
            encoded = route.get("polyline", {}).get("encodedPolyline", "")
            pts = decode_polyline(encoded) if encoded else []
            transit_steps: list[LiveTransitStep] = []
            if travel_mode == "TRANSIT":
                for leg in route.get("legs", []):
                    for step in leg.get("steps", []):
                        s_dist = round(float(step.get("distanceMeters", 0)) / 1000.0, 2)
                        s_dur = round(
                            _parse_google_duration_sec(step.get("staticDuration")) / 60.0, 1
                        )
                        s_poly = (step.get("polyline") or {}).get("encodedPolyline", "")
                        s_pts = decode_polyline(s_poly) if s_poly else []
                        s_mode = str(step.get("travelMode") or "WALK")
                        td = step.get("transitDetails") or {}
                        tl = td.get("transitLine") or {}
                        sd = td.get("stopDetails") or {}
                        dep_st = str((sd.get("departureStop") or {}).get("name") or "Stop")
                        arr_st = str((sd.get("arrivalStop") or {}).get("name") or "Stop")
                        dep_iso = str(sd.get("departureTime") or "")
                        arr_iso = str(sd.get("arrivalTime") or "")
                        veh = str((tl.get("vehicle") or {}).get("type") or "BUS").lower()
                        line = str(
                            tl.get("nameShort") or tl.get("name") or td.get("headsign") or veh
                        )
                        if s_mode == "TRANSIT" or s_dist >= 0.25:
                            transit_steps.append(
                                LiveTransitStep(
                                    travel_mode=s_mode,
                                    vehicle_type=veh if s_mode == "TRANSIT" else "walk",
                                    line_name=line,
                                    from_stop=dep_st,
                                    to_stop=arr_st,
                                    distance_km=max(0.2, s_dist),
                                    duration_min=max(2.0, s_dur),
                                    points=s_pts or pts,
                                    departure_iso=dep_iso,
                                    arrival_iso=arr_iso,
                                )
                            )
            advisory = route.get("travelAdvisory") or {}
            fare_raw = advisory.get("transitFare") or {}
            fare_inr = (
                float(fare_raw.get("units") or 0.0) + (float(fare_raw.get("nanos") or 0.0) / 1e9)
                if fare_raw.get("currencyCode") == "INR"
                else 0.0
            )
            toll_inr = 0.0
            for price in (advisory.get("tollInfo") or {}).get("estimatedPrice", []):
                if price.get("currencyCode") == "INR":
                    toll_inr += float(price.get("units") or 0.0) + (
                        float(price.get("nanos") or 0.0) / 1e9
                    )
            instructions: list[str] = []
            if travel_mode == "DRIVE":
                for leg in route.get("legs", []):
                    for step in leg.get("steps", []):
                        nav = (step.get("navigationInstruction") or {}).get("instructions")
                        if nav:
                            s_m = float(step.get("distanceMeters") or 0)
                            dist_lbl = (
                                f" ({round(s_m / 1000.0, 1)} km)"
                                if s_m >= 1000
                                else (f" ({int(s_m)} m)" if s_m > 0 else "")
                            )
                            instructions.append(f"{str(nav).strip()}{dist_lbl}")
            raw_desc = str(route.get("description") or f"Google {travel_mode.title()} {idx + 1}")
            clean_desc = " ".join(
                "".join(ch if 32 <= ord(ch) < 127 else " " for ch in raw_desc).split()
            )
            if not clean_desc:
                clean_desc = f"Google {travel_mode.title()} {idx + 1}"
            if dist_km > 0 and live_min > 0 and len(pts) >= 2:
                results.append(
                    LiveRoadRoute(
                        distance_km=dist_km,
                        live_duration_min=live_min,
                        static_duration_min=static_min,
                        points=pts,
                        summary=clean_desc[:64],
                        source="google_transit_live"
                        if travel_mode == "TRANSIT"
                        else "google_routes_live",
                        transit_steps=tuple(transit_steps),
                        fare_inr=round(fare_inr, 2),
                        toll_inr=round(toll_inr, 2),
                        instructions=tuple(instructions[:18]),
                    )
                )
        return results
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return []


def _fallback_hub_places(cleaned: str) -> list[PlacePoint]:
    q_norm = cleaned.strip().lower()
    alias = _CITY_ALIASES.get(q_norm, "")
    terms = [t for t in (alias, q_norm) if t]
    out: list[PlacePoint] = []
    seen: set[tuple[float, float]] = set()
    for term in terms:
        for hub in (*BUS_HUBS, *AIRPORT_HUBS, *RAIL_HUBS, *METRO_HUBS):
            if term in hub.name.lower() or term == hub.code.lower():
                pt = (round(hub.lat, 4), round(hub.lon, 4))
                if pt in seen:
                    continue
                seen.add(pt)
                display = (
                    term.title()
                    if term == "puducherry" and hub.name.lower().startswith("puducherry")
                    else hub.name
                )
                out.append(
                    PlacePoint(
                        id="CUSTOM",
                        name=display,
                        lat=hub.lat,
                        lon=hub.lon,
                        address=f"{hub.name}, India",
                    )
                )
                if len(out) >= 5:
                    return out
    return out


async def search_places(
    query: str,
    graph: CorridorGraph,
    settings: Settings,
    bias_lat: float = 17.48,
    bias_lon: float = 78.48,
) -> tuple[str, list[PlacePoint]]:
    """Search matching corridor stops plus Google Places API / AWS / OSM Nominatim results."""
    cleaned = query.strip()
    norm = cleaned.lower()
    cache_key = (
        norm
        if abs(bias_lat - 17.48) < 0.01 and abs(bias_lon - 78.48) < 0.01
        else f"{norm}@{round(bias_lat, 1)},{round(bias_lon, 1)}"
    )

    # Instant matching corridor stops
    local_matches = [
        PlacePoint(
            id=stop.id,
            name=stop.name,
            lat=stop.lat,
            lon=stop.lon,
            address=" · ".join(stop.modes),
        )
        for stop in graph.stops.values()
        if not norm or norm in stop.name.lower() or norm in stop.id.lower()
    ]
    if len(cleaned) < 2:
        return "corridor_stops", local_matches

    now = time.time()
    cached = _PLACE_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    ddb_hit = await asyncio.to_thread(ddb_cache_get, f"place:{cache_key}", settings)
    if ddb_hit is not None:
        try:
            ddb_places = [PlacePoint(**p) for p in ddb_hit.get("results", [])]
            ddb_res = (str(ddb_hit.get("provider") or "dynamodb_cache"), ddb_places)
            _PLACE_CACHE[cache_key] = (now + settings.cache_ttl_seconds, ddb_res)
            return ddb_res
        except (TypeError, ValueError):
            pass

    remote_results: list[PlacePoint] = []
    provider = "corridor_stops"

    async with httpx.AsyncClient(timeout=max(6.5, settings.http_timeout_seconds)) as client:
        order = (
            ("aws", "google") if settings.routing_provider_priority == "aws" else ("google", "aws")
        )
        for p_name in order:
            if remote_results:
                break
            if p_name == "google" and settings.google_maps_api_key:
                try:
                    resp = await client.post(
                        "https://places.googleapis.com/v1/places:searchText",
                        headers={
                            "Content-Type": "application/json",
                            "X-Goog-Api-Key": settings.google_maps_api_key,
                            "X-Goog-FieldMask": (
                                "places.displayName,places.formattedAddress,places.location"
                            ),
                        },
                        json={
                            "textQuery": cleaned,
                            "locationBias": {
                                "circle": {
                                    "center": {"latitude": bias_lat, "longitude": bias_lon},
                                    "radius": 50000.0,
                                }
                            },
                            "maxResultCount": 5,
                        },
                    )
                    resp.raise_for_status()
                    for place in resp.json().get("places", []):
                        loc = place.get("location", {})
                        if "latitude" in loc and "longitude" in loc:
                            remote_results.append(
                                PlacePoint(
                                    id="CUSTOM",
                                    name=str(place.get("displayName", {}).get("text", cleaned)),
                                    lat=round(float(loc["latitude"]), 5),
                                    lon=round(float(loc["longitude"]), 5),
                                    address=str(place.get("formattedAddress", "")),
                                )
                            )
                    if remote_results:
                        provider = "google_places"
                except (httpx.HTTPError, KeyError, TypeError, ValueError):
                    remote_results = []
            elif p_name == "aws" and settings.aws_use_location:
                from data.aws_location import search_aws_places

                remote_results = await search_aws_places(
                    cleaned, settings, bias_lat=bias_lat, bias_lon=bias_lon
                )
                if remote_results:
                    provider = "aws_location_places"

        if not remote_results:
            remote_results, provider = await _search_photon(client, cleaned)

        if not remote_results:
            remote_results, provider = await _search_nominatim(client, cleaned)

    if not local_matches and not remote_results:
        fallback = _fallback_hub_places(cleaned)
        if fallback:
            remote_results = fallback
            provider = "indian_hubs_fallback"

    merged = local_matches + remote_results
    if merged:
        _PLACE_CACHE[cache_key] = (now + settings.cache_ttl_seconds, (provider, merged))
    if remote_results:
        await asyncio.to_thread(
            ddb_cache_put,
            f"place:{cache_key}",
            {"provider": provider, "results": [p.model_dump() for p in merged]},
            settings.cache_ttl_seconds,
            settings,
        )
    return provider, merged


def _format_region_parts(short_name: str, parts: list[object], fallback: str) -> str:
    seen: list[str] = []
    short_l = short_name.lower()
    for raw in parts:
        val = str(raw).strip() if raw else ""
        if val and val.lower() != short_l and val not in seen:
            seen.append(val)
    return ", ".join(seen) if seen else fallback


def _score_photon_feature(props: dict[str, object], query_norm: str, alias_norm: str) -> int:
    name = str(props.get("name") or props.get("city") or "").strip().lower()
    osm_key = str(props.get("osm_key") or "").lower()
    osm_val = str(props.get("osm_value") or "").lower()
    score = 0
    if name == query_norm or (alias_norm and name == alias_norm):
        score += 60
    elif name.startswith(query_norm) or (alias_norm and name.startswith(alias_norm)):
        score += 25
    if osm_val in _HIGH_PRIORITY_OSM:
        score += 35
    elif osm_val == "state":
        score -= 5
    if osm_key in _LOW_PRIORITY_OSM or osm_val in _LOW_PRIORITY_OSM:
        score -= 40
    # Disambiguate Puducherry city center (11.93, 79.83) ahead of Karaikal exclave (~10.91).
    if name == "puducherry" and "puducherry" in str(props.get("county") or "").lower():
        score += 25
    return score


async def _search_photon(
    client: httpx.AsyncClient,
    cleaned: str,
) -> tuple[list[PlacePoint], str]:
    """Query Photon with India bias, exact-word ranking, and city/district disambiguation."""
    q_norm = cleaned.lower()
    alias_norm = _CITY_ALIASES.get(q_norm, "")
    api_q = alias_norm.title() if alias_norm else cleaned
    try:
        resp = await client.get(
            "https://photon.komoot.io/api/",
            params={
                "q": api_q,
                "lat": "20.5937",
                "lon": "78.9629",
                "limit": 12,
                "lang": "en",
            },
            headers={"User-Agent": "FastRoute/0.1 (+https://github.com/sschandra2006/fastroute)"},
        )
        resp.raise_for_status()
        candidates: list[tuple[int, PlacePoint]] = []
        for feat in resp.json().get("features", []):
            props = feat.get("properties", {})
            cc = str(props.get("countrycode", "")).upper()
            country = str(props.get("country", "")).lower()
            if cc != "IN" and "india" not in country:
                continue
            coords = feat.get("geometry", {}).get("coordinates", [])
            if len(coords) < 2:
                continue
            lon, lat = float(coords[0]), float(coords[1])
            short_name = str(props.get("name") or props.get("city") or cleaned).strip()
            osm_val = str(props.get("osm_value") or "").lower()
            region_parts: list[object] = [
                props.get("locality"),
                props.get("district"),
                props.get("city"),
                props.get("county"),
                props.get("state"),
            ]
            if short_name.lower() == "puducherry" and lat < 11.2:
                region_parts = ["Karaikal Enclave", "Puducherry UT"]
            elif osm_val == "state":
                region_parts = ["State Center"]
            region_parts.append("India")
            address = _format_region_parts(short_name, region_parts, short_name)
            place = PlacePoint(
                id="CUSTOM",
                name=short_name,
                lat=round(lat, 5),
                lon=round(lon, 5),
                address=address,
            )
            candidates.append((_score_photon_feature(props, q_norm, alias_norm), place))

        candidates.sort(key=lambda item: item[0], reverse=True)
        out: list[PlacePoint] = []
        for _, place in candidates:
            dup = any(
                p.name.lower() == place.name.lower()
                and dist_km(p.lat, p.lon, place.lat, place.lon) < 2.5
                for p in out
            )
            if not dup:
                out.append(place)
            if len(out) >= 5:
                break
        return out, ("photon_india" if out else "corridor_stops")
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return [], "corridor_stops"


async def _search_nominatim(
    client: httpx.AsyncClient,
    cleaned: str,
) -> tuple[list[PlacePoint], str]:
    """Query OpenStreetMap Nominatim restricted to India with clean district/state formatting."""
    try:
        resp = await client.get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "q": cleaned,
                "format": "json",
                "addressdetails": 1,
                "limit": 5,
                "countrycodes": "in",
            },
            headers={"User-Agent": "FastRoute/0.1 (+https://github.com/sschandra2006/fastroute)"},
        )
        resp.raise_for_status()
        out: list[PlacePoint] = []
        for item in resp.json():
            display = str(item.get("display_name", cleaned))
            short_name = display.split(",")[0].strip() or cleaned
            addr = item.get("address", {}) if isinstance(item.get("address"), dict) else {}
            formatted = _format_region_parts(
                short_name,
                [
                    addr.get("suburb") or addr.get("town") or addr.get("village"),
                    addr.get("city") or addr.get("county") or addr.get("state_district"),
                    addr.get("state"),
                    "India",
                ],
                display,
            )
            out.append(
                PlacePoint(
                    id="CUSTOM",
                    name=short_name,
                    lat=round(float(item["lat"]), 5),
                    lon=round(float(item["lon"]), 5),
                    address=formatted,
                )
            )
        return out, ("openstreetmap_nominatim" if out else "corridor_stops")
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return [], "corridor_stops"
