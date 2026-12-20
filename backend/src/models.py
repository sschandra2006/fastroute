"""Pydantic domain schemas for Fast Route optimization, RideCheap, and place search."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class StopNode(BaseModel):
    """A transit stop or transfer junction in the corridor graph."""

    id: str
    name: str
    lat: float
    lon: float
    role: Literal["origin", "trunk_stop", "transfer_hub", "destination"]
    modes: list[str] = Field(default_factory=list)


class PlacePoint(BaseModel):
    """Arbitrary user-selected origin or destination place with coordinates."""

    id: str = Field(default="CUSTOM", max_length=64)
    name: str = Field(max_length=120)
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    address: str = Field(default="", max_length=256)


class PlaceSearchResponse(BaseModel):
    """Autocomplete / place search results for From & To inputs."""

    query: str
    provider: str
    results: list[PlacePoint]


class SegmentState(BaseModel):
    """Live travel-time and delay snapshot for a road/transit leg."""

    from_id: str
    to_id: str
    distance_km: float
    base_duration_min: float
    traffic_delay_min: float = 0.0
    effective_duration_min: float
    geometry: list[tuple[float, float]] = Field(default_factory=list)
    source: Literal[
        "google_routes_live",
        "aws_location_routes",
        "tomtom_live",
        "osrm_road_live",
        "baseline_fallback",
    ] = "baseline_fallback"


class WeatherSnapshot(BaseModel):
    """Live weather, air quality, and terrain metrics from Google & Open-Meteo APIs."""

    temperature_c: float
    relative_humidity_pct: float
    dew_point_c: float
    wind_speed_kmh: float
    visibility_m: float
    fog_risk: Literal["clear", "haze", "moderate_fog", "dense_fog"]
    precipitation_mm: float = 0.0
    condition: str = "Clear"
    aqi: int | None = None
    elevation_origin_m: float | None = None
    elevation_dest_m: float | None = None
    elevation_gain_m: float = 0.0
    terrain_grade_pct: float = 0.0
    air_quality_source: str | None = None
    elevation_source: str | None = None
    source: Literal["google_weather", "open_meteo", "baseline_fallback"] = "baseline_fallback"


class CostItem(BaseModel):
    """Single fare component inside a route's cost breakdown."""

    label: str
    amount_inr: float
    mode: str
    mahalakshmi_waived: bool = False


class CostBreakdown(BaseModel):
    """Sunk-cost-aware fare accounting with stage-slab cost range."""

    trunk_sunk_inr: float
    extra_cost_inr: float
    total_cost_inr: float
    cost_range_inr: tuple[float, float] = (0.0, 0.0)
    formula: str
    items: list[CostItem]
    cost_per_minute_saved: float | None = None


class RideCheapQuote(BaseModel):
    """Transparent tariff-adjusted ride-hailing quote with deep-link handoff."""

    provider: str
    vehicle_type: Literal["bike_taxi", "auto", "cab"]
    estimated_fare_inr: float
    fare_band_inr: tuple[float, float]
    estimated_duration_min: float
    distance_km: float
    pricing_label: Literal["Traffic-Adjusted Tariff Estimate", "ONDC Hook Ready"]
    deep_link_uri: str
    is_cheapest: bool = False
    night_safe: bool = True
    luggage_friendly: bool = True


class RideAppLink(BaseModel):
    """Individual provider fare & deep link nested inside a grouped vehicle category."""

    provider: str
    estimated_fare_inr: float
    pricing_label: Literal["Traffic-Adjusted Tariff Estimate", "ONDC Hook Ready"]
    deep_link_uri: str


class RideCategoryGroup(BaseModel):
    """Non-repetitive grouped ride-hailing range across Rapido, Uber, Ola, and Namma Yatri."""

    vehicle_type: Literal["bike_taxi", "auto", "cab"]
    category_name: str
    providers: list[str]
    fare_range_inr: tuple[float, float]
    duration_range_min: tuple[int, int]
    distance_km: float
    is_cheapest: bool = False
    night_safe: bool = True
    luggage_friendly: bool = True
    provider_links: list[RideAppLink]


class RouteHop(BaseModel):
    """Detailed timing range, traffic, road geometry, and fare breakdown for a single leg."""

    step_number: int
    from_code: str = "A"
    to_code: str = "B"
    from_id: str
    from_name: str
    to_id: str
    to_name: str
    mode: str
    bus_or_service: str
    distance_km: float
    duration_min: float
    duration_range_min: tuple[int, int] = (0, 0)
    traffic_delay_min: float
    traffic_status: Literal["clear", "moderate", "heavy"]
    wait_min: float
    depart_offset_min: float
    arrive_offset_min: float
    depart_time: str
    depart_window: str = ""
    arrive_time: str
    arrive_window: str = ""
    fare_inr: float
    mahalakshmi_waived: bool = False
    geometry: list[tuple[float, float]] = Field(default_factory=list)
    instructions: list[str] = Field(default_factory=list)


class RouteOption(BaseModel):
    """Complete Pareto-evaluable end-to-end itinerary with time and cost ranges."""

    id: str
    name: str
    primary_mode: Literal[
        "bus", "ridecheap", "metro", "mmts", "train", "airplane", "ship", "car"
    ] = "bus"
    strategy: Literal[
        "usual_trunk",
        "direct_lateral",
        "split_lateral",
        "ridecheap_switch",
        "metro_rail",
        "mmts_rail",
        "train",
        "airplane",
        "ship",
    ]
    badge: Literal["Cheapest", "Smart Value", "Fastest", "Baseline"] | None = None
    stops: list[str]
    polyline: list[tuple[float, float]]
    expected_duration_min: float
    duration_range_min: tuple[int, int] = (0, 0)
    meat_min: float
    minutes_saved_vs_baseline: float
    catch_probability: float = Field(ge=0.0, le=1.0)
    cost: CostBreakdown
    hops: list[RouteHop] = Field(default_factory=list)
    ridecheap_quote: RideCheapQuote | None = None
    drop_stop_id: str | None = None
    drop_stop_name: str | None = None
    drop_ridecheap: RideCheapQuote | None = None
    drop_ridecheap_options: list[RideCheapQuote] = Field(default_factory=list)
    drop_ridecheap_groups: list[RideCategoryGroup] = Field(default_factory=list)
    data_authenticity: Literal[
        "Verified GTFS",
        "Live Transit API",
        "Live Airline API",
        "Open Dataset Timetable",
        "Live Road + Tariff",
        "Hub-Anchored Estimate",
    ] = "Hub-Anchored Estimate"
    notes: str


class SwitchDecision(BaseModel):
    """Hysteresis-gated recommendation on whether to alight early and switch."""

    should_switch: bool
    recommended_stop_id: str | None = None
    recommended_stop_name: str | None = None
    headline: str
    reason: str
    net_minutes_saved: float
    catch_probability: float = Field(ge=0.0, le=1.0)
    cost_per_minute_saved: float | None = None
    recommended_option_id: str | None = None
    fallback_ridecheap: RideCheapQuote | None = None


class PlaceReverseResponse(BaseModel):
    """Reverse-geocoded live GPS coordinates resolved via AWS/Google/OSM."""

    provider: str
    place: PlacePoint


class OptimizeRequest(BaseModel):
    """User journey parameters supporting arbitrary custom places and benchmark stop IDs."""

    origin_id: str | None = None
    destination_id: str | None = None
    origin_place: PlacePoint | None = None
    destination_place: PlacePoint | None = None
    trunk_ticket_paid: float = Field(default=430.0, ge=0.0, le=5000.0)
    mahalakshmi_eligible: bool = False
    max_extra_budget: float = Field(default=250.0, ge=0.0, le=5000.0)
    luggage_mode: bool = False
    night_safety: bool = False
    departure_time: str | None = Field(default=None, max_length=64)


class RideCheapRequest(BaseModel):
    """Direct quote request between a transfer stop and destination."""

    pickup_id: str | None = None
    destination_id: str | None = None
    luggage_mode: bool = False
    night_safety: bool = False
    departure_time: str | None = Field(default=None, max_length=64)


class OptimizeResponse(BaseModel):
    """Full optimization response returned by POST /optimize and /journey/evaluate."""

    origin: StopNode
    destination: StopNode
    stops: list[StopNode]
    segments: list[SegmentState]
    weather: WeatherSnapshot
    routes: list[RouteOption]
    switch_decision: SwitchDecision
    ridecheap_options: list[RideCheapQuote]
    ridecheap_groups: list[RideCategoryGroup] = Field(default_factory=list)
    data_sources: list[str] = Field(default_factory=list)
    realtime_note: str = ""


class RideCheapResponse(BaseModel):
    """Sorted RideCheap options and grouped vehicle ranges for the comparator drawer."""

    pickup: StopNode
    destination: StopNode
    distance_km: float
    estimated_duration_min: float
    quotes: list[RideCheapQuote]
    groups: list[RideCategoryGroup] = Field(default_factory=list)
    cheapest_quote: RideCheapQuote


class NearestStopCandidate(BaseModel):
    """Distance and travel estimate from device GPS coordinates to a transit stop."""

    stop: StopNode
    straight_km: float
    road_km: float
    eta_range_min: tuple[int, int]


class NearestStopsResponse(BaseModel):
    """Nearest transit stops computed from the user's device GPS coordinates."""

    user_lat: float
    user_lon: float
    nearest_stop: NearestStopCandidate
    stops_ranked: list[NearestStopCandidate]


class HealthResponse(BaseModel):
    """Service health and data-source metadata."""

    status: Literal["ok"]
    service: str
    corridor_nodes: int
    google_maps_configured: bool
    tomtom_configured: bool
    s3_configured: bool
    ddb_configured: bool
    aws_location_configured: bool = False
    bedrock_configured: bool = False
    cloudwatch_configured: bool = False
    sns_configured: bool = False
    aws_services_active: list[str] = Field(default_factory=list)
