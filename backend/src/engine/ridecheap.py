"""RideCheap regional tariff comparator and mobile deep-link generator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote

from models import RideCheapQuote, StopNode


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
    p_name = quote(pickup.name, safe="")
    d_name = quote(destination.name, safe="")
    if scheme == "uber":
        return (
            f"uber://?action=setPickup"
            f"&pickup[latitude]={pickup.lat}&pickup[longitude]={pickup.lon}"
            f"&pickup[nickname]={p_name}"
            f"&dropoff[latitude]={destination.lat}&dropoff[longitude]={destination.lon}"
            f"&dropoff[nickname]={d_name}"
        )
    if scheme == "olacabs":
        return (
            f"olacabs://app/launch?lat={pickup.lat}&lng={pickup.lon}"
            f"&drop_lat={destination.lat}&drop_lng={destination.lon}"
            f"&pickup_name={p_name}&drop_name={d_name}"
        )
    if scheme == "nammayatri":
        return (
            f"nammayatri://open?srcLat={pickup.lat}&srcLon={pickup.lon}"
            f"&dstLat={destination.lat}&dstLon={destination.lon}"
            f"&srcName={p_name}&dstName={d_name}"
        )
    return (
        f"rapido://book?pickup_lat={pickup.lat}&pickup_lng={pickup.lon}"
        f"&drop_lat={destination.lat}&drop_lng={destination.lon}"
        f"&pickup_name={p_name}&drop_name={d_name}"
    )


def estimate_ridecheap_quotes(
    pickup: StopNode,
    destination: StopNode,
    distance_km: float,
    traffic_duration_min: float,
    luggage_mode: bool = False,
    night_safety: bool = False,
) -> list[RideCheapQuote]:
    """Generate transparent tariff-adjusted quotes sorted cheapest-first."""
    quotes: list[RideCheapQuote] = []
    for model in _TARIFF_MODELS:
        is_bike = model.vehicle_type == "bike_taxi"
        luggage_friendly = not is_bike
        night_safe = not is_bike
        if (luggage_mode and not luggage_friendly) or (night_safety and not night_safe):
            continue

        est_duration = round(max(6.0, traffic_duration_min * model.speed_factor), 1)
        raw_fare = model.base_fare + (distance_km * model.per_km) + (est_duration * model.per_min)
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
