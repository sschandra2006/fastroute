"""Time-dependent corridor & intermediate-switch optimizer."""

from __future__ import annotations

from config import Settings
from data.gtfs_loader import CorridorGraph
from engine.cost import attach_cost_per_minute, build_cost_breakdown
from engine.policy import evaluate_switch_policy
from engine.reliability import compute_catch_probability, compute_meat_min
from engine.ridecheap import estimate_ridecheap_quotes
from models import (
    OptimizeRequest,
    OptimizeResponse,
    RouteOption,
    SegmentState,
    WeatherSnapshot,
)


def _polyline_for(stops: list[str], graph: CorridorGraph) -> list[tuple[float, float]]:
    return [(graph.stops[sid].lat, graph.stops[sid].lon) for sid in stops if sid in graph.stops]


def _seg_map(segments: list[SegmentState]) -> dict[tuple[str, str], SegmentState]:
    return {(s.from_id, s.to_id): s for s in segments}


def _assign_badges(routes: list[RouteOption], max_extra_budget: float) -> list[RouteOption]:
    cheapest_id = min(routes, key=lambda r: (r.cost.total_cost_inr, r.meat_min)).id
    fastest_id = min(routes, key=lambda r: (r.meat_min, r.cost.total_cost_inr)).id

    smart_candidates = [
        r
        for r in routes
        if r.strategy != "usual_trunk"
        and r.cost.extra_cost_inr <= max_extra_budget
        and r.id not in {fastest_id}
    ]
    if not smart_candidates:
        smart_candidates = [r for r in routes if r.strategy != "usual_trunk"]

    smart_id: str | None = None
    if smart_candidates:
        smart_id = min(
            smart_candidates,
            key=lambda r: (
                r.cost.cost_per_minute_saved if r.cost.cost_per_minute_saved is not None else 999.0,
                r.meat_min,
            ),
        ).id

    badged: list[RouteOption] = []
    for r in routes:
        badge = r.badge
        if r.id == cheapest_id:
            badge = "Cheapest"
        elif r.id == fastest_id:
            badge = "Fastest"
        elif r.id == smart_id:
            badge = "Smart Value"
        elif r.strategy == "usual_trunk":
            badge = "Baseline"
        badged.append(r.model_copy(update={"badge": badge}))
    return badged


def optimize_corridor(
    req: OptimizeRequest,
    graph: CorridorGraph,
    segments: list[SegmentState],
    weather: WeatherSnapshot,
    settings: Settings,
) -> OptimizeResponse:
    """Evaluate baseline trunk and intermediate Alwal/Suchitra switch strategies."""
    segs = _seg_map(segments)
    alwl = graph.stops["ALWL"]
    gdm = graph.stops["GDM"]
    alwl_to_gdm = segs[("ALWL", "GDM")]

    # Compute RideCheap options from Alwal -> Gandimaisamma.
    ridecheap_options = estimate_ridecheap_quotes(
        pickup=alwl,
        destination=gdm,
        distance_km=alwl_to_gdm.distance_km,
        traffic_duration_min=alwl_to_gdm.effective_duration_min,
        luggage_mode=req.luggage_mode,
        night_safety=req.night_safety,
    )
    cheapest_ride = ridecheap_options[0]

    # Prefix legs if starting at GDK (or SHMP / ALWL).
    if req.origin_id == "ALWL":
        trunk_stops = ["ALWL"]
        trunk_legs: list[SegmentState] = []
    elif req.origin_id == "SHMP":
        trunk_stops = ["SHMP", "ALWL"]
        trunk_legs = [segs[("SHMP", "ALWL")]]
    else:
        trunk_stops = ["GDK", "SHMP", "ALWL"]
        trunk_legs = [segs[("GDK", "SHMP")], segs[("SHMP", "ALWL")]]

    # 1. Baseline: Usual Trunk via Secunderabad/JBS (430 + 50)
    usual_stops = [*trunk_stops, "SEC", "GDM"]
    usual_legs = [*trunk_legs, segs[("ALWL", "SEC")], segs[("SEC", "GDM")]]
    usual_dur = round(sum(s.effective_duration_min for s in usual_legs), 1)
    usual_p = compute_catch_probability("usual_trunk", usual_legs, weather, transfer_count=1)
    usual_meat = compute_meat_min(usual_dur, usual_p, transfer_count=1, strategy="usual_trunk")
    usual_cost = build_cost_breakdown(
        req.trunk_ticket_paid,
        [
            (
                "Secunderabad -> Gandimaisamma Bus",
                graph.edges[("SEC", "GDM")].fare_inr,
                "metro_express",
            )
        ],
        req.mahalakshmi_eligible,
    )
    baseline = RouteOption(
        id="usual_trunk",
        name="Usual Trunk via Secunderabad / JBS",
        strategy="usual_trunk",
        stops=usual_stops,
        polyline=_polyline_for(usual_stops, graph),
        expected_duration_min=usual_dur,
        meat_min=usual_meat,
        minutes_saved_vs_baseline=0.0,
        catch_probability=usual_p,
        cost=usual_cost,
        notes="Stays on trunk bus to JBS/Secunderabad, then catches onward city bus.",
    )

    # 2. Direct Lateral Switch at Alwal via 24S/273 (430 + 40)
    direct_stops = [*trunk_stops, "GDM"]
    direct_legs = [*trunk_legs, alwl_to_gdm]
    direct_dur = round(sum(s.effective_duration_min for s in direct_legs), 1)
    direct_p = compute_catch_probability(
        "direct_lateral", direct_legs, weather, transfer_count=1
    )
    direct_meat = compute_meat_min(
        direct_dur, direct_p, transfer_count=1, strategy="direct_lateral"
    )
    direct_saved = round(usual_meat - direct_meat, 1)
    direct_cost = attach_cost_per_minute(
        build_cost_breakdown(
            req.trunk_ticket_paid,
            [
                (
                    "Alwal -> Gandimaisamma (24S/273)",
                    graph.edges[("ALWL", "GDM")].fare_inr,
                    "metro_express",
                )
            ],
            req.mahalakshmi_eligible,
        ),
        usual_cost.total_cost_inr,
        direct_saved,
    )
    direct_opt = RouteOption(
        id="direct_lateral",
        name="Alwal Direct Lateral (24S / 273)",
        strategy="direct_lateral",
        stops=direct_stops,
        polyline=_polyline_for(direct_stops, graph),
        expected_duration_min=direct_dur,
        meat_min=direct_meat,
        minutes_saved_vs_baseline=direct_saved,
        catch_probability=direct_p,
        cost=direct_cost,
        notes="Alight at Alwal and board direct 24S/273 lateral bus bypassing Secunderabad.",
    )

    # 3. Split-Ticket Lateral via Suchitra (430 + 20 + 40)
    split_stops = [*trunk_stops, "SUCH", "GDM"]
    split_legs = [*trunk_legs, segs[("ALWL", "SUCH")], segs[("SUCH", "GDM")]]
    split_dur = round(sum(s.effective_duration_min for s in split_legs), 1)
    split_p = compute_catch_probability("split_lateral", split_legs, weather, transfer_count=2)
    split_meat = compute_meat_min(split_dur, split_p, transfer_count=2, strategy="split_lateral")
    split_saved = round(usual_meat - split_meat, 1)
    split_cost = attach_cost_per_minute(
        build_cost_breakdown(
            req.trunk_ticket_paid,
            [
                (
                    "Alwal -> Suchitra (Ordinary)",
                    graph.edges[("ALWL", "SUCH")].fare_inr,
                    "ordinary",
                ),
                (
                    "Suchitra -> Gandimaisamma (24S/273)",
                    graph.edges[("SUCH", "GDM")].fare_inr,
                    "metro_express",
                ),
            ],
            req.mahalakshmi_eligible,
        ),
        usual_cost.total_cost_inr,
        split_saved,
    )
    split_opt = RouteOption(
        id="split_lateral",
        name="Alwal -> Suchitra Split-Ticket",
        strategy="split_lateral",
        stops=split_stops,
        polyline=_polyline_for(split_stops, graph),
        expected_duration_min=split_dur,
        meat_min=split_meat,
        minutes_saved_vs_baseline=split_saved,
        catch_probability=split_p,
        cost=split_cost,
        notes="Two-hop lateral backup via Suchitra Junction if direct 24S headway lags.",
    )

    # 4. Alwal Switch + RideCheap On-Demand
    rc_dur = round(
        sum(s.effective_duration_min for s in trunk_legs) + cheapest_ride.estimated_duration_min,
        1,
    )
    rc_p = compute_catch_probability(
        "ridecheap_switch", [*trunk_legs, alwl_to_gdm], weather, transfer_count=1
    )
    rc_meat = compute_meat_min(rc_dur, rc_p, transfer_count=1, strategy="ridecheap_switch")
    rc_saved = round(usual_meat - rc_meat, 1)
    rc_cost = attach_cost_per_minute(
        build_cost_breakdown(
            req.trunk_ticket_paid,
            [
                (
                    f"RideCheap ({cheapest_ride.provider})",
                    cheapest_ride.estimated_fare_inr,
                    cheapest_ride.vehicle_type,
                )
            ],
            mahalakshmi_eligible=False,  # Pass does not waive private ride-hailing
        ),
        usual_cost.total_cost_inr,
        rc_saved,
    )
    rc_opt = RouteOption(
        id="ridecheap_switch",
        name=f"Alwal Switch + {cheapest_ride.provider}",
        strategy="ridecheap_switch",
        stops=direct_stops,
        polyline=_polyline_for(direct_stops, graph),
        expected_duration_min=rc_dur,
        meat_min=rc_meat,
        minutes_saved_vs_baseline=rc_saved,
        catch_probability=rc_p,
        cost=rc_cost,
        ridecheap_quote=cheapest_ride,
        notes=(
            f"Guaranteed on-demand pickup at Alwal via {cheapest_ride.provider} "
            f"({cheapest_ride.pricing_label})."
        ),
    )

    alternatives = [direct_opt, split_opt, rc_opt]
    switch_decision = evaluate_switch_policy(
        baseline=baseline,
        alternatives=alternatives,
        ridecheap_options=ridecheap_options,
        max_extra_budget=req.max_extra_budget,
        settings=settings,
    )

    routes = _assign_badges([baseline, direct_opt, split_opt, rc_opt], req.max_extra_budget)
    origin_node = graph.stops.get(req.origin_id, graph.stops["GDK"])
    dest_node = graph.stops.get(req.destination_id, graph.stops["GDM"])

    return OptimizeResponse(
        origin=origin_node,
        destination=dest_node,
        stops=list(graph.stops.values()),
        segments=segments,
        weather=weather,
        routes=routes,
        switch_decision=switch_decision,
        ridecheap_options=ridecheap_options,
    )
