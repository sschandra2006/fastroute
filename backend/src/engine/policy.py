"""Anti-flapping hysteresis gate and stranded-passenger safety guard."""

from __future__ import annotations

from config import Settings
from models import RideCheapQuote, RouteOption, SwitchDecision


def evaluate_switch_policy(
    baseline: RouteOption,
    alternatives: list[RouteOption],
    ridecheap_options: list[RideCheapQuote],
    max_extra_budget: float,
    settings: Settings,
) -> SwitchDecision:
    """Decide whether to recommend an early switch using hysteresis and budget guards."""
    affordable = [
        opt for opt in alternatives if opt.cost.extra_cost_inr <= max_extra_budget
    ]
    if not affordable:
        return SwitchDecision(
            should_switch=False,
            headline="Stay on Trunk Bus — Alternatives exceed extra budget",
            reason=(
                f"No switch option fits within your ₹{int(round(max_extra_budget))} "
                "extra budget cap."
            ),
            net_minutes_saved=0.0,
            catch_probability=baseline.catch_probability,
        )

    # Prefer highest net minutes saved with reliable catch probability or RideCheap backup.
    affordable.sort(
        key=lambda o: (
            o.minutes_saved_vs_baseline,
            o.catch_probability,
            -o.cost.total_cost_inr,
        ),
        reverse=True,
    )
    best = affordable[0]

    cheapest_backup = ridecheap_options[0] if ridecheap_options else None
    has_budget_backup = (
        cheapest_backup is not None
        and cheapest_backup.estimated_fare_inr <= max_extra_budget
    )
    passes_reliability = (
        best.catch_probability >= settings.hysteresis_min_catch_prob or has_budget_backup
    )
    passes_savings = best.minutes_saved_vs_baseline >= settings.hysteresis_min_savings_min

    if not passes_savings:
        min_savings = int(round(settings.hysteresis_min_savings_min))
        return SwitchDecision(
            should_switch=False,
            recommended_stop_id=None,
            recommended_stop_name=None,
            headline=f"Stay on Trunk Bus — Savings below {min_savings} min threshold",
            reason=(
                f"Best alternative ({best.name}) only saves "
                f"{best.minutes_saved_vs_baseline:.0f} min; hysteresis gate suppresses "
                f"switches under {min_savings} min."
            ),
            net_minutes_saved=max(0.0, best.minutes_saved_vs_baseline),
            catch_probability=best.catch_probability,
            cost_per_minute_saved=best.cost.cost_per_minute_saved,
            recommended_option_id=baseline.id,
        )

    if not passes_reliability:
        min_prob_pct = f"{settings.hysteresis_min_catch_prob:.0%}"
        return SwitchDecision(
            should_switch=False,
            recommended_stop_id=None,
            recommended_stop_name=None,
            headline="Stay on Trunk Bus — Stranded-passenger guard triggered",
            reason=(
                f"Onward bus survival P(catch)={best.catch_probability:.0%} is below "
                f"{min_prob_pct} and no RideCheap backup fits your budget."
            ),
            net_minutes_saved=best.minutes_saved_vs_baseline,
            catch_probability=best.catch_probability,
            cost_per_minute_saved=best.cost.cost_per_minute_saved,
            recommended_option_id=baseline.id,
        )

    drop_id = best.drop_stop_id or (best.stops[1] if len(best.stops) > 2 else best.stops[0])
    drop_name = best.drop_stop_name or drop_id
    short_drop = drop_name.split(" (")[0].split(" X ")[0].split(" Bus")[0]
    is_inbound_regional = baseline.stops[0] in {"GDK", "SHMP"} and baseline.stops[-1] not in {
        "GDK",
        "SHMP",
    }
    if drop_id != baseline.stops[0] and is_inbound_regional:
        action_headline = f"Alight at {short_drop} → Save {best.minutes_saved_vs_baseline:.0f} min"
    else:
        action_headline = (
            f"Take {best.name} → Save {best.minutes_saved_vs_baseline:.0f} min"
        )

    return SwitchDecision(
        should_switch=True,
        recommended_stop_id=drop_id,
        recommended_stop_name=drop_name,
        headline=action_headline,
        reason=(
            f"Switch via {best.name} improves arrival over {baseline.name} "
            f"(P(catch)={best.catch_probability:.0%}, ₹{best.cost.total_cost_inr:.0f} total)."
        ),
        net_minutes_saved=best.minutes_saved_vs_baseline,
        catch_probability=best.catch_probability,
        cost_per_minute_saved=best.cost.cost_per_minute_saved,
        recommended_option_id=best.id,
        fallback_ridecheap=cheapest_backup if has_budget_backup else None,
    )
