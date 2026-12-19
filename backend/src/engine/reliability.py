"""Stochastic P(catch), winter visibility penalty, and Minimum Expected Arrival Time (MEAT)."""

from __future__ import annotations

from models import SegmentState, WeatherSnapshot


def _weather_penalty(weather: WeatherSnapshot) -> float:
    vis_pen = 0.0
    if weather.visibility_m < 400:
        vis_pen = 0.14
    elif weather.visibility_m < 1200:
        vis_pen = 0.08
    elif weather.visibility_m < 4000:
        vis_pen = 0.03

    rain_pen = 0.0
    if weather.precipitation_mm >= 10.0:
        rain_pen = 0.12
    elif weather.precipitation_mm >= 2.5:
        rain_pen = 0.07
    elif weather.precipitation_mm >= 0.5:
        rain_pen = 0.03

    wind_pen = 0.03 if weather.wind_speed_kmh >= 35.0 else 0.0
    return min(0.24, vis_pen + rain_pen + wind_pen)


def compute_catch_probability(
    strategy: str,
    legs: list[SegmentState],
    weather: WeatherSnapshot,
    transfer_count: int,
) -> float:
    """Estimate connection survival probability P(catch) in [0.15, 0.99]."""
    env_pen = _weather_penalty(weather)
    total_delay = sum(seg.traffic_delay_min for seg in legs)

    if strategy == "ridecheap_switch":
        # On-demand ride-hailing eliminates bus-to-bus missed-connection risk.
        base = 0.97 - (env_pen * 0.25) - min(0.08, total_delay * 0.0015)
        return round(min(0.99, max(0.75, base)), 2)

    if strategy == "usual_trunk":
        # Staying through Secunderabad exposes the transfer to urban bottleneck variance.
        base = 0.91 - (env_pen * 1.1) - min(0.35, total_delay * 0.006)
        return round(min(0.98, max(0.35, base)), 2)

    # Timed intermediate bus transfer(s) at Alwal or Suchitra.
    transfer_factor = 1.0 + max(0, transfer_count - 1) * 0.65
    base = 0.93 - (env_pen * 0.65 * transfer_factor) - min(0.18, total_delay * 0.003)
    return round(min(0.98, max(0.45, base)), 2)


def compute_meat_min(
    expected_duration_min: float,
    catch_probability: float,
    transfer_count: int,
    strategy: str,
) -> float:
    """Compute Minimum Expected Arrival Time (MEAT) including missed-transfer wait risk."""
    if strategy == "ridecheap_switch":
        pickup_overhead = 6.0
        return round(expected_duration_min + pickup_overhead, 1)

    miss_prob = max(0.0, 1.0 - catch_probability)
    avg_headway_penalty_min = 18.0 if strategy == "usual_trunk" else 14.0
    transfer_wait = 5.0 * transfer_count
    meat = expected_duration_min + transfer_wait + (miss_prob * avg_headway_penalty_min)
    return round(meat, 1)
