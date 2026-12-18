"""Pydantic domain schemas for Fast Route optimization, RideCheap, and switch decisions."""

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


class SegmentState(BaseModel):
    """Live or simulated travel-time and delay snapshot for a road/transit leg."""

    from_id: str
    to_id: str
    distance_km: float
    base_duration_min: float
    traffic_delay_min: float = 0.0
    effective_duration_min: float
    source: Literal["tomtom_live", "simulated", "baseline_fallback"] = "baseline_fallback"


class WeatherSnapshot(BaseModel):
    """Visibility and winter-fog metrics from Open-Meteo or simulation."""

    temperature_c: float
    relative_humidity_pct: float
    dew_point_c: float
    wind_speed_kmh: float
    visibility_m: float
    fog_risk: Literal["clear", "haze", "moderate_fog", "dense_fog"]
    source: Literal["open_meteo", "simulated", "baseline_fallback"] = "baseline_fallback"


class CostItem(BaseModel):
    """Single fare component inside a route's cost breakdown."""

    label: str
    amount_inr: float
    mode: str
    mahalakshmi_waived: bool = False


class CostBreakdown(BaseModel):
    """Sunk-cost-aware fare accounting and marginal time-value metrics."""

    trunk_sunk_inr: float
    extra_cost_inr: float
    total_cost_inr: float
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


class RouteOption(BaseModel):
    """Complete Pareto-evaluable end-to-end itinerary."""

    id: str
    name: str
    strategy: Literal["usual_trunk", "direct_lateral", "split_lateral", "ridecheap_switch"]
    badge: Literal["Cheapest", "Smart Value", "Fastest", "Baseline"] | None = None
    stops: list[str]
    polyline: list[tuple[float, float]]
    expected_duration_min: float
    meat_min: float
    minutes_saved_vs_baseline: float
    catch_probability: float = Field(ge=0.0, le=1.0)
    cost: CostBreakdown
    ridecheap_quote: RideCheapQuote | None = None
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


class OptimizeRequest(BaseModel):
    """User journey parameters and optional disruption simulation controls."""

    origin_id: str = "GDK"
    destination_id: str = "GDM"
    trunk_ticket_paid: float = Field(default=430.0, ge=0.0, le=5000.0)
    mahalakshmi_eligible: bool = False
    max_extra_budget: float = Field(default=250.0, ge=0.0, le=5000.0)
    luggage_mode: bool = False
    night_safety: bool = False
    simulated_fog_level: Literal["none", "moderate", "dense"] = "none"
    simulated_traffic_delay_min: float = Field(default=0.0, ge=0.0, le=180.0)


class RideCheapRequest(BaseModel):
    """Direct quote request between a transfer stop and destination."""

    pickup_id: str = "ALWL"
    destination_id: str = "GDM"
    simulated_traffic_delay_min: float = Field(default=0.0, ge=0.0, le=180.0)
    luggage_mode: bool = False
    night_safety: bool = False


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


class RideCheapResponse(BaseModel):
    """Sorted RideCheap options for the comparator drawer."""

    pickup: StopNode
    destination: StopNode
    distance_km: float
    estimated_duration_min: float
    quotes: list[RideCheapQuote]
    cheapest_quote: RideCheapQuote


class HealthResponse(BaseModel):
    """Service health and data-source metadata."""

    status: Literal["ok"]
    service: str
    corridor_nodes: int
    tomtom_configured: bool
    s3_configured: bool
    ddb_configured: bool
