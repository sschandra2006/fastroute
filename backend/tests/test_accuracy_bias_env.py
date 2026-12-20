"""Ground-truth accuracy, algorithmic bias, multi-factor sensitivity & live .env test suite."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import boto3
import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient

from config import Settings
from data.aws_location import (
    _effective_aws_departure_iso,
    _extract_toll_inr,
    fetch_aws_routes,
    search_aws_places,
)
from data.google_maps import LiveRoadRoute
from data.gtfs_loader import load_corridor_graph
from data.live_flights import (
    LiveFlightOffer,
    _parse_aviationstack_payload,
    _parse_google_flights_payload,
)
from data.live_hubs import (
    merge_hub_sets,
    minutes_until_departure,
    static_bus_fallback,
    static_metro_fallback,
)
from data.multimodal_hubs import (
    BUS_HUBS,
    METRO_HUBS,
    RAIL_HUBS,
    SHIP_PORTS,
    TransitHub,
    dist_km,
    nearest_hub,
)
from data.weather import _classify_fog, fetch_corridor_weather
from engine.cost import attach_cost_per_minute, build_cost_breakdown, clamp_tgsrtc_fare
from engine.multimodal import (
    _candidate_city_bus_hubs,
    _estimate_train_fare_band,
    _feeder_leg,
    _metro_corridor_polyline,
    _rank_flights_for_time,
    _urban_rail_wait_min,
    add_multimodal_options,
    estimate_bus_fare,
    hop_duration_range,
    road_estimate_km,
    route_passes_distance_guard,
    traffic_status,
)
from engine.policy import evaluate_switch_policy
from engine.reliability import compute_catch_probability, compute_meat_min
from engine.ridecheap import estimate_ridecheap_quotes, group_ridecheap_by_category
from engine.router import (
    _parse_departure_dt,
    _prune_pareto_routes,
    haversine_km,
    optimize_corridor,
    optimize_custom_places,
)
from main import app
from models import OptimizeRequest, RouteHop, RouteOption, SegmentState, StopNode, WeatherSnapshot

_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"
_IST = ZoneInfo("Asia/Kolkata")


def _base_weather(**updates: object) -> WeatherSnapshot:
    snap = WeatherSnapshot(
        temperature_c=26.0,
        relative_humidity_pct=62.0,
        dew_point_c=18.0,
        wind_speed_kmh=9.0,
        visibility_m=9500.0,
        fog_risk="clear",
        precipitation_mm=0.0,
        condition="Clear",
        aqi=45,
        elevation_origin_m=510.0,
        elevation_dest_m=520.0,
        elevation_gain_m=15.0,
        terrain_grade_pct=0.2,
        source="open_meteo",
    )
    return snap.model_copy(update=updates) if updates else snap


def _make_settings(overrides: dict[str, object] | None = None) -> Settings:
    raw: dict[str, object] = {
        "google_maps_api_key": "",
        "tomtom_api_key": "",
        "serpapi_key": "",
        "searchapi_key": "",
        "aviationstack_key": "",
        "aws_use_location": False,
        "routing_provider_priority": "auto",
        "bedrock_model_id": "",
        "cloudwatch_namespace": "",
        "s3_bucket": "",
        "s3_open_data_prefix": "open_data",
        "corridor_s3_key": "corridor_graph.json",
        "ddb_table": "",
        "sns_topic_arn": "",
        "aws_region": "ap-south-1",
        "cors_origins": ("http://localhost:5173",),
        "cache_ttl_seconds": 300,
        "hysteresis_min_savings_min": 15.0,
        "hysteresis_min_catch_prob": 0.80,
        "http_timeout_seconds": 4.0,
    }
    if overrides:
        raw.update(overrides)
    return Settings(**raw)  # type: ignore[arg-type]


def _env_settings() -> tuple[dict[str, str | None], Settings]:
    vals = dotenv_values(_ROOT_ENV) if _ROOT_ENV.exists() else {}
    return vals, _make_settings(
        {
            "google_maps_api_key": (vals.get("GOOGLE_MAPS_API_KEY") or "").strip(),
            "tomtom_api_key": (vals.get("TOMTOM_API_KEY") or "").strip(),
            "serpapi_key": (vals.get("SERPAPI_KEY") or "").strip(),
            "searchapi_key": (vals.get("SEARCHAPI_KEY") or "").strip(),
            "aviationstack_key": (vals.get("AVIATIONSTACK_KEY") or "").strip(),
            "aws_use_location": (vals.get("AWS_USE_LOCATION") or "").lower() == "true",
            "routing_provider_priority": (vals.get("ROUTING_PROVIDER_PRIORITY") or "auto").lower(),
            "s3_bucket": (vals.get("FASTROUTE_S3_BUCKET") or "").strip(),
            "ddb_table": (vals.get("FASTROUTE_DDB_TABLE") or "").strip(),
            "sns_topic_arn": (vals.get("FASTROUTE_SNS_TOPIC_ARN") or "").strip(),
            "aws_region": (vals.get("AWS_REGION") or "ap-south-1").strip(),
        }
    )


# ---------------------------------------------------------------------------
# 1. Ground-Truth Geospatial Distance & Symmetry Invariants (12 tests)
# ---------------------------------------------------------------------------
_CITY_COORDS: list[tuple[str, float, float, str, float, float, float, float]] = [
    ("Hyderabad", 17.3850, 78.4867, "Warangal", 17.9689, 79.5941, 125.0, 145.0),
    ("Secunderabad", 17.4399, 78.4983, "Vijayawada", 16.5062, 80.6480, 240.0, 265.0),
    ("Mumbai", 19.0760, 72.8777, "Pune", 18.5204, 73.8567, 110.0, 130.0),
    ("Delhi", 28.6139, 77.2090, "Jaipur", 26.9124, 75.7873, 225.0, 255.0),
    ("Bengaluru", 12.9716, 77.5946, "Chennai", 13.0827, 80.2707, 280.0, 305.0),
    ("Chennai", 13.0827, 80.2707, "Puducherry", 11.9416, 79.8083, 125.0, 150.0),
    ("Kochi", 9.9312, 76.2673, "Coimbatore", 11.0168, 76.9558, 130.0, 155.0),
    ("Bhopal", 23.2599, 77.4126, "Puducherry", 11.9416, 79.8083, 1250.0, 1320.0),
    ("Jalgaon", 21.0077, 75.5626, "Gandimaisamma", 17.5476, 78.4041, 470.0, 515.0),
    ("Alwal", 17.5015, 78.5048, "Gandimaisamma", 17.5476, 78.4041, 10.0, 14.0),
    ("Hitec City", 17.4486, 78.3832, "Charminar", 17.3616, 78.4747, 12.0, 16.0),
    ("Mumbai", 19.0760, 72.8777, "Goa", 15.2993, 74.1240, 420.0, 460.0),
]


@pytest.mark.parametrize(
    ("a_name", "a_lat", "a_lon", "b_name", "b_lat", "b_lon", "min_km", "max_km"),
    _CITY_COORDS,
)
def test_ground_truth_haversine_bounds_and_symmetry(
    a_name: str,
    a_lat: float,
    a_lon: float,
    b_name: str,
    b_lat: float,
    b_lon: float,
    min_km: float,
    max_km: float,
) -> None:
    d_ab = haversine_km(a_lat, a_lon, b_lat, b_lon)
    d_ba = haversine_km(b_lat, b_lon, a_lat, a_lon)
    assert d_ab == d_ba, f"Asymmetric distance for {a_name}->{b_name}"
    assert min_km <= d_ab <= max_km
    a_node = StopNode(id="A", name=a_name, lat=a_lat, lon=a_lon, role="origin")
    b_node = StopNode(id="B", name=b_name, lat=b_lat, lon=b_lon, role="destination")
    assert road_estimate_km(a_node, b_node) >= d_ab


# ---------------------------------------------------------------------------
# 2. Fog Classification, Traffic Status & Duration Ranges (14 tests)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("vis_m", "expected_risk"),
    [
        (150.0, "dense_fog"),
        (399.0, "dense_fog"),
        (400.0, "moderate_fog"),
        (1199.0, "moderate_fog"),
        (1200.0, "haze"),
        (3999.0, "haze"),
        (4000.0, "clear"),
        (12000.0, "clear"),
    ],
)
def test_fog_risk_thresholds(vis_m: float, expected_risk: str) -> None:
    assert _classify_fog(vis_m) == expected_risk


@pytest.mark.parametrize(
    ("delay_min", "expected_status"),
    [
        (0.0, "clear"),
        (4.9, "clear"),
        (5.0, "moderate"),
        (14.9, "moderate"),
        (15.0, "heavy"),
        (45.0, "heavy"),
    ],
)
def test_traffic_status_thresholds(delay_min: float, expected_status: str) -> None:
    assert traffic_status(delay_min) == expected_status
    low, high = hop_duration_range(25.0, delay_min)
    assert 3 <= low < high


# ---------------------------------------------------------------------------
# 3. TGSRTC Tariff Slabs, Mahalakshmi Equity & Sunk-Cost Math (14 tests)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("dist_km_val", "min_fare", "max_fare", "expected_mode"),
    [
        (2.0, 20.0, 20.0, "ordinary"),
        (8.0, 35.0, 35.0, "metro_express"),
        (22.0, 50.0, 50.0, "metro_express"),
        (35.0, 60.0, 60.0, "deluxe"),
        (50.0, 100.0, 110.0, "trunk"),
        (180.0, 370.0, 390.0, "trunk"),
        (900.0, 1850.0, 1950.0, "trunk"),
    ],
)
def test_bus_fare_distance_scaling(
    dist_km_val: float,
    min_fare: float,
    max_fare: float,
    expected_mode: str,
) -> None:
    fare, mode = estimate_bus_fare(dist_km_val)
    assert mode == expected_mode
    assert min_fare <= fare <= max_fare


@pytest.mark.parametrize(
    ("service_type", "raw_fare", "expected_clamped"),
    [
        ("ordinary", 5.0, 15.0),
        ("ordinary", 90.0, 50.0),
        ("metro_express", 90.0, 60.0),
        ("deluxe", 120.0, 70.0),
        ("trunk", 430.0, 430.0),
        ("train", 1450.0, 1450.0),
    ],
)
def test_clamp_tgsrtc_fare_preserves_intercity_and_clamps_city(
    service_type: str,
    raw_fare: float,
    expected_clamped: float,
) -> None:
    assert clamp_tgsrtc_fare(raw_fare, service_type) == expected_clamped


@pytest.mark.parametrize(
    ("mode", "mahalakshmi", "expected_waived"),
    [
        ("ordinary", True, True),
        ("metro_express", True, True),
        ("deluxe", True, False),
        ("trunk", True, False),
        ("metro", True, False),
        ("bike_taxi", True, False),
        ("ordinary", False, False),
    ],
)
def test_mahalakshmi_bias_and_waiver_rules(
    mode: str,
    mahalakshmi: bool,
    expected_waived: bool,
) -> None:
    bd = build_cost_breakdown(430.0, [("Leg", 40.0, mode)], mahalakshmi_eligible=mahalakshmi)
    assert bd.items[-1].mahalakshmi_waived is expected_waived
    if expected_waived:
        assert bd.extra_cost_inr == 0.0
    else:
        assert bd.extra_cost_inr > 0.0
    assert bd.total_cost_inr == round(bd.trunk_sunk_inr + bd.extra_cost_inr, 2)
    assert bd.cost_range_inr[0] <= bd.total_cost_inr <= bd.cost_range_inr[1]


# ---------------------------------------------------------------------------
# 4. Multi-Factor Physics Monotonicity (Rain, Fog, Climb, AQI, Tolls) (18 tests)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("precip_mm", "vis_m", "wind_kmh"),
    [(0.0, 9500.0, 8.0), (1.5, 4500.0, 15.0), (4.0, 1000.0, 22.0), (12.0, 300.0, 40.0)],
)
def test_catch_probability_degrades_monotonically_with_weather(
    precip_mm: float,
    vis_m: float,
    wind_kmh: float,
) -> None:
    clear_w = _base_weather()
    bad_w = _base_weather(precipitation_mm=precip_mm, visibility_m=vis_m, wind_speed_kmh=wind_kmh)
    segs = [
        SegmentState(
            from_id="A",
            to_id="B",
            distance_km=12.0,
            base_duration_min=24.0,
            traffic_delay_min=10.0,
            effective_duration_min=34.0,
        )
    ]
    p_clear = compute_catch_probability("usual_trunk", segs, clear_w, transfer_count=1)
    p_bad = compute_catch_probability("usual_trunk", segs, bad_w, transfer_count=1)
    assert 0.15 <= p_bad <= p_clear <= 0.99
    if precip_mm > 0 or vis_m < 4000:
        assert p_bad < p_clear


@pytest.mark.parametrize("distance_km", [3.0, 10.0, 25.0])
@pytest.mark.parametrize(
    "weather_patch",
    [
        {"precipitation_mm": 9.0, "condition": "Heavy Rain"},
        {"visibility_m": 250.0, "fog_risk": "dense_fog"},
        {"elevation_gain_m": 260.0, "terrain_grade_pct": 3.5},
    ],
)
def test_ridecheap_increases_time_and_fare_under_adverse_environment(
    distance_km: float,
    weather_patch: dict[str, object],
) -> None:
    a = StopNode(id="A", name="Origin", lat=17.45, lon=78.48, role="origin")
    b = StopNode(id="B", name="Dest", lat=17.52, lon=78.40, role="destination")
    clear = _base_weather()
    adverse = _base_weather(**weather_patch)
    q_clear = estimate_ridecheap_quotes(a, b, distance_km, distance_km * 2.2, weather=clear)
    q_adv = estimate_ridecheap_quotes(a, b, distance_km, distance_km * 2.2, weather=adverse)
    assert q_adv[0].estimated_duration_min > q_clear[0].estimated_duration_min
    assert q_adv[0].estimated_fare_inr >= q_clear[0].estimated_fare_inr


@pytest.mark.parametrize(
    ("raw_val", "dist_km_val", "expected_toll"),
    [
        (85.0, 45.0, 85.0),
        (340.0, 275.0, 340.0),
        (135815.0, 1631.0, 0.0),  # Anomalous AWS multi-state booth summation rejected
        (950.0, 30.0, 0.0),  # > 4.5 INR/km anomaly rejected
        (0.0, 100.0, 0.0),
    ],
)
def test_aws_toll_anomaly_guard(
    raw_val: float,
    dist_km_val: float,
    expected_toll: float,
) -> None:
    summary: dict[str, object] = {"Tolls": {"Total": {"Currency": "INR", "Value": raw_val}}}
    assert _extract_toll_inr(summary, dist_km_val) == expected_toll


@pytest.mark.parametrize("toll_inr", [0.0, 120.0, 360.0])
def test_toll_only_applies_to_cab_not_bike_taxi(toll_inr: float) -> None:
    a = StopNode(id="A", name="Start", lat=17.44, lon=78.48, role="origin")
    b = StopNode(id="B", name="ORR Exit", lat=17.55, lon=78.30, role="destination")
    q_base = estimate_ridecheap_quotes(a, b, 24.0, 35.0, toll_inr=0.0)
    q_toll = estimate_ridecheap_quotes(a, b, 24.0, 35.0, toll_inr=toll_inr)
    bike_base = next(q for q in q_base if q.vehicle_type == "bike_taxi")
    bike_toll = next(q for q in q_toll if q.vehicle_type == "bike_taxi")
    cab_base = next(q for q in q_base if q.vehicle_type == "cab")
    cab_toll = next(q for q in q_toll if q.vehicle_type == "cab")
    assert bike_toll.estimated_fare_inr == bike_base.estimated_fare_inr
    assert cab_toll.estimated_fare_inr == round(cab_base.estimated_fare_inr + toll_inr)


# ---------------------------------------------------------------------------
# 5. Bias, Safety Filters, Hysteresis & Anti-Repetition Invariants (18 tests)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(("luggage", "night"), [(True, False), (False, True), (True, True)])
def test_safety_and_luggage_filters_exclude_bike_taxis(luggage: bool, night: bool) -> None:
    a = StopNode(id="A", name="Hub", lat=17.50, lon=78.50, role="transfer_hub")
    b = StopNode(id="B", name="Home", lat=17.54, lon=78.40, role="destination")
    quotes = estimate_ridecheap_quotes(a, b, 12.0, 25.0, luggage_mode=luggage, night_safety=night)
    assert quotes
    assert all(q.vehicle_type != "bike_taxi" for q in quotes)
    groups = group_ridecheap_by_category(quotes)
    assert len(groups) == 2
    assert [g.category_name for g in groups] == ["Auto Rickshaw", "Economy Cab"]


@pytest.mark.parametrize(
    ("savings_min", "catch_prob", "budget", "rc_fare", "expect_switch"),
    [
        (10.0, 0.95, 300.0, 80.0, False),  # Below 15m hysteresis
        (14.9, 0.95, 300.0, 80.0, False),  # Below 15m hysteresis
        (15.0, 0.80, 300.0, 80.0, True),  # Meets both thresholds
        (28.0, 0.55, 20.0, 80.0, False),  # Stranded passenger guard (P<0.80 & no affordable backup)
        (28.0, 0.55, 100.0, 80.0, True),  # RideCheap backup rescues low P(catch)
        (30.0, 0.95, 10.0, 80.0, False),  # Exceeds max_extra_budget
    ],
)
def test_switch_policy_hysteresis_and_stranded_guard(
    savings_min: float,
    catch_prob: float,
    budget: float,
    rc_fare: float,
    expect_switch: bool,
) -> None:
    cfg = _make_settings()
    base_cost = build_cost_breakdown(430.0, [("SEC->GDM", 45.0, "ordinary")], False)
    alt_cost = build_cost_breakdown(430.0, [("ALWL->GDM", 30.0, "metro_express")], False)
    baseline = RouteOption(
        id="usual_trunk",
        name="Via Secunderabad",
        strategy="usual_trunk",
        stops=["GDK", "ALWL", "SEC", "GDM"],
        polyline=[],
        expected_duration_min=260.0,
        meat_min=270.0,
        minutes_saved_vs_baseline=0.0,
        catch_probability=0.82,
        cost=base_cost,
        notes="baseline",
    )
    alt = RouteOption(
        id="direct_lateral",
        name="Alwal Direct",
        strategy="direct_lateral",
        stops=["GDK", "ALWL", "GDM"],
        polyline=[],
        expected_duration_min=260.0 - savings_min,
        meat_min=270.0 - savings_min,
        minutes_saved_vs_baseline=savings_min,
        catch_probability=catch_prob,
        cost=alt_cost,
        drop_stop_id="ALWL",
        drop_stop_name="Alwal",
        notes="alt",
    )
    a = StopNode(id="ALWL", name="Alwal", lat=17.50, lon=78.50, role="transfer_hub")
    b = StopNode(id="GDM", name="GDM", lat=17.54, lon=78.40, role="destination")
    rc = estimate_ridecheap_quotes(a, b, 12.0, 25.0)[0].model_copy(
        update={"estimated_fare_inr": rc_fare}
    )
    dec = evaluate_switch_policy(baseline, [alt], [rc], budget, cfg)
    assert dec.should_switch is expect_switch


def test_severe_aqi_penalizes_open_bike_relative_to_enclosed_modes() -> None:
    graph = load_corridor_graph()
    orig = StopNode(id="CUSTOM_A", name="Secunderabad", lat=17.44, lon=78.50, role="origin")
    dest = StopNode(id="CUSTOM_B", name="Hitec City", lat=17.45, lon=78.38, role="destination")
    road = LiveRoadRoute(
        distance_km=16.0,
        live_duration_min=36.0,
        static_duration_min=28.0,
        points=[(17.44, 78.50), (17.45, 78.38)],
        summary="Urban Road",
        source="aws_location_routes",
    )
    clean_res = optimize_custom_places(
        OptimizeRequest(), orig, dest, [road], graph, _base_weather()
    )
    smog_res = optimize_custom_places(
        OptimizeRequest(),
        orig,
        dest,
        [road],
        graph,
        _base_weather(aqi=240, precipitation_mm=7.0),
    )
    clean_bike = next(r for r in clean_res.routes if r.id == "ridecheap_direct")
    smog_bike = next(r for r in smog_res.routes if r.id == "ridecheap_direct")
    assert smog_bike.meat_min >= clean_bike.meat_min + 10.0
    assert "AQI 240" in smog_bike.notes


# ---------------------------------------------------------------------------
# 6. Multimodal Eligibility, Distance Guard, OSM Deduplication & Flights (14 tests)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("orig_coords", "dest_coords", "expect_modes", "forbid_modes"),
    [
        ((17.4486, 78.3832), (17.3616, 78.4747), {"ridecheap", "metro"}, {"airplane", "ship"}),
        ((17.4483, 78.4983), (16.5062, 80.6480), {"train", "car"}, {"airplane"}),
        ((23.2599, 77.4126), (11.9416, 79.8083), {"train", "car"}, {"airplane"}),
        ((19.0760, 72.8777), (15.2993, 74.1240), {"ship", "train"}, {"airplane"}),
    ],
)
def test_multimodal_mode_eligibility_by_geography(
    orig_coords: tuple[float, float],
    dest_coords: tuple[float, float],
    expect_modes: set[str],
    forbid_modes: set[str],
) -> None:
    graph = load_corridor_graph()
    orig = StopNode(
        id="CUSTOM_A", name="Origin", lat=orig_coords[0], lon=orig_coords[1], role="origin"
    )
    dest = StopNode(
        id="CUSTOM_B", name="Dest", lat=dest_coords[0], lon=dest_coords[1], role="destination"
    )
    d_km = max(5.0, round(dist_km(orig.lat, orig.lon, dest.lat, dest.lon) * 1.2, 1))
    road = LiveRoadRoute(
        distance_km=d_km,
        live_duration_min=round(d_km * 1.4, 1),
        static_duration_min=round(d_km * 1.3, 1),
        points=[orig_coords, dest_coords],
        summary="Road",
        source="aws_location_routes",
    )
    res = optimize_custom_places(OptimizeRequest(), orig, dest, [road], graph, _base_weather())
    modes = {r.primary_mode for r in res.routes}
    assert expect_modes.issubset(modes)
    assert modes.isdisjoint(forbid_modes)
    meats = [r.meat_min for r in res.routes]
    assert meats == sorted(meats)


def test_overpass_local_bus_stands_never_crowd_out_major_intercity_hubs() -> None:
    mp = StopNode(id="CUSTOM_A", name="MP", lat=23.26475, lon=77.40524, role="origin")
    pdy = StopNode(id="CUSTOM_B", name="PDY", lat=11.92993, lon=79.82468, role="destination")
    noise_osm = [
        TransitHub(f"OSM_B_{i}", f"LOC{i}-BUS", f"Local Stand {i}", 11.93 + i * 0.03, 79.82, "bus")
        for i in range(4)
    ]
    merged = merge_hub_sets(BUS_HUBS, noise_osm)
    chosen = _candidate_city_bus_hubs(mp, pdy, bus_hubs=merged)
    assert any(h.id == "B_MAA_KL" for h, _ in chosen)


def test_distance_guard_rejects_short_teleport_route() -> None:
    o = StopNode(id="O", name="MP", lat=23.26, lon=77.41, role="origin")
    d = StopNode(id="D", name="PDY", lat=11.93, lon=79.82, role="destination")
    bad_hop = RouteHop(
        step_number=1,
        from_code="A",
        to_code="B",
        from_id="O",
        from_name="MP",
        to_id="D",
        to_name="PDY",
        mode="cab",
        bus_or_service="Corrupt Hop",
        distance_km=12.0,
        duration_min=15.0,
        traffic_delay_min=0.0,
        traffic_status="clear",
        wait_min=0.0,
        depart_offset_min=0.0,
        arrive_offset_min=15.0,
        depart_time="10:00 AM",
        arrive_time="10:15 AM",
        fare_inr=50.0,
    )
    fake_short = RouteOption(
        id="bad",
        name="Teleport",
        strategy="direct_lateral",
        stops=["O", "D"],
        polyline=[],
        expected_duration_min=15.0,
        meat_min=15.0,
        minutes_saved_vs_baseline=0.0,
        catch_probability=0.9,
        cost=build_cost_breakdown(0.0, [("hop", 50.0, "cab")], False),
        hops=[bad_hop],
        notes="teleport",
    )
    assert route_passes_distance_guard(fake_short, o, d) is False


def test_ship_ports_and_static_fallbacks_and_helpers() -> None:
    assert nearest_hub(19.0760, 72.8777, SHIP_PORTS, 25.0) is not None
    assert len(static_bus_fallback(17.44, 78.49)) >= 2
    assert len(static_metro_fallback(17.44, 78.49)) >= 5
    cost0 = build_cost_breakdown(430.0, [("X", 30.0, "ordinary")], False)
    assert attach_cost_per_minute(cost0, 480.0, 0.0).cost_per_minute_saved is None
    assert compute_meat_min(40.0, 0.9, 1, "ridecheap_switch") == 46.0
    assert (
        add_multimodal_options(
            OptimizeRequest(),
            StopNode(id="A", name="A", lat=17.44, lon=78.49, role="origin"),
            StopNode(id="B", name="B", lat=17.445, lon=78.495, role="destination"),
            0.8,
            _base_weather(),
            datetime.now(_IST),
        )[0]
        == []
    )


def test_flight_parsers_reject_invalid_offers_and_sort_cheapest_first() -> None:
    parsed = _parse_google_flights_payload(
        {
            "best_flights": [
                {
                    "price": "6,400",
                    "total_duration": 95,
                    "flights": [
                        {
                            "airline": "Air India",
                            "flight_number": "AI 510",
                            "departure_airport": {"time": "2026-12-20 10:00"},
                            "arrival_airport": {"time": "2026-12-20 11:35"},
                        }
                    ],
                },
                {
                    "price": "4,150",
                    "total_duration": 85,
                    "flights": [
                        {
                            "airline": "IndiGo",
                            "flight_number": "6E 612",
                            "departure_airport": {"time": "2026-12-20 06:30"},
                            "arrival_airport": {"time": "2026-12-20 07:55"},
                        }
                    ],
                },
            ]
        },
        "HYD",
        "PNY",
    )
    assert [o.flight_code for o in parsed] == ["6E 612", "AI 510"]
    assert _parse_aviationstack_payload({"data": [{}]}, "HYD", "DEL") == []


# ---------------------------------------------------------------------------
# 7. Live .env Environment & AWS / Google Connectivity Verification (5 tests)
# ---------------------------------------------------------------------------
def test_live_env_aws_and_google_integration() -> None:
    vals, cfg = _env_settings()
    if not vals.get("FASTROUTE_S3_BUCKET"):
        pytest.skip("Live .env AWS bucket not configured.")
    profile = (vals.get("AWS_PROFILE") or "fastroute").strip()
    sess = boto3.Session(profile_name=profile, region_name=cfg.aws_region)
    acct = sess.client("sts").get_caller_identity()["Account"]
    expected_acct = (vals.get("AWS_ACCOUNT_ID") or "").strip()
    if expected_acct:
        assert acct == expected_acct
    else:
        assert len(acct) == 12 and acct.isdigit()

    # Verify S3 corridor_graph.json object, DynamoDB FastRouteState table & SNS topic exist
    s3_obj = sess.client("s3").get_object(Bucket=cfg.s3_bucket, Key=cfg.corridor_s3_key)
    assert b"GDK" in s3_obj["Body"].read()
    ddb_status = sess.client("dynamodb").describe_table(TableName=cfg.ddb_table)["Table"][
        "TableStatus"
    ]
    assert ddb_status == "ACTIVE"
    topics = [t["TopicArn"] for t in sess.client("sns").list_topics().get("Topics", [])]
    assert cfg.sns_topic_arn in topics


def test_live_aws_location_places_and_routes_with_env_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vals, cfg = _env_settings()
    if not cfg.aws_use_location:
        pytest.skip("AWS_USE_LOCATION not enabled in .env")
    monkeypatch.setenv("AWS_PROFILE", (vals.get("AWS_PROFILE") or "fastroute").strip())
    monkeypatch.setenv("AWS_REGION", cfg.aws_region)
    places = asyncio.run(search_aws_places("Warangal", cfg))
    assert places and places[0].name.startswith("Warangal")
    routes = asyncio.run(fetch_aws_routes(17.4399, 78.4983, 17.9689, 79.5941, cfg))
    assert routes and 110.0 <= routes[0].distance_km <= 190.0
    assert routes[0].source == "aws_location_routes"


def test_live_google_weather_elevation_and_aqi_when_key_configured() -> None:
    _, cfg = _env_settings()
    if not cfg.google_maps_api_key:
        pytest.skip("GOOGLE_MAPS_API_KEY not configured in .env")
    snap = asyncio.run(
        fetch_corridor_weather(
            cfg, lat=17.9689, lon=79.5941, origin_lat=17.4399, origin_lon=78.4983
        )
    )
    assert snap.source in {"google_weather", "open_meteo"}
    assert -10.0 <= snap.temperature_c <= 55.0
    assert snap.elevation_origin_m is not None
    assert snap.aqi is not None and snap.aqi > 0


# ---------------------------------------------------------------------------
# 8. Phase D — Pinpoint Paths, Surge Precision, Multi-Train & GPS Bias Tests
# ---------------------------------------------------------------------------
def test_short_feeder_leg_prefers_walk_under_1200m() -> None:
    origin = StopNode(id="A", name="Start", lat=17.4400, lon=78.4980, role="origin")
    station = StopNode(id="B", name="Secunderabad", lat=17.4436, lon=78.5015, role="transfer_hub")
    res = _feeder_leg(origin, station, "to Station", 3.0, False, False, {})
    assert res is not None
    leg, _ = res
    assert leg.mode == "walk"
    assert leg.fare_inr == 0.0
    assert leg.instructions


def test_metro_corridor_polyline_threads_intermediate_hubs() -> None:
    miyapur = next(h for h in METRO_HUBS if h.id == "M_MYP")
    lb_nagar = next(h for h in METRO_HUBS if h.id == "M_LBN")
    pts = _metro_corridor_polyline(miyapur, lb_nagar, METRO_HUBS)
    assert len(pts) >= 4
    assert pts[0] == (miyapur.lat, miyapur.lon)
    assert pts[-1] == (lb_nagar.lat, lb_nagar.lon)


def test_train_fare_bands_distinguish_vande_bharat_from_superfast() -> None:
    low_sf, high_sf = _estimate_train_fare_band(500.0, "SF")
    low_vb, high_vb = _estimate_train_fare_band(500.0, "VB")
    assert low_vb > low_sf
    assert high_vb > high_sf
    assert high_sf > low_sf


def test_ridecheap_surge_multiplier_for_peak_and_late_night() -> None:
    a = StopNode(id="A", name="Hub", lat=17.45, lon=78.48, role="origin")
    b = StopNode(id="B", name="Dest", lat=17.52, lon=78.40, role="destination")
    off_peak = datetime(2026, 12, 21, 14, 0, tzinfo=_IST)
    weekday_peak = datetime(2026, 12, 21, 9, 15, tzinfo=_IST)
    late_night = datetime(2026, 12, 21, 23, 45, tzinfo=_IST)
    q_off = estimate_ridecheap_quotes(a, b, 10.0, 22.0, depart_dt=off_peak)
    q_peak = estimate_ridecheap_quotes(a, b, 10.0, 22.0, depart_dt=weekday_peak)
    q_night = estimate_ridecheap_quotes(a, b, 10.0, 22.0, depart_dt=late_night)
    assert q_peak[0].estimated_fare_inr > q_off[0].estimated_fare_inr
    assert q_night[0].estimated_fare_inr > q_peak[0].estimated_fare_inr


def test_custom_intercity_includes_own_car_fuel_vs_cab_and_alt_highways() -> None:
    graph = load_corridor_graph()
    origin = StopNode(id="HYD", name="Secunderabad", lat=17.4399, lon=78.4983, role="origin")
    dest = StopNode(id="VJA", name="Vijayawada", lat=16.5062, lon=80.6480, role="destination")
    routes = [
        LiveRoadRoute(
            distance_km=275.0,
            live_duration_min=260.0,
            static_duration_min=240.0,
            points=[(17.4399, 78.4983), (17.0, 79.6), (16.5062, 80.6480)],
            summary="NH65",
            source="aws_location_routes",
            toll_inr=340.0,
            instructions=("Merge onto NH65 East", "Keep left toward Vijayawada"),
        ),
        LiveRoadRoute(
            distance_km=295.0,
            live_duration_min=290.0,
            static_duration_min=270.0,
            points=[(17.4399, 78.4983), (16.9, 79.4), (16.5062, 80.6480)],
            summary="Nagarjuna Sagar Rd",
            source="aws_location_routes",
            toll_inr=180.0,
            instructions=("Head south via Nagarjuna Sagar Rd",),
        ),
    ]
    req = OptimizeRequest(
        origin_id="CUSTOM",
        destination_id="CUSTOM",
        origin_place=None,
        destination_place=None,
        departure_time="2026-12-21T09:15:00",
    )
    resp = optimize_custom_places(
        req,
        origin,
        dest,
        routes,
        graph,
        _base_weather(),
        rail_hubs=RAIL_HUBS,
        metro_hubs=METRO_HUBS,
    )
    ids = {r.id for r in resp.routes}
    assert "car_direct" in ids
    assert "car_fuel" in ids
    assert "carpool_blablacar" in ids
    assert "car_alt_1" not in ids
    fuel = next(r for r in resp.routes if r.id == "car_fuel")
    pool = next(r for r in resp.routes if r.id == "carpool_blablacar")
    cab = next(r for r in resp.routes if r.id == "car_direct")
    assert pool.cost.total_cost_inr < fuel.cost.total_cost_inr < cab.cost.total_cost_inr
    assert cab.hops[0].instructions == ["Merge onto NH65 East", "Keep left toward Vijayawada"]


def test_parse_departure_dt_and_places_search_gps_bias() -> None:
    parsed = _parse_departure_dt("2026-12-21T09:30:00")
    assert parsed.hour == 9 and parsed.minute == 30
    with TestClient(app) as client:
        r = client.get("/places/search", params={"q": "Metro", "lat": "17.45", "lon": "78.48"})
        assert r.status_code == 200
        assert r.json()["results"]


def test_prune_pareto_routes_caps_and_keeps_core_winners() -> None:
    opts = [
        RouteOption(
            id=f"bus_{i}",
            name=f"Bus Option {i}",
            primary_mode="bus",
            strategy="direct_lateral",
            stops=["A", "B"],
            polyline=[(17.4, 78.4), (17.5, 78.5)],
            expected_duration_min=float(30 + i * 5),
            duration_range_min=(28 + i * 5, 35 + i * 5),
            meat_min=float(32 + i * 5),
            minutes_saved_vs_baseline=0.0,
            catch_probability=0.9,
            cost=build_cost_breakdown(0.0, [], False, []),
            hops=[
                RouteHop(
                    step_number=1,
                    from_id="A",
                    from_code="A",
                    from_name="A",
                    to_id="B",
                    to_code="B",
                    to_name="B",
                    mode="bus",
                    bus_or_service="Bus",
                    distance_km=10.0,
                    duration_min=float(30 + i * 5),
                    traffic_delay_min=0.0,
                    traffic_status="clear",
                    wait_min=0.0,
                    depart_offset_min=0.0,
                    arrive_offset_min=float(30 + i * 5),
                    duration_range_min=(28 + i * 5, 35 + i * 5),
                    depart_time="09:00 AM",
                    arrive_time="09:30 AM",
                    arrive_window="09:30–09:35 AM",
                    fare_inr=float(30 + i * 10),
                )
            ],
            notes="",
        )
        for i in range(22)
    ]
    pruned = _prune_pareto_routes(opts, max_routes=16)
    assert len(pruned) <= 16
    assert any(r.id == "bus_0" for r in pruned)


def test_departure_time_aware_rail_metro_flight_and_aws_helpers() -> None:
    arr_morning = datetime(2026, 12, 21, 8, 0, tzinfo=_IST)
    assert minutes_until_departure("09:15", arr_morning, min_buffer_min=20.0) == 75.0
    # Missed 08:10 with 20m buffer wraps cleanly to next day's departure
    assert minutes_until_departure("08:10", arr_morning, min_buffer_min=20.0) == 1450.0

    day_wait, day_closed = _urban_rail_wait_min(datetime(2026, 12, 21, 14, 0, tzinfo=_IST), 6.0)
    night_wait, night_closed = _urban_rail_wait_min(datetime(2026, 12, 21, 1, 30, tzinfo=_IST), 6.0)
    assert not day_closed and day_wait == 6.0
    assert night_closed and night_wait == 240.0

    f_early = LiveFlightOffer(
        "6E", "6E 101", "HYD", "DEL", "2026-12-21T07:00", "", 125.0, 0, 5200.0
    )
    f_viable = LiveFlightOffer(
        "6E", "6E 202", "HYD", "DEL", "2026-12-21T16:30", "", 130.0, 0, 5400.0
    )
    ranked = _rank_flights_for_time([f_early, f_viable], datetime(2026, 12, 21, 13, 0, tzinfo=_IST))
    assert ranked[0][0].flight_code == "6E 202"

    future_dt = datetime.now(_IST) + timedelta(hours=6)
    assert _effective_aws_departure_iso(future_dt) == future_dt.isoformat()
    past_dt = datetime.now(_IST) - timedelta(hours=2)
    assert _effective_aws_departure_iso(past_dt) > past_dt.isoformat()


def test_corridor_night_arrival_surge_and_full_car_lineup() -> None:
    from config import get_settings

    graph = load_corridor_graph()
    cfg = get_settings()
    segs = [
        SegmentState(
            from_id=e.from_id,
            to_id=e.to_id,
            distance_km=e.distance_km,
            base_duration_min=e.base_duration_min,
            traffic_delay_min=0.0,
            effective_duration_min=e.base_duration_min,
            source="aws_location_routes" if e.distance_km >= 40.0 else "baseline_fallback",
        )
        for e in graph.edges.values()
    ]
    day_res = optimize_corridor(
        OptimizeRequest(
            origin_id="GDK",
            destination_id="GDM",
            trunk_ticket_paid=0,
            departure_time="2027-01-09T10:00:00",
        ),
        graph,
        segs,
        _base_weather(),
        cfg,
    )
    night_arr_res = optimize_corridor(
        OptimizeRequest(
            origin_id="GDK",
            destination_id="GDM",
            trunk_ticket_paid=0,
            departure_time="2027-01-09T21:20:00",
        ),
        graph,
        segs,
        _base_weather(),
        cfg,
    )
    day_ids = {r.id for r in day_res.routes}
    assert {"car_fuel", "carpool_blablacar", "car_direct"}.issubset(day_ids)
    rc_day = next(r for r in day_res.routes if r.id == "ridecheap_switch")
    rc_night = next(r for r in night_arr_res.routes if r.id == "ridecheap_switch")
    assert rc_night.cost.total_cost_inr > rc_day.cost.total_cost_inr
    bus_day = next(r for r in day_res.routes if r.id == "direct_lateral")
    assert bus_day.hops[0].duration_min > segs[0].effective_duration_min * 1.15


def test_no_fabricated_direct_train_for_mci_to_mugr() -> None:
    from data.live_hubs import ensure_open_datasets_loaded, find_real_trains_between, get_rail_hubs

    asyncio.run(ensure_open_datasets_loaded(timeout_s=15.0))
    r_hubs = get_rail_hubs(major_only=True)
    mci = next((h for h in r_hubs if h.code == "MCI"), None)
    mugr = next((h for h in r_hubs if h.code == "MUGR"), None)
    if mci is None or mugr is None:
        pytest.skip("DataMeet station index not loaded.")
    assert find_real_trains_between(mci.lat, mci.lon, mugr.lat, mugr.lon, "MCI", "MUGR") == []
    origin = StopNode(id="GDK", name="Godavarikhani", lat=18.7485, lon=79.5125, role="origin")
    dest = StopNode(id="MUGR_D", name="Manuguru", lat=17.9253, lon=80.799, role="destination")
    opts, _ = add_multimodal_options(
        OptimizeRequest(),
        origin,
        dest,
        dist_km(origin.lat, origin.lon, dest.lat, dest.lon),
        _base_weather(),
        datetime(2026, 12, 19, 20, 50, tzinfo=_IST),
        rail_hubs=r_hubs,
        metro_hubs=METRO_HUBS,
    )
    train_opts = [o for o in opts if o.primary_mode == "train"]
    assert all(o.data_authenticity == "Open Dataset Timetable" for o in train_opts)
    assert all("MCI → MUGR" not in o.name for o in train_opts)


def test_no_fabricated_coastal_ferry_for_unconnected_ports() -> None:
    bom = StopNode(id="O", name="Mumbai", lat=18.9539, lon=72.8469, role="origin")
    vtz = StopNode(id="D", name="Visakhapatnam", lat=17.6868, lon=83.2962, role="destination")
    opts, _ = add_multimodal_options(
        OptimizeRequest(),
        bom,
        vtz,
        dist_km(bom.lat, bom.lon, vtz.lat, vtz.lon),
        _base_weather(),
        datetime(2026, 12, 19, 10, 0, tzinfo=_IST),
        rail_hubs=RAIL_HUBS,
        metro_hubs=METRO_HUBS,
    )
    assert all(o.id != "coastal_ship" for o in opts)


def test_no_fabricated_flight_when_live_api_returns_empty() -> None:
    hyd = StopNode(id="O", name="Hyderabad", lat=17.385, lon=78.4867, role="origin")
    delh = StopNode(id="D", name="Delhi", lat=28.6139, lon=77.209, role="destination")
    opts, _ = add_multimodal_options(
        OptimizeRequest(),
        hyd,
        delh,
        dist_km(hyd.lat, hyd.lon, delh.lat, delh.lon),
        _base_weather(),
        datetime(2026, 12, 19, 10, 0, tzinfo=_IST),
        rail_hubs=RAIL_HUBS,
        metro_hubs=METRO_HUBS,
        live_flights={("HYD", "DEL"): []},
    )
    assert all(o.primary_mode != "airplane" for o in opts)


def test_rail_schedule_filters_non_halting_duronto_and_corrupt_pass() -> None:
    from data.live_hubs import ensure_open_datasets_loaded, find_real_trains_between

    asyncio.run(ensure_open_datasets_loaded(timeout_s=15.0))
    # RDM -> SC must not match non-stop #12214 DEE-YPR Duronto or #12430 Rajdhani
    rdm_trains = find_real_trains_between(18.7556, 79.4426, 17.4344, 78.5018, "RDM", "SC", limit=10)
    nums_rdm = {t.number for t in rdm_trains}
    assert "12214" not in nums_rdm
    if rdm_trains:
        assert all(12.0 <= t.distance_km / (t.duration_min / 60.0) <= 155.0 for t in rdm_trains)

    # SC -> BZA must include passing expresses alongside #12714 and exclude speed-corrupt trains
    bza_trains = find_real_trains_between(17.4344, 78.5018, 16.5186, 80.6199, "SC", "BZA", limit=10)
    assert len(bza_trains) >= 2
    assert all(t.number != "57325" for t in bza_trains)
    assert all(12.0 <= t.distance_km / (t.duration_min / 60.0) <= 155.0 for t in bza_trains)


def test_real_mmts_schedule_matches_sc_to_htcy() -> None:
    from data.live_hubs import ensure_open_datasets_loaded, find_real_mmts_between

    asyncio.run(ensure_open_datasets_loaded(timeout_s=15.0))
    mmts = find_real_mmts_between(
        "SC", "HTCY", depart_dt=datetime(2026, 12, 19, 8, 15, tzinfo=_IST)
    )
    if not mmts:
        pytest.skip("DataMeet schedule index not loaded.")
    assert mmts[0].number.startswith("47")
    assert 15.0 <= mmts[0].duration_min <= 45.0
    assert mmts[0].halt_verified is True


def test_hub_metro_combo_avoids_northbound_mgbs_detour_and_walk_charge() -> None:
    from engine.multimodal import build_city_hub_transfer_routes

    origin = StopNode(id="SC_O", name="Secunderabad", lat=17.4399, lon=78.5015, role="origin")
    dest = StopNode(id="VJA_D", name="Vijayawada", lat=16.5062, lon=80.6480, role="destination")
    opts, _ = build_city_hub_transfer_routes(
        OptimizeRequest(),
        origin,
        dest,
        dist_km(origin.lat, origin.lon, dest.lat, dest.lon),
        {},
        _base_weather(),
        datetime(2026, 12, 19, 19, 51, tzinfo=_IST),
        bus_hubs=BUS_HUBS,
        metro_hubs=METRO_HUBS,
    )
    combo = next((o for o in opts if o.id.startswith("hub_metro_")), None)
    if combo is not None:
        walk_hops = [h for h in combo.hops if h.distance_km < 1.2]
        assert all(h.mode == "walk" and h.fare_inr == 0.0 for h in walk_hops)


def test_mci_to_bdcr_renumbered_to_17034_and_no_12h_wait_clamp() -> None:
    from data.live_hubs import ensure_open_datasets_loaded, find_real_trains_between
    from engine.multimodal import _rail_wait_min, fmt_clock

    asyncio.run(ensure_open_datasets_loaded(timeout_s=15.0))
    trains = find_real_trains_between(18.8756, 79.4591, 17.5543, 80.6197, "MCI", "BDCR", limit=5)
    assert trains
    assert trains[0].number == "17034"
    assert trains[0].departure == "13:40"
    assert trains[0].arrival == "20:20"
    assert trains[0].duration_min == 400.0
    assert trains[0].train_type == "Exp"

    # Arriving at MCI at 22:50 -> waiting until 13:40 next day is 890 min (NOT clamped to 720m)
    arr_dt = datetime(2026, 12, 19, 22, 50, tzinfo=_IST)
    wait = _rail_wait_min("13:40", arr_dt)
    assert wait == 890.0
    assert "(+1d)" in fmt_clock(datetime(2026, 12, 19, 22, 19, tzinfo=_IST), 31 + 890 + 400)


def test_depart_window_populated_across_modes_and_anchored_for_train_17034() -> None:
    from data.live_hubs import ensure_open_datasets_loaded, get_rail_hubs

    asyncio.run(ensure_open_datasets_loaded(timeout_s=15.0))
    r_hubs = get_rail_hubs(major_only=True)
    origin = StopNode(id="GDK_O", name="Godavarikhani", lat=18.7485, lon=79.5125, role="origin")
    dest = StopNode(id="MUGR_D", name="Manuguru", lat=17.9253, lon=80.7990, role="destination")
    opts, _ = add_multimodal_options(
        OptimizeRequest(),
        origin,
        dest,
        dist_km(origin.lat, origin.lon, dest.lat, dest.lon),
        _base_weather(),
        datetime(2026, 12, 19, 22, 19, tzinfo=_IST),
        rail_hubs=r_hubs,
        metro_hubs=METRO_HUBS,
    )
    train_opt = next((o for o in opts if "17034" in o.name), None)
    assert train_opt is not None
    assert all(h.depart_window and h.arrive_window for h in train_opt.hops)
    rail_hop = next(h for h in train_opt.hops if h.mode == "train")
    assert rail_hop.depart_window == "01:39 PM – 01:40 PM (+1d)"
    assert "(+1d)" in rail_hop.arrive_window

    # Static GTFS corridor hops (bus & ridecheap) also expose depart_window
    graph = load_corridor_graph()
    cfg = _make_settings()
    segs = [
        SegmentState(
            from_id=e.from_id,
            to_id=e.to_id,
            distance_km=e.distance_km,
            base_duration_min=e.base_duration_min,
            traffic_delay_min=0.0,
            effective_duration_min=e.base_duration_min,
            source="baseline_fallback",
        )
        for e in graph.edges.values()
    ]
    res = optimize_corridor(
        OptimizeRequest(origin_id="GDK", destination_id="GDM"),
        graph,
        segs,
        _base_weather(),
        cfg,
    )
    for rt in res.routes:
        assert all(h.depart_window and h.arrive_window for h in rt.hops)
