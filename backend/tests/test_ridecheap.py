"""Unit tests for RideCheap tariff sorting, filtering, and deep-link URIs."""

from __future__ import annotations

from engine.ridecheap import estimate_ridecheap_quotes, group_ridecheap_by_category
from models import StopNode


def _sample_stops() -> tuple[StopNode, StopNode]:
    alwl = StopNode(id="ALWL", name="Alwal", lat=17.5015, lon=78.5048, role="transfer_hub")
    gdm = StopNode(id="GDM", name="Gandimaisamma", lat=17.5476, lon=78.4041, role="destination")
    return alwl, gdm


def test_ridecheap_sorted_and_cheapest_badged() -> None:
    pickup, dest = _sample_stops()
    quotes = estimate_ridecheap_quotes(pickup, dest, distance_km=13.8, traffic_duration_min=31.0)

    assert len(quotes) == 8
    fares = [q.estimated_fare_inr for q in quotes]
    assert fares == sorted(fares)
    assert quotes[0].is_cheapest is True
    assert sum(1 for q in quotes if q.is_cheapest) == 1
    assert any(q.pricing_label == "ONDC Hook Ready" for q in quotes)


def test_ridecheap_deep_links_and_safety_filters() -> None:
    pickup, dest = _sample_stops()
    quotes = estimate_ridecheap_quotes(
        pickup,
        dest,
        distance_km=13.8,
        traffic_duration_min=31.0,
        luggage_mode=True,
        night_safety=True,
    )

    assert all(q.vehicle_type != "bike_taxi" for q in quotes)
    for quote in quotes:
        assert quote.deep_link_uri.startswith("https://")
        assert "17.5015" in quote.deep_link_uri
        assert "17.5476" in quote.deep_link_uri


def test_ridecheap_grouped_three_vehicle_categories_no_repetition() -> None:
    pickup, dest = _sample_stops()
    quotes = estimate_ridecheap_quotes(pickup, dest, distance_km=13.8, traffic_duration_min=31.0)
    groups = group_ridecheap_by_category(quotes)

    assert len(groups) == 3
    assert [g.vehicle_type for g in groups] == ["bike_taxi", "auto", "cab"]
    assert groups[0].is_cheapest is True
    assert groups[0].fare_range_inr[0] < groups[0].fare_range_inr[1]
    assert len(groups[0].provider_links) == 3  # Rapido Bike, Ola Bike, Uber Moto
    assert len(groups[1].provider_links) == 3  # Namma Yatri, Ola, Uber Auto
    assert len(groups[2].provider_links) == 2  # Uber Go, Ola Mini

    # Luggage mode omits bike_taxi category completely
    no_bike_quotes = estimate_ridecheap_quotes(
        pickup, dest, distance_km=13.8, traffic_duration_min=31.0, luggage_mode=True
    )
    no_bike_groups = group_ridecheap_by_category(no_bike_quotes)
    assert [g.vehicle_type for g in no_bike_groups] == ["auto", "cab"]
