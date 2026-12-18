"""Sunk-cost accounting, TGSRTC/Metro/Rail/Air fare slabs, and Mahalakshmi rules."""

from __future__ import annotations

from models import CostBreakdown, CostItem

_MAHALAKSHMI_WAIVABLE_MODES = {"ordinary", "metro_express"}

# City bus stage slabs apply only to intra-urban TGSRTC city services.
_CITY_STAGE_SLABS: dict[str, tuple[float, float]] = {
    "ordinary": (15.0, 50.0),
    "metro_express": (15.0, 60.0),
    "deluxe": (15.0, 70.0),
}


def clamp_tgsrtc_fare(raw_fare_inr: float, service_type: str) -> float:
    """Clamp intra-city TGSRTC bus fares to stage-slab bounds; keep long-distance fares exact."""
    bounds = _CITY_STAGE_SLABS.get(service_type)
    if bounds is None:
        return round(raw_fare_inr, 2)
    low, high = bounds
    return round(min(max(raw_fare_inr, low), high), 2)


def build_cost_breakdown(
    trunk_ticket_paid: float,
    onward_legs: list[tuple[str, float, str]],
    mahalakshmi_eligible: bool,
    onward_bands: list[tuple[float, float]] | None = None,
) -> CostBreakdown:
    """Compute sunk-cost-aware total fare, slab range, and formula string."""
    items: list[CostItem] = []
    formula_parts: list[str] = []
    if trunk_ticket_paid > 0:
        items.append(
            CostItem(
                label="Regional Trunk Ticket (Sunk)",
                amount_inr=round(trunk_ticket_paid, 2),
                mode="trunk",
                mahalakshmi_waived=False,
            )
        )
        formula_parts.append(str(int(round(trunk_ticket_paid))))

    extra_cost = 0.0
    low_extra = 0.0
    high_extra = 0.0

    for idx, (label, raw_fare, mode) in enumerate(onward_legs):
        waived = mahalakshmi_eligible and mode in _MAHALAKSHMI_WAIVABLE_MODES
        effective_fare = 0.0 if waived else clamp_tgsrtc_fare(raw_fare, mode)
        extra_cost += effective_fare

        if waived:
            leg_low, leg_high = 0.0, 0.0
        elif onward_bands and idx < len(onward_bands):
            leg_low, leg_high = onward_bands[idx]
        elif mode == "trunk":
            spread = max(5.0, round(effective_fare * 0.12))
            leg_low = max(25.0, effective_fare - spread)
            leg_high = effective_fare + spread
        elif mode in _CITY_STAGE_SLABS:
            slab_min, slab_max = _CITY_STAGE_SLABS[mode]
            leg_low = max(slab_min, effective_fare - 5.0)
            leg_high = min(slab_max, effective_fare + 5.0)
        else:
            leg_low = round(effective_fare * 0.85)
            leg_high = round(effective_fare * 1.2)

        low_extra += leg_low
        high_extra += leg_high
        items.append(
            CostItem(
                label=label,
                amount_inr=round(effective_fare, 2),
                mode=mode,
                mahalakshmi_waived=waived,
            )
        )
        formula_parts.append(str(int(round(effective_fare))))

    if not formula_parts:
        formula_parts.append("0")

    total = round(trunk_ticket_paid + extra_cost, 2)
    return CostBreakdown(
        trunk_sunk_inr=round(trunk_ticket_paid, 2),
        extra_cost_inr=round(extra_cost, 2),
        total_cost_inr=total,
        cost_range_inr=(
            round(trunk_ticket_paid + low_extra, 2),
            round(trunk_ticket_paid + high_extra, 2),
        ),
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
