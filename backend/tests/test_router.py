"""Scenario tests for corridor routing, reliability, and switch hysteresis."""

from __future__ import annotations

from config import get_settings
from data.gtfs_loader import load_corridor_graph
from engine.router import optimize_corridor
from models import OptimizeRequest, SegmentState, WeatherSnapshot


def _clear_weather() -> WeatherSnapshot:
    return WeatherSnapshot(
        temperature_c=20.0,
        relative_humidity_pct=65.0,
        dew_point_c=13.0,
        wind_speed_kmh=8.0,
        visibility_m=8000.0,
        fog_risk="clear",
        source="baseline_fallback",
    )


def _segments_with_sec_delay(delay_min: float) -> list[SegmentState]:
    graph = load_corridor_graph()
    segs: list[SegmentState] = []
    for edge in graph.edges.values():
        in_sec_jam = (edge.from_id, edge.to_id) in {("ALWL", "SEC"), ("SEC", "GDM")}
        extra = delay_min * 0.5 if in_sec_jam else 0.0
        segs.append(
            SegmentState(
                from_id=edge.from_id,
                to_id=edge.to_id,
                distance_km=edge.distance_km,
                base_duration_min=edge.base_duration_min,
                traffic_delay_min=extra,
                effective_duration_min=edge.base_duration_min + extra,
                source="simulated" if extra > 0 else "baseline_fallback",
            )
        )
    return segs


def test_hysteresis_suppresses_small_gain_in_clear_traffic() -> None:
    graph = load_corridor_graph()
    settings = get_settings()
    segs = _segments_with_sec_delay(0.0)

    res = optimize_corridor(OptimizeRequest(), graph, segs, _clear_weather(), settings)
    assert res.switch_decision.should_switch is False


def test_disruption_triggers_alwal_switch() -> None:
    graph = load_corridor_graph()
    settings = get_settings()
    segs = _segments_with_sec_delay(45.0)
    dense_fog = _clear_weather().model_copy(update={"visibility_m": 200.0, "fog_risk": "dense_fog"})

    res = optimize_corridor(OptimizeRequest(), graph, segs, dense_fog, settings)
    assert res.switch_decision.should_switch is True
    assert res.switch_decision.recommended_stop_id == "ALWL"
    assert res.switch_decision.net_minutes_saved >= 35.0
    assert any(r.badge == "Cheapest" for r in res.routes)
    assert any(r.badge == "Fastest" for r in res.routes)
