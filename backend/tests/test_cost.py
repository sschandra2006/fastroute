"""Unit tests for sunk-cost accounting, TGSRTC slabs, and Mahalakshmi pass logic."""

from __future__ import annotations

from engine.cost import attach_cost_per_minute, build_cost_breakdown


def test_cost_formulas_benchmark() -> None:
    usual = build_cost_breakdown(430.0, [("SEC -> GDM", 50.0, "metro_express")], False)
    direct = build_cost_breakdown(430.0, [("ALWL -> GDM", 40.0, "metro_express")], False)
    split = build_cost_breakdown(
        430.0,
        [("ALWL -> SUCH", 20.0, "ordinary"), ("SUCH -> GDM", 40.0, "metro_express")],
        False,
    )

    assert usual.total_cost_inr == 480.0
    assert usual.cost_range_inr == (475.0, 485.0)
    assert usual.formula == "430 + 50"

    assert direct.total_cost_inr == 470.0
    assert direct.cost_range_inr == (465.0, 475.0)
    assert direct.formula == "430 + 40"

    assert split.total_cost_inr == 490.0
    assert split.formula == "430 + 20 + 40"


def test_mahalakshmi_zero_fare_waiver() -> None:
    waived = build_cost_breakdown(
        430.0,
        [("ALWL -> SUCH", 20.0, "ordinary"), ("SUCH -> GDM", 40.0, "metro_express")],
        mahalakshmi_eligible=True,
    )
    assert waived.extra_cost_inr == 0.0
    assert waived.total_cost_inr == 430.0
    assert waived.formula == "430 + 0 + 0"
    assert all(item.mahalakshmi_waived for item in waived.items[1:])


def test_cost_per_minute_saved() -> None:
    rc = build_cost_breakdown(430.0, [("Rapido Bike", 122.0, "bike_taxi")], False)
    with_rate = attach_cost_per_minute(rc, baseline_total_inr=480.0, minutes_saved=36.0)
    assert with_rate.cost_per_minute_saved == 2.0
