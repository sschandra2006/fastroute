"""Sunk-cost accounting, TGSRTC stage slabs, and Mahalakshmi free-bus pass rules."""

from __future__ import annotations

from models import CostBreakdown, CostItem

_MAHALAKSHMI_WAIVABLE_MODES = {"ordinary", "metro_express"}

_STAGE_SLABS: dict[str, tuple[float, float]] = {
    "ordinary": (15.0, 50.0),
    "metro_express": (15.0, 60.0),
    "deluxe": (15.0, 70.0),
}


def clamp_tgsrtc_fare(raw_fare_inr: float, service_type: str) -> float:
    """Clamp a city bus leg fare to published TGSRTC stage-slab bounds."""
    bounds = _STAGE_SLABS.get(service_type)
    if bounds is None:
        return round(raw_fare_inr, 2)
    low, high = bounds
    return round(min(max(raw_fare_inr, low), high), 2)


def build_cost_breakdown(
    trunk_ticket_paid: float,
    onward_legs: list[tuple[str, float, str]],
    mahalakshmi_eligible: bool,
) -> CostBreakdown:
    """Compute sunk-cost-aware total fare and formula string for a route itinerary."""
    items: list[CostItem] = [
        CostItem(
            label="Regional Trunk Ticket (Sunk)",
            amount_inr=round(trunk_ticket_paid, 2),
            mode="trunk",
            mahalakshmi_waived=False,
        )
    ]
    extra_cost = 0.0
    formula_parts: list[str] = [str(int(round(trunk_ticket_paid)))]

    for label, raw_fare, mode in onward_legs:
        waived = mahalakshmi_eligible and mode in _MAHALAKSHMI_WAIVABLE_MODES
        effective_fare = 0.0 if waived else clamp_tgsrtc_fare(raw_fare, mode)
        extra_cost += effective_fare
        items.append(
            CostItem(
                label=label,
                amount_inr=round(effective_fare, 2),
                mode=mode,
                mahalakshmi_waived=waived,
            )
        )
        formula_parts.append(str(int(round(effective_fare))))

    total = round(trunk_ticket_paid + extra_cost, 2)
    return CostBreakdown(
        trunk_sunk_inr=round(trunk_ticket_paid, 2),
        extra_cost_inr=round(extra_cost, 2),
        total_cost_inr=total,
        formula=" + ".join(formula_parts),
        items=items,
        cost_per_minute_saved=None,
    )


def attach_cost_per_minute(
    cost: CostBreakdown,
    baseline_total_inr: float,
    minutes_saved: float,
) -> CostBreakdown:
    """Attach marginal rupees per minute saved compared with the baseline route."""
    if minutes_saved <= 0.0:
        return cost
    delta_inr = max(0.0, cost.total_cost_inr - baseline_total_inr)
    return cost.model_copy(
        update={"cost_per_minute_saved": round(delta_inr / minutes_saved, 2)}
    )
