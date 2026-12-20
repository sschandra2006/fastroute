"""Scenario tests for corridor routing, reliability, and switch hysteresis."""

from __future__ import annotations

from config import get_settings
from data.google_maps import LiveRoadRoute
from data.gtfs_loader import load_corridor_graph
from engine.ridecheap import estimate_ridecheap_quotes
from engine.router import optimize_corridor, optimize_custom_places
from models import OptimizeRequest, SegmentState, StopNode, WeatherSnapshot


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
                source="google_routes_live" if extra > 0 else "baseline_fallback",
            )
        )
    return segs


def test_hysteresis_suppresses_small_gain_in_clear_traffic() -> None:
    graph = load_corridor_graph()
    settings = get_settings()
    segs = _segments_with_sec_delay(0.0)

    res = optimize_corridor(
        OptimizeRequest(origin_id="GDK", destination_id="GDM"),
        graph,
        segs,
        _clear_weather(),
        settings,
    )
    assert res.switch_decision.should_switch is False


def test_disruption_triggers_alwal_switch() -> None:
    graph = load_corridor_graph()
    settings = get_settings()
    segs = _segments_with_sec_delay(45.0)
    dense_fog = _clear_weather().model_copy(update={"visibility_m": 200.0, "fog_risk": "dense_fog"})

    res = optimize_corridor(
        OptimizeRequest(origin_id="GDK", destination_id="GDM"),
        graph,
        segs,
        dense_fog,
        settings,
    )
    assert res.switch_decision.should_switch is True
    assert res.switch_decision.recommended_stop_id == "ALWL"
    assert res.switch_decision.net_minutes_saved >= 35.0
    assert any(r.badge == "Cheapest" for r in res.routes)
    assert any(r.badge == "Fastest" for r in res.routes)


def test_rain_and_terrain_affect_ridecheap_and_reliability() -> None:
    pickup = StopNode(id="A", name="Start", lat=17.44, lon=78.48, role="origin")
    dest = StopNode(id="B", name="Hilltop", lat=17.50, lon=78.40, role="destination")
    clear = _clear_weather()
    storm_hill = clear.model_copy(
        update={
            "precipitation_mm": 11.0,
            "condition": "Heavy Rain",
            "elevation_gain_m": 260.0,
            "terrain_grade_pct": 3.2,
            "aqi": 140,
        }
    )

    q_clear = estimate_ridecheap_quotes(pickup, dest, 12.0, 26.0, weather=clear)
    q_storm = estimate_ridecheap_quotes(pickup, dest, 12.0, 26.0, weather=storm_hill)
    assert q_storm[0].estimated_duration_min > q_clear[0].estimated_duration_min
    assert q_storm[0].estimated_fare_inr > q_clear[0].estimated_fare_inr


def test_tolls_and_severe_aqi_integrated_in_custom_routes() -> None:
    graph = load_corridor_graph()
    orig = StopNode(id="CUSTOM_A", name="Hyderabad", lat=17.385, lon=78.486, role="origin")
    dest = StopNode(id="CUSTOM_B", name="Vijayawada", lat=16.506, lon=80.648, role="destination")
    road = LiveRoadRoute(
        distance_km=275.0,
        live_duration_min=310.0,
        static_duration_min=285.0,
        points=[(17.385, 78.486), (16.506, 80.648)],
        summary="NH65",
        source="aws_location_routes",
        toll_inr=340.0,
    )
    severe_weather = _clear_weather().model_copy(
        update={"precipitation_mm": 6.0, "aqi": 220, "elevation_gain_m": 210.0}
    )
    res = optimize_custom_places(OptimizeRequest(), orig, dest, [road], graph, severe_weather)
    car_opt = next(r for r in res.routes if r.id == "car_direct")
    assert "highway tolls" in car_opt.notes
    assert "AQI 220" in car_opt.notes
    assert car_opt.cost.total_cost_inr >= round(275.0 * 10.5 + 340.0)
