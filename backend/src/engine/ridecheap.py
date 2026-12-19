"""RideCheap regional tariff comparator, grouped vehicle ranges, and deep-link generator."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import ceil, floor
from typing import Literal
from urllib.parse import quote
from zoneinfo import ZoneInfo

from models import RideAppLink, RideCategoryGroup, RideCheapQuote, StopNode, WeatherSnapshot

_IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class _TariffModel:
    provider: str
    vehicle_type: Literal["bike_taxi", "auto", "cab"]
    base_fare: float
    per_km: float
    per_min: float
    min_fare: float
    pricing_label: Literal["Traffic-Adjusted Tariff Estimate", "ONDC Hook Ready"]
    scheme: str
    speed_factor: float


_CATEGORY_META: dict[Literal["bike_taxi", "auto", "cab"], str] = {
    "bike_taxi": "Bike Taxi",
    "auto": "Auto Rickshaw",
    "cab": "Economy Cab",
}

_TARIFF_MODELS: tuple[_TariffModel, ...] = (
    _TariffModel(
        provider="Rapido Bike",
        vehicle_type="bike_taxi",
        base_fare=20.0,
        per_km=5.5,
        per_min=0.7,
        min_fare=35.0,
        pricing_label="Traffic-Adjusted Tariff Estimate",
        scheme="rapido",
        speed_factor=0.88,
    ),
    _TariffModel(
        provider="Uber Moto",
        vehicle_type="bike_taxi",
        base_fare=22.0,
        per_km=5.8,
        per_min=0.75,
        min_fare=39.0,
        pricing_label="Traffic-Adjusted Tariff Estimate",
        scheme="uber",
        speed_factor=0.90,
    ),
    _TariffModel(
        provider="Ola Bike",
        vehicle_type="bike_taxi",
        base_fare=21.0,
        per_km=5.7,
        per_min=0.72,
        min_fare=37.0,
        pricing_label="Traffic-Adjusted Tariff Estimate",
        scheme="olacabs",
        speed_factor=0.90,
    ),
    _TariffModel(
        provider="Namma Yatri Auto",
        vehicle_type="auto",
        base_fare=30.0,
        per_km=11.0,
        per_min=1.0,
        min_fare=45.0,
        pricing_label="ONDC Hook Ready",
        scheme="nammayatri",
        speed_factor=0.95,
    ),
    _TariffModel(
        provider="Ola Auto",
        vehicle_type="auto",
        base_fare=32.0,
        per_km=11.5,
        per_min=1.1,
        min_fare=50.0,
        pricing_label="Traffic-Adjusted Tariff Estimate",
        scheme="olacabs",
        speed_factor=0.96,
    ),
    _TariffModel(
        provider="Uber Auto",
        vehicle_type="auto",
        base_fare=33.0,
        per_km=11.8,
        per_min=1.15,
        min_fare=50.0,
        pricing_label="Traffic-Adjusted Tariff Estimate",
        scheme="uber",
        speed_factor=0.96,
    ),
    _TariffModel(
        provider="Uber Go",
        vehicle_type="cab",
        base_fare=55.0,
        per_km=14.5,
        per_min=1.6,
        min_fare=95.0,
        pricing_label="Traffic-Adjusted Tariff Estimate",
        scheme="uber",
        speed_factor=1.0,
    ),
    _TariffModel(
        provider="Ola Mini",
        vehicle_type="cab",
        base_fare=58.0,
        per_km=14.8,
        per_min=1.65,
        min_fare=99.0,
        pricing_label="Traffic-Adjusted Tariff Estimate",
        scheme="olacabs",
        speed_factor=1.0,
    ),
)


def _build_deep_link(scheme: str, pickup: StopNode, destination: StopNode) -> str:
    """Build universal HTTPS booking URLs that work on desktop browsers and launch mobile apps."""
    p_name = quote(pickup.name, safe="")
    d_name = quote(destination.name, safe="")
    if scheme == "uber":
        return (
            f"https://m.uber.com/ul/?action=setPickup"
            f"&pickup[latitude]={pickup.lat}&pickup[longitude]={pickup.lon}"
            f"&pickup[nickname]={p_name}&pickup[formatted_address]={p_name}"
            f"&dropoff[latitude]={destination.lat}&dropoff[longitude]={destination.lon}"
            f"&dropoff[nickname]={d_name}&dropoff[formatted_address]={d_name}"
        )
    if scheme == "olacabs":
        return (
            f"https://book.olacabs.com/?lat={pickup.lat}&lng={pickup.lon}"
            f"&drop_lat={destination.lat}&drop_lng={destination.lon}"
            f"&address={p_name}&drop_address={d_name}"
        )
    if scheme == "nammayatri":
        return (
            f"https://www.nammayatri.in/?srcLat={pickup.lat}&srcLon={pickup.lon}"
            f"&dstLat={destination.lat}&dstLon={destination.lon}"
            f"&srcName={p_name}&dstName={d_name}"
        )
    return (
        f"https://www.rapido.bike/?pickup_lat={pickup.lat}&pickup_lng={pickup.lon}"
        f"&drop_lat={destination.lat}&drop_lng={destination.lon}"
        f"&pickup_name={p_name}&drop_name={d_name}"
    )


def _weather_terrain_multipliers(
    vehicle_type: Literal["bike_taxi", "auto", "cab"],
    weather: WeatherSnapshot | None,
) -> tuple[float, float]:
    """Return (duration_multiplier, fare_surge_multiplier) from live weather & terrain."""
    if weather is None:
        return 1.0, 1.0

    dur_mult = 1.0
    surge_mult = 1.0
    rain = weather.precipitation_mm
    if rain >= 8.0:
        dur_mult += 0.25 if vehicle_type == "bike_taxi" else 0.16
        surge_mult += 0.20 if vehicle_type == "cab" else 0.14
    elif rain >= 1.0:
        dur_mult += 0.15 if vehicle_type == "bike_taxi" else 0.09
        surge_mult += 0.12 if vehicle_type == "cab" else 0.08

    if weather.visibility_m < 400:
        dur_mult += 0.18
    elif weather.visibility_m < 1200:
        dur_mult += 0.09

    if weather.terrain_grade_pct >= 2.5 or weather.elevation_gain_m >= 180.0:
        dur_mult += 0.08 if vehicle_type != "cab" else 0.05

    return dur_mult, surge_mult


def _time_of_day_surge(depart_dt: datetime | None) -> float:
    """Apply realistic peak-hour (8:30-10:30, 17:30-20:30) and late-night surge."""
    if depart_dt is None:
        return 1.0
    local_dt = depart_dt.astimezone(_IST) if depart_dt.tzinfo else depart_dt.replace(tzinfo=_IST)
    hm = local_dt.hour * 60 + local_dt.minute
    if local_dt.hour >= 23 or local_dt.hour < 5:
        return 1.22
    if local_dt.weekday() < 5 and ((510 <= hm <= 630) or (1050 <= hm <= 1230)):
        return 1.12
    return 1.0


def estimate_ridecheap_quotes(
    pickup: StopNode,
    destination: StopNode,
    distance_km: float,
    traffic_duration_min: float,
    luggage_mode: bool = False,
    night_safety: bool = False,
    weather: WeatherSnapshot | None = None,
    toll_inr: float = 0.0,
    depart_dt: datetime | None = None,
) -> list[RideCheapQuote]:
    """Generate transparent weather-, terrain-, toll-, and time-adjusted quotes."""
    tod_surge = _time_of_day_surge(depart_dt)
    quotes: list[RideCheapQuote] = []
    for model in _TARIFF_MODELS:
        is_bike = model.vehicle_type == "bike_taxi"
        luggage_friendly = not is_bike
        night_safe = not is_bike
        if (luggage_mode and not luggage_friendly) or (night_safety and not night_safe):
            continue

        env_dur_mult, env_surge_mult = _weather_terrain_multipliers(model.vehicle_type, weather)
        est_duration = round(
            max(6.0, traffic_duration_min * model.speed_factor * env_dur_mult), 1
        )
        toll_add = toll_inr if (toll_inr > 0 and model.vehicle_type == "cab") else 0.0
        raw_fare = (
            (model.base_fare + (distance_km * model.per_km) + (est_duration * model.per_min))
            * env_surge_mult
            * tod_surge
        ) + toll_add
        est_fare = round(max(model.min_fare, raw_fare))
        low_band = round(max(model.min_fare, est_fare * 0.9))
        high_band = round(est_fare * 1.15)

        quotes.append(
            RideCheapQuote(
                provider=model.provider,
                vehicle_type=model.vehicle_type,
                estimated_fare_inr=float(est_fare),
                fare_band_inr=(float(low_band), float(high_band)),
                estimated_duration_min=est_duration,
                distance_km=round(distance_km, 2),
                pricing_label=model.pricing_label,
                deep_link_uri=_build_deep_link(model.scheme, pickup, destination),
                is_cheapest=False,
                night_safe=night_safe,
                luggage_friendly=luggage_friendly,
            )
        )

    quotes.sort(key=lambda q: (q.estimated_fare_inr, q.estimated_duration_min))
    if quotes:
        quotes[0] = quotes[0].model_copy(update={"is_cheapest": True})
    return quotes


def group_ridecheap_by_category(quotes: list[RideCheapQuote]) -> list[RideCategoryGroup]:
    """Collapse individual provider rows into 3 non-repetitive vehicle categories with ranges."""
    by_type: dict[Literal["bike_taxi", "auto", "cab"], list[RideCheapQuote]] = {}
    for item in quotes:
        by_type.setdefault(item.vehicle_type, []).append(item)

    groups: list[RideCategoryGroup] = []
    for v_type, items in by_type.items():
        items.sort(key=lambda q: q.estimated_fare_inr)
        low_fare = min(q.fare_band_inr[0] for q in items)
        high_fare = max(q.fare_band_inr[1] for q in items)
        min_dur = max(5, floor(min(q.estimated_duration_min for q in items) * 0.9))
        max_dur = max(min_dur + 3, ceil(max(q.estimated_duration_min for q in items) * 1.15))
        links = [
            RideAppLink(
                provider=q.provider,
                estimated_fare_inr=q.estimated_fare_inr,
                pricing_label=q.pricing_label,
                deep_link_uri=q.deep_link_uri,
            )
            for q in items
        ]
        groups.append(
            RideCategoryGroup(
                vehicle_type=v_type,
                category_name=_CATEGORY_META[v_type],
                providers=[q.provider for q in items],
                fare_range_inr=(float(low_fare), float(high_fare)),
                duration_range_min=(min_dur, max_dur),
                distance_km=items[0].distance_km,
                is_cheapest=False,
                night_safe=all(q.night_safe for q in items),
                luggage_friendly=all(q.luggage_friendly for q in items),
                provider_links=links,
            )
        )

    groups.sort(key=lambda g: (g.fare_range_inr[0], g.duration_range_min[0]))
    if groups:
        groups[0] = groups[0].model_copy(update={"is_cheapest": True})
    return groups
