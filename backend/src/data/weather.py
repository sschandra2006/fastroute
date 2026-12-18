"""Open-Meteo live winter visibility and weather client with deterministic fallback."""

from __future__ import annotations

import time
from typing import Literal

import httpx

from config import Settings
from models import WeatherSnapshot

_WEATHER_CACHE: dict[str, tuple[float, WeatherSnapshot]] = {}

# Representative Alwal/North Hyderabad junction coordinates for corridor visibility checks.
_CORRIDOR_LAT = 17.5015
_CORRIDOR_LON = 78.5048


def _classify_fog(visibility_m: float) -> Literal["clear", "haze", "moderate_fog", "dense_fog"]:
    if visibility_m < 400:
        return "dense_fog"
    if visibility_m < 1200:
        return "moderate_fog"
    if visibility_m < 4000:
        return "haze"
    return "clear"


def _apply_fog_override(
    snapshot: WeatherSnapshot,
    simulated_fog_level: Literal["none", "moderate", "dense"],
) -> WeatherSnapshot:
    if simulated_fog_level == "none":
        return snapshot
    if simulated_fog_level == "moderate":
        return snapshot.model_copy(
            update={
                "visibility_m": 650.0,
                "relative_humidity_pct": max(snapshot.relative_humidity_pct, 91.0),
                "fog_risk": "moderate_fog",
                "source": "simulated",
            }
        )
    return snapshot.model_copy(
        update={
            "visibility_m": 180.0,
            "relative_humidity_pct": max(snapshot.relative_humidity_pct, 97.0),
            "fog_risk": "dense_fog",
            "source": "simulated",
        }
    )


async def fetch_corridor_weather(
    settings: Settings,
    simulated_fog_level: Literal["none", "moderate", "dense"] = "none",
    lat: float = _CORRIDOR_LAT,
    lon: float = _CORRIDOR_LON,
) -> WeatherSnapshot:
    """Fetch current Open-Meteo weather/visibility for the queried corridor/destination."""
    now = time.time()
    cache_key = f"{round(lat, 2)}:{round(lon, 2)}"
    cached = _WEATHER_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return _apply_fog_override(cached[1], simulated_fog_level)

    url = "https://api.open-meteo.com/v1/forecast"
    params: dict[str, str | float] = {
        "latitude": round(lat, 4),
        "longitude": round(lon, 4),
        "current": "temperature_2m,relative_humidity_2m,dew_point_2m,wind_speed_10m,visibility",
        "timezone": "Asia/Kolkata",
    }

    snapshot: WeatherSnapshot | None = None
    try:
        async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            cur = resp.json().get("current", {})
            vis_m = float(cur.get("visibility", 8500.0))
            snapshot = WeatherSnapshot(
                temperature_c=round(float(cur.get("temperature_2m", 19.5)), 1),
                relative_humidity_pct=round(float(cur.get("relative_humidity_2m", 68.0)), 1),
                dew_point_c=round(float(cur.get("dew_point_2m", 13.4)), 1),
                wind_speed_kmh=round(float(cur.get("wind_speed_10m", 7.2)), 1),
                visibility_m=round(vis_m, 0),
                fog_risk=_classify_fog(vis_m),
                source="open_meteo",
            )
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        snapshot = None

    if snapshot is None:
        snapshot = WeatherSnapshot(
            temperature_c=17.8,
            relative_humidity_pct=74.0,
            dew_point_c=13.1,
            wind_speed_kmh=6.4,
            visibility_m=6200.0,
            fog_risk="clear",
            source="baseline_fallback",
        )

    _WEATHER_CACHE[cache_key] = (now + settings.cache_ttl_seconds, snapshot)
    return _apply_fog_override(snapshot, simulated_fog_level)
