"""Live Weather (Google/Open-Meteo), Air Quality (AQI), and Terrain Elevation (DEM) client."""

from __future__ import annotations

import asyncio
import time
from math import asin, cos, radians, sin, sqrt
from typing import Literal

import httpx

from config import Settings
from data.aws_services import ddb_cache_get, ddb_cache_put
from models import WeatherSnapshot

_WEATHER_CACHE: dict[str, tuple[float, WeatherSnapshot]] = {}
_CORRIDOR_LAT = 17.5015
_CORRIDOR_LON = 78.5048

_WMO_CODES: dict[int, str] = {
    0: "Clear",
    1: "Mainly Clear",
    2: "Partly Cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Freezing Fog",
    51: "Light Drizzle",
    53: "Drizzle",
    55: "Heavy Drizzle",
    61: "Light Rain",
    63: "Rain",
    65: "Heavy Rain",
    71: "Light Snow",
    73: "Snow",
    75: "Heavy Snow",
    80: "Rain Showers",
    81: "Heavy Showers",
    82: "Violent Showers",
    95: "Thunderstorm",
    96: "Thunderstorm + Hail",
    99: "Severe Thunderstorm",
}


def _classify_fog(visibility_m: float) -> Literal["clear", "haze", "moderate_fog", "dense_fog"]:
    if visibility_m < 400:
        return "dense_fog"
    if visibility_m < 1200:
        return "moderate_fog"
    if visibility_m < 4000:
        return "haze"
    return "clear"


def _haversine_m(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    r = 6371000.0
    dlat = radians(b_lat - a_lat)
    dlon = radians(b_lon - a_lon)
    h = sin(dlat / 2) ** 2 + cos(radians(a_lat)) * cos(radians(b_lat)) * sin(dlon / 2) ** 2
    return max(100.0, 2.0 * r * asin(min(1.0, sqrt(h))))


async def _fetch_live_weather_only(
    client: httpx.AsyncClient,
    lat: float,
    lon: float,
    settings: Settings,
) -> tuple[
    float,
    float,
    float,
    float,
    float,
    float,
    str,
    Literal["google_weather", "open_meteo", "baseline_fallback"],
]:
    if settings.google_maps_api_key:
        try:
            gw_resp = await client.get(
                "https://weather.googleapis.com/v1/currentConditions:lookup",
                params={
                    "key": settings.google_maps_api_key,
                    "location.latitude": round(lat, 4),
                    "location.longitude": round(lon, 4),
                    "unitsSystem": "METRIC",
                },
            )
            gw_resp.raise_for_status()
            gdata = gw_resp.json()
            temp_c = round(float((gdata.get("temperature") or {}).get("degrees", 24.0)), 1)
            hum = round(float(gdata.get("relativeHumidity", 65.0)), 1)
            vis_obj = gdata.get("visibility") or {}
            vis_val = float(vis_obj.get("distance", 10.0))
            vis_unit = str(vis_obj.get("unit", "KILOMETERS")).upper()
            if vis_unit == "KILOMETERS":
                vis_m = vis_val * 1000.0
            elif vis_unit == "MILES":
                vis_m = vis_val * 1609.344
            else:
                vis_m = vis_val
            wind_kmh = round(
                float(((gdata.get("wind") or {}).get("speed") or {}).get("value", 8.0)),
                1,
            )
            precip = round(
                float(((gdata.get("precipitation") or {}).get("qpf") or {}).get("quantity", 0.0)),
                2,
            )
            cond = str(
                ((gdata.get("weatherCondition") or {}).get("description") or {}).get("text")
                or ("Rain" if precip >= 0.5 else "Clear")
            )
            return (
                temp_c,
                hum,
                round(temp_c - ((100.0 - hum) / 5.0), 1),
                wind_kmh,
                round(vis_m, 0),
                precip,
                cond,
                "google_weather",
            )
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            pass

    try:
        resp = await client.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": round(lat, 4),
                "longitude": round(lon, 4),
                "current": (
                    "temperature_2m,relative_humidity_2m,dew_point_2m,"
                    "wind_speed_10m,visibility,precipitation,weather_code"
                ),
                "timezone": "Asia/Kolkata",
            },
        )
        resp.raise_for_status()
        cur = resp.json().get("current", {})
        if isinstance(cur, dict) and cur:
            vis_m = float(cur.get("visibility", 8500.0))
            precip = round(float(cur.get("precipitation", 0.0)), 2)
            wmo_raw = cur.get("weather_code")
            cond = _WMO_CODES.get(int(wmo_raw), "Clear") if wmo_raw is not None else "Clear"
            return (
                round(float(cur.get("temperature_2m", 24.0)), 1),
                round(float(cur.get("relative_humidity_2m", 65.0)), 1),
                round(float(cur.get("dew_point_2m", 16.0)), 1),
                round(float(cur.get("wind_speed_10m", 7.2)), 1),
                round(vis_m, 0),
                precip,
                cond,
                "open_meteo",
            )
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        pass

    return 24.0, 68.0, 17.0, 6.4, 8000.0, 0.0, "Clear", "baseline_fallback"


async def _fetch_live_aqi(
    client: httpx.AsyncClient,
    lat: float,
    lon: float,
    settings: Settings,
) -> tuple[int | None, str | None]:
    if settings.google_maps_api_key:
        try:
            resp = await client.post(
                "https://airquality.googleapis.com/v1/currentConditions:lookup",
                params={"key": settings.google_maps_api_key},
                json={"location": {"latitude": round(lat, 4), "longitude": round(lon, 4)}},
            )
            resp.raise_for_status()
            indexes = resp.json().get("indexes", [])
            if isinstance(indexes, list) and indexes:
                aqi_val = int(round(float(indexes[0].get("aqi", 0))))
                if aqi_val > 0:
                    return aqi_val, "google_air_quality"
        except (httpx.HTTPError, KeyError, TypeError, ValueError, IndexError):
            pass

    try:
        resp = await client.get(
            "https://air-quality-api.open-meteo.com/v1/air-quality",
            params={
                "latitude": round(lat, 4),
                "longitude": round(lon, 4),
                "current": "us_aqi",
                "timezone": "Asia/Kolkata",
            },
        )
        resp.raise_for_status()
        cur = resp.json().get("current", {})
        if isinstance(cur, dict) and cur.get("us_aqi") is not None:
            return int(round(float(cur["us_aqi"]))), "open_meteo_aqi"
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        pass
    return None, None


async def _fetch_terrain_elevation(
    client: httpx.AsyncClient,
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    settings: Settings,
) -> tuple[float | None, float | None, float, float, str | None]:
    mid_lat = round((origin_lat + dest_lat) / 2.0, 4)
    mid_lon = round((origin_lon + dest_lon) / 2.0, 4)
    pts = [
        (round(origin_lat, 4), round(origin_lon, 4)),
        (mid_lat, mid_lon),
        (round(dest_lat, 4), round(dest_lon, 4)),
    ]
    elevs: list[float] = []
    source: str | None = None

    if settings.google_maps_api_key:
        try:
            locs = "|".join(f"{la},{lo}" for la, lo in pts)
            resp = await client.get(
                "https://maps.googleapis.com/maps/api/elevation/json",
                params={"locations": locs, "key": settings.google_maps_api_key},
            )
            resp.raise_for_status()
            rows = resp.json().get("results", [])
            if isinstance(rows, list) and len(rows) >= 2:
                elevs = [float(r["elevation"]) for r in rows if "elevation" in r]
                if len(elevs) >= 2:
                    source = "google_elevation"
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            elevs = []

    if len(elevs) < 2:
        try:
            resp = await client.get(
                "https://api.open-meteo.com/v1/elevation",
                params={
                    "latitude": ",".join(str(la) for la, _ in pts),
                    "longitude": ",".join(str(lo) for _, lo in pts),
                },
            )
            resp.raise_for_status()
            raw = resp.json().get("elevation", [])
            if isinstance(raw, list) and len(raw) >= 2 and all(v is not None for v in raw):
                elevs = [float(v) for v in raw]
                source = "copernicus_dem"
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            elevs = []

    if len(elevs) < 2:
        return None, None, 0.0, 0.0, None

    e_orig = round(elevs[0], 1)
    e_dest = round(elevs[-1], 1)
    gain = 0.0
    for i in range(1, len(elevs)):
        if elevs[i] > elevs[i - 1]:
            gain += elevs[i] - elevs[i - 1]
    span_m = _haversine_m(origin_lat, origin_lon, dest_lat, dest_lon)
    grade_pct = round((gain / span_m) * 100.0, 2) if span_m > 100.0 else 0.0
    return e_orig, e_dest, round(gain, 1), grade_pct, source


async def fetch_corridor_weather(
    settings: Settings,
    lat: float = _CORRIDOR_LAT,
    lon: float = _CORRIDOR_LON,
    origin_lat: float | None = None,
    origin_lon: float | None = None,
) -> WeatherSnapshot:
    """Fetch live weather, AQI, and terrain elevation from Google & Open-Meteo APIs."""
    o_lat = _CORRIDOR_LAT if origin_lat is None else origin_lat
    o_lon = _CORRIDOR_LON if origin_lon is None else origin_lon
    now = time.time()
    cache_key = f"{round(o_lat, 2)}:{round(o_lon, 2)}->{round(lat, 2)}:{round(lon, 2)}"
    cached = _WEATHER_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    ddb_item = await asyncio.to_thread(ddb_cache_get, f"weather:{cache_key}", settings)
    if ddb_item is not None:
        try:
            snap = WeatherSnapshot(**ddb_item)
            _WEATHER_CACHE[cache_key] = (now + settings.cache_ttl_seconds, snap)
            return snap
        except (TypeError, ValueError):
            pass

    async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
        (w_res, aqi_res, elev_res) = await asyncio.gather(
            _fetch_live_weather_only(client, lat, lon, settings),
            _fetch_live_aqi(client, lat, lon, settings),
            _fetch_terrain_elevation(client, o_lat, o_lon, lat, lon, settings),
        )

    temp_c, hum, dew_c, wind_kmh, vis_m, precip_mm, cond, w_src = w_res
    aqi_val, aqi_src = aqi_res
    e_orig, e_dest, e_gain, grade_pct, elev_src = elev_res

    snapshot = WeatherSnapshot(
        temperature_c=temp_c,
        relative_humidity_pct=hum,
        dew_point_c=dew_c,
        wind_speed_kmh=wind_kmh,
        visibility_m=vis_m,
        fog_risk=_classify_fog(vis_m),
        precipitation_mm=precip_mm,
        condition=cond,
        aqi=aqi_val,
        elevation_origin_m=e_orig,
        elevation_dest_m=e_dest,
        elevation_gain_m=e_gain,
        terrain_grade_pct=grade_pct,
        air_quality_source=aqi_src,
        elevation_source=elev_src,
        source=w_src,
    )

    ttl = settings.cache_ttl_seconds if w_src in {"google_weather", "open_meteo"} else 30
    _WEATHER_CACHE[cache_key] = (now + ttl, snapshot)
    if snapshot.source in {"google_weather", "open_meteo"}:
        await asyncio.to_thread(
            ddb_cache_put,
            f"weather:{cache_key}",
            snapshot.model_dump(),
            settings.cache_ttl_seconds,
            settings,
        )
    return snapshot
