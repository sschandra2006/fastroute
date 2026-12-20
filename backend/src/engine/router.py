"""Multi-modal real-time corridor & arbitrary-place optimizer."""

from __future__ import annotations

from datetime import datetime, timedelta
from math import asin, cos, radians, sin, sqrt
from typing import Literal
from zoneinfo import ZoneInfo

from config import Settings
from data.google_maps import LiveRoadRoute
from data.gtfs_loader import CorridorEdge, CorridorGraph
from data.live_flights import LiveFlightOffer
from data.multimodal_hubs import TransitHub
from engine.cost import attach_cost_per_minute, build_cost_breakdown
from engine.multimodal import (
    LegLookup,
    LegSpec,
    add_multimodal_options,
    assemble_hop_chain,
    build_city_hub_transfer_routes,
    collect_custom_hub_pairs,
    estimate_bus_fare,
    fmt_clock,
    hop_duration_range,
    road_estimate_km,
    route_passes_distance_guard,
    total_duration_range,
    traffic_status,
)
from engine.policy import evaluate_switch_policy
from engine.reliability import compute_catch_probability, compute_meat_min
from engine.ridecheap import estimate_ridecheap_quotes, group_ridecheap_by_category
from models import (
    OptimizeRequest,
    OptimizeResponse,
    RideCategoryGroup,
    RideCheapQuote,
    RouteHop,
    RouteOption,
    SegmentState,
    StopNode,
    SwitchDecision,
    WeatherSnapshot,
)

_IST = ZoneInfo("Asia/Kolkata")
_MAX_URBAN_RIDECHEAP_KM = 45.0
_road_estimate_km = road_estimate_km
_traffic_status = traffic_status
_fmt_clock = fmt_clock
_hop_duration_range = hop_duration_range
__all__ = [
    "collect_custom_hub_pairs",
    "haversine_km",
    "optimize_corridor",
    "optimize_custom_places",
]


def haversine_km(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    """Compute great-circle distance in kilometers."""
    r = 6371.0
    dlat = radians(b_lat - a_lat)
    dlon = radians(b_lon - a_lon)
    h = sin(dlat / 2) ** 2 + cos(radians(a_lat)) * cos(radians(b_lat)) * sin(dlon / 2) ** 2
    return round(2 * r * asin(min(1.0, sqrt(h))), 2)


def _build_bidirectional_maps(
    graph: CorridorGraph,
    segments: list[SegmentState],
) -> tuple[dict[tuple[str, str], SegmentState], dict[tuple[str, str], CorridorEdge]]:
    seg_map: dict[tuple[str, str], SegmentState] = {}
    edge_map: dict[tuple[str, str], CorridorEdge] = {}

    for seg in segments:
        seg_map[(seg.from_id, seg.to_id)] = seg
        if (seg.to_id, seg.from_id) not in seg_map:
            seg_map[(seg.to_id, seg.from_id)] = seg.model_copy(
                update={
                    "from_id": seg.to_id,
                    "to_id": seg.from_id,
                    "geometry": list(reversed(seg.geometry)),
                }
            )

    for key, edge in graph.edges.items():
        edge_map[key] = edge
        rev_key = (edge.to_id, edge.from_id)
        if rev_key not in edge_map:
            edge_map[rev_key] = CorridorEdge(
                from_id=edge.to_id,
                to_id=edge.from_id,
                distance_km=edge.distance_km,
                base_duration_min=edge.base_duration_min,
                route_label=edge.route_label,
                service_type=edge.service_type,
                fare_inr=edge.fare_inr,
            )

    return seg_map, edge_map


def _polyline_from_hops(
    hops: list[RouteHop],
    stops: list[str],
    graph: CorridorGraph,
) -> list[tuple[float, float]]:
    merged: list[tuple[float, float]] = []
    for hop in hops:
        pts = hop.geometry or [
            (graph.stops[hop.from_id].lat, graph.stops[hop.from_id].lon),
            (graph.stops[hop.to_id].lat, graph.stops[hop.to_id].lon),
        ]
        for pt in pts:
            if not merged or merged[-1] != pt:
                merged.append(pt)
    if merged:
        return merged
    return [(graph.stops[sid].lat, graph.stops[sid].lon) for sid in stops if sid in graph.stops]


def _find_bus_paths(
    origin_id: str,
    dest_id: str,
    edge_map: dict[tuple[str, str], CorridorEdge],
) -> list[list[str]]:
    if origin_id == dest_id:
        return [[origin_id]]

    adj: dict[str, list[str]] = {}
    for u, v in edge_map:
        adj.setdefault(u, []).append(v)

    paths: list[list[str]] = []

    def dfs(curr: str, visited: list[str]) -> None:
        if len(visited) > 5:
            return
        if curr == dest_id:
            paths.append(list(visited))
            return
        for nxt in sorted(adj.get(curr, [])):
            if nxt not in visited:
                visited.append(nxt)
                dfs(nxt, visited)
                visited.pop()

    dfs(origin_id, [origin_id])
    paths.sort(key=len)
    return paths[:3]


def _classify_strategy(
    path: list[str],
    idx: int,
) -> Literal["usual_trunk", "direct_lateral", "split_lateral"]:
    if "SEC" in path[1:-1]:
        return "usual_trunk"
    if "SUCH" in path[1:-1]:
        return "split_lateral"
    if idx == 0 or "ALWL" in path[1:-1]:
        return "direct_lateral"
    return "split_lateral"


def _path_name(path: list[str], strategy: str) -> str:
    if path == ["GDK", "SHMP", "ALWL", "SEC", "GDM"]:
        return "Usual Bus via Secunderabad / JBS"
    if path == ["GDK", "SHMP", "ALWL", "GDM"]:
        return "Alwal Direct Lateral (24S / 273)"
    if path == ["GDK", "SHMP", "ALWL", "SUCH", "GDM"]:
        return "Alwal -> Suchitra Split-Ticket"
    if path == ["GDM", "ALWL", "SHMP", "GDK"]:
        return "Direct via Alwal & Shamirpet"
    if path == ["GDM", "SUCH", "ALWL", "SHMP", "GDK"]:
        return "Split via Suchitra & Alwal"
    if path == ["GDM", "SEC", "ALWL", "SHMP", "GDK"]:
        return "Via Secunderabad / JBS & Alwal"
    if strategy == "usual_trunk":
        return f"Via Secunderabad ({' -> '.join(path)})"
    if strategy == "split_lateral":
        return f"Split-Ticket ({' -> '.join(path)})"
    return f"Direct Bus ({' -> '.join(path)})"


def _build_hops_and_costs(
    path: list[str],
    seg_map: dict[tuple[str, str], SegmentState],
    edge_map: dict[tuple[str, str], CorridorEdge],
    graph: CorridorGraph,
    mahalakshmi_eligible: bool,
    trunk_ticket_paid: float,
    base_dt: datetime,
    weather: WeatherSnapshot | None = None,
    ridecheap_leg_index: int | None = None,
    ridecheap_quote: RideCheapQuote | None = None,
) -> tuple[
    list[RouteHop],
    list[tuple[str, float, str]],
    list[SegmentState],
    list[tuple[float, float]],
]:
    legs = [seg_map[(path[i], path[i + 1])] for i in range(len(path) - 1)]
    edges = [edge_map[(path[i], path[i + 1])] for i in range(len(path) - 1)]

    hops: list[RouteHop] = []
    cost_legs: list[tuple[str, float, str]] = []
    onward_bands: list[tuple[float, float]] = []
    cursor = 0.0
    cum_low = 0
    cum_high = 0

    trunk_sunk_applies = (
        trunk_ticket_paid > 0
        and path[0] in {"GDK", "SHMP"}
        and path[-1]
        not in {
            "GDK",
            "SHMP",
        }
    )

    for idx, (seg, edge) in enumerate(zip(legs, edges, strict=True)):
        covered_by_sunk = trunk_sunk_applies and edge.service_type == "trunk"
        prev_was_trunk = idx > 0 and edges[idx - 1].service_type == "trunk"
        from_code = chr(65 + idx)
        to_code = chr(65 + idx + 1)
        hop_geom = seg.geometry or [
            (graph.stops[seg.from_id].lat, graph.stops[seg.from_id].lon),
            (graph.stops[seg.to_id].lat, graph.stops[seg.to_id].lon),
        ]

        if ridecheap_leg_index == idx and ridecheap_quote is not None:
            wait = 5.0 if idx > 0 else 3.0
            depart = cursor + wait
            dur = ridecheap_quote.estimated_duration_min
            arrive = depart + dur
            dur_rng = _hop_duration_range(dur, seg.traffic_delay_min)
            board_low = cum_low + int(wait)
            board_high = cum_high + int(wait) + 3
            cum_low = board_low + dur_rng[0]
            cum_high = board_high + dur_rng[1]
            hops.append(
                RouteHop(
                    step_number=idx + 1,
                    from_code=from_code,
                    to_code=to_code,
                    from_id=seg.from_id,
                    from_name=graph.stops[seg.from_id].name,
                    to_id=seg.to_id,
                    to_name=graph.stops[seg.to_id].name,
                    mode=ridecheap_quote.vehicle_type,
                    bus_or_service=f"{ridecheap_quote.provider} ({ridecheap_quote.pricing_label})",
                    distance_km=ridecheap_quote.distance_km,
                    duration_min=dur,
                    duration_range_min=dur_rng,
                    traffic_delay_min=seg.traffic_delay_min,
                    traffic_status=_traffic_status(seg.traffic_delay_min),
                    wait_min=wait,
                    depart_offset_min=round(depart, 1),
                    arrive_offset_min=round(arrive, 1),
                    depart_time=_fmt_clock(base_dt, depart),
                    depart_window=(
                        f"{_fmt_clock(base_dt, board_low)} – {_fmt_clock(base_dt, board_high)}"
                        if board_high > board_low
                        else _fmt_clock(base_dt, board_low)
                    ),
                    arrive_time=_fmt_clock(base_dt, arrive),
                    arrive_window=(
                        f"{_fmt_clock(base_dt, cum_low)} – {_fmt_clock(base_dt, cum_high)}"
                    ),
                    fare_inr=ridecheap_quote.estimated_fare_inr,
                    mahalakshmi_waived=False,
                    geometry=hop_geom,
                )
            )
            cost_legs.append(
                (
                    f"RideCheap ({ridecheap_quote.provider})",
                    ridecheap_quote.estimated_fare_inr,
                    ridecheap_quote.vehicle_type,
                )
            )
            onward_bands.append(ridecheap_quote.fare_band_inr)
            cursor = arrive
            continue

        needs_wait = (
            not covered_by_sunk
            or (prev_was_trunk and edge.service_type != "trunk")
            or edge.service_type != edges[idx - 1].service_type
        )
        wait = 5.0 if (idx > 0 and needs_wait) else 0.0

        depart = cursor + wait
        bus_mult = _road_env_multiplier(weather, is_bus=True) if weather else 1.0
        highway_bus_pace = (
            1.22
            if (
                edge.service_type == "trunk"
                and seg.distance_km >= 40.0
                and seg.source != "baseline_fallback"
            )
            else 1.0
        )
        dur = round(seg.effective_duration_min * bus_mult * highway_bus_pace, 1)
        arrive = depart + dur
        dur_rng = _hop_duration_range(dur, seg.traffic_delay_min)
        board_low = cum_low + int(wait)
        board_high = cum_high + int(wait) + (5 if wait > 0 else 0)
        cum_low = board_low + dur_rng[0]
        cum_high = board_high + dur_rng[1]
        waived = mahalakshmi_eligible and edge.service_type in {"ordinary", "metro_express"}
        hop_fare = 0.0 if (covered_by_sunk or waived) else edge.fare_inr

        hops.append(
            RouteHop(
                step_number=idx + 1,
                from_code=from_code,
                to_code=to_code,
                from_id=seg.from_id,
                from_name=graph.stops[seg.from_id].name,
                to_id=seg.to_id,
                to_name=graph.stops[seg.to_id].name,
                mode=edge.service_type,
                bus_or_service=edge.route_label or edge.service_type.replace("_", " ").title(),
                distance_km=seg.distance_km,
                duration_min=dur,
                duration_range_min=dur_rng,
                traffic_delay_min=seg.traffic_delay_min,
                traffic_status=_traffic_status(seg.traffic_delay_min),
                wait_min=wait,
                depart_offset_min=round(depart, 1),
                arrive_offset_min=round(arrive, 1),
                depart_time=_fmt_clock(base_dt, depart),
                depart_window=(
                    f"{_fmt_clock(base_dt, board_low)} – {_fmt_clock(base_dt, board_high)}"
                    if board_high > board_low
                    else _fmt_clock(base_dt, board_low)
                ),
                arrive_time=_fmt_clock(base_dt, arrive),
                arrive_window=f"{_fmt_clock(base_dt, cum_low)} – {_fmt_clock(base_dt, cum_high)}",
                fare_inr=hop_fare,
                mahalakshmi_waived=waived,
                geometry=hop_geom,
            )
        )
        if not covered_by_sunk:
            cost_legs.append(
                (
                    f"{graph.stops[seg.from_id].id} -> {graph.stops[seg.to_id].id}",
                    edge.fare_inr,
                    edge.service_type,
                )
            )
            spread = 25.0 if edge.fare_inr >= 150.0 else 5.0
            onward_bands.append((max(15.0, edge.fare_inr - spread), edge.fare_inr + spread))
        cursor = arrive

    return hops, cost_legs, legs, onward_bands


def _total_duration_range(hops: list[RouteHop]) -> tuple[int, int]:
    return total_duration_range(hops)


def _assign_badges(routes: list[RouteOption], max_extra_budget: float) -> list[RouteOption]:
    cheapest_id = min(routes, key=lambda r: (r.cost.total_cost_inr, r.meat_min)).id
    fastest_id = min(routes, key=lambda r: (r.meat_min, r.cost.total_cost_inr)).id

    smart_candidates = [
        r
        for r in routes
        if r.strategy != "usual_trunk"
        and r.cost.extra_cost_inr <= max_extra_budget
        and r.id != fastest_id
    ]
    if not smart_candidates:
        smart_candidates = [r for r in routes if r.strategy != "usual_trunk"]

    smart_id: str | None = None
    if smart_candidates:
        smart_id = min(
            smart_candidates,
            key=lambda r: (r.cost.total_cost_inr, r.meat_min),
        ).id

    badged: list[RouteOption] = []
    for r in routes:
        badge = r.badge
        if r.id == fastest_id:
            badge = "Fastest"
        elif r.id == cheapest_id:
            badge = "Cheapest"
        elif r.id == smart_id:
            badge = "Smart Value"
        elif r.strategy == "usual_trunk":
            badge = "Baseline"
        badged.append(r.model_copy(update={"badge": badge}))
    return badged


def _road_env_multiplier(weather: WeatherSnapshot, is_bus: bool = False) -> float:
    """Adjust road speed for real precipitation, fog visibility, and terrain climb."""
    mult = 1.0
    if weather.precipitation_mm >= 8.0:
        mult += 0.16 if is_bus else 0.12
    elif weather.precipitation_mm >= 1.0:
        mult += 0.08 if is_bus else 0.06
    if weather.visibility_m < 400:
        mult += 0.18
    elif weather.visibility_m < 1200:
        mult += 0.09
    if weather.terrain_grade_pct >= 2.5 or weather.elevation_gain_m >= 180.0:
        mult += 0.08 if is_bus else 0.04
    return mult


def _direct_pair_segment(
    origin: StopNode,
    dest: StopNode,
    seg_map: dict[tuple[str, str], SegmentState],
) -> SegmentState:
    if (origin.id, dest.id) in seg_map:
        return seg_map[(origin.id, dest.id)]
    dist_km = _road_estimate_km(origin, dest)
    base_min = round(max(10.0, dist_km * 2.2), 1)
    return SegmentState(
        from_id=origin.id,
        to_id=dest.id,
        distance_km=dist_km,
        base_duration_min=base_min,
        traffic_delay_min=0.0,
        effective_duration_min=base_min,
        geometry=[(origin.lat, origin.lon), (dest.lat, dest.lon)],
        source="baseline_fallback",
    )


def _pick_urban_ridecheap_leg(
    path: list[str],
    seg_map: dict[tuple[str, str], SegmentState],
    graph: CorridorGraph,
) -> tuple[StopNode, StopNode, SegmentState, int] | None:
    if len(path) >= 2:
        last_from, last_to = graph.stops[path[-2]], graph.stops[path[-1]]
        last_seg = _direct_pair_segment(last_from, last_to, seg_map)
        if last_seg.distance_km <= _MAX_URBAN_RIDECHEAP_KM:
            return last_from, last_to, last_seg, len(path) - 2

        first_from, first_to = graph.stops[path[0]], graph.stops[path[1]]
        first_seg = _direct_pair_segment(first_from, first_to, seg_map)
        if first_seg.distance_km <= _MAX_URBAN_RIDECHEAP_KM:
            return first_from, first_to, first_seg, 0
    return None


def _collect_data_sources(segments: list[SegmentState], weather: WeatherSnapshot) -> list[str]:
    sources: list[str] = []
    seg_srcs = {s.source for s in segments}
    if "google_routes_live" in seg_srcs:
        sources.append("Google Routes API (Live Traffic)")
    elif "aws_location_routes" in seg_srcs:
        sources.append("Amazon Location Service (geo-routes)")
    elif "tomtom_live" in seg_srcs:
        sources.append("TomTom Live Traffic")
    elif "osrm_road_live" in seg_srcs:
        sources.append("OSRM OpenStreetMap Road Routing")
    if "google_transit_live" in seg_srcs:
        sources.append("Google Routes TRANSIT")
    if weather.source == "google_weather":
        sources.append("Google Weather API")
    elif weather.source == "open_meteo":
        sources.append("Open-Meteo Live Weather")
    if weather.elevation_source == "google_elevation":
        sources.append("Google Elevation API")
    elif weather.elevation_source == "copernicus_dem":
        sources.append("Copernicus 30m DEM Terrain")
    if weather.air_quality_source == "google_air_quality":
        sources.append("Google Air Quality API")
    elif weather.air_quality_source == "open_meteo_aqi":
        sources.append("Open-Meteo Air Quality (AQI)")
    sources.append("Regional Bus/Rail/Air Tariff Bands")
    return sources


def _make_direct_option(
    opt_id: str,
    name: str,
    primary_mode: Literal["bus", "ridecheap", "car"],
    strategy: Literal["direct_lateral", "split_lateral", "ridecheap_switch"],
    leg: LegSpec,
    seg: SegmentState,
    weather: WeatherSnapshot,
    base_dt: datetime,
    mahalakshmi_eligible: bool,
    notes: str,
    ridecheap_quote: RideCheapQuote | None = None,
    quotes: list[RideCheapQuote] | None = None,
    groups: list[RideCategoryGroup] | None = None,
    drop_node: StopNode | None = None,
    data_authenticity: Literal[
        "Verified GTFS",
        "Live Transit API",
        "Live Airline API",
        "Open Dataset Timetable",
        "Live Road + Tariff",
        "Hub-Anchored Estimate",
    ] = "Live Road + Tariff",
) -> RouteOption:
    hops, cost_legs, onward_bands, polyline, _, cursor = assemble_hop_chain(
        [leg], base_dt, mahalakshmi_eligible
    )
    p_catch = compute_catch_probability(strategy, [seg], weather, 1)
    meat = compute_meat_min(leg.duration_min, p_catch, 1, strategy)
    return RouteOption(
        id=opt_id,
        name=name,
        primary_mode=primary_mode,
        strategy=strategy,
        stops=[leg.from_node.id, leg.to_node.id],
        polyline=polyline,
        expected_duration_min=round(cursor, 1),
        duration_range_min=total_duration_range(hops),
        meat_min=meat,
        minutes_saved_vs_baseline=0.0,
        catch_probability=p_catch,
        cost=build_cost_breakdown(0.0, cost_legs, mahalakshmi_eligible, onward_bands),
        hops=hops,
        ridecheap_quote=ridecheap_quote,
        drop_stop_id=drop_node.id if drop_node else None,
        drop_stop_name=drop_node.name if drop_node else None,
        drop_ridecheap=ridecheap_quote,
        drop_ridecheap_options=quotes or [],
        drop_ridecheap_groups=groups or [],
        data_authenticity=data_authenticity,
        notes=notes,
    )


def _parse_departure_dt(departure_time: str | None) -> datetime:
    if not departure_time or not departure_time.strip():
        return datetime.now(_IST)
    try:
        parsed = datetime.fromisoformat(departure_time.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=_IST)
        return parsed.astimezone(_IST)
    except ValueError:
        return datetime.now(_IST)


def _clean_road_summary(raw: str, fallback: str = "Highway Corridor") -> str:
    ascii_only = "".join(ch if 32 <= ord(ch) < 127 else " " for ch in raw)
    collapsed = " ".join(ascii_only.split())
    if not collapsed:
        return fallback
    return collapsed[:46].rstrip(" ,-/")


def _prune_pareto_routes(routes: list[RouteOption], max_routes: int = 16) -> list[RouteOption]:
    """Prune excess dominated routes when count exceeds cap while keeping diverse Pareto winners."""
    if len(routes) <= max_routes:
        return routes

    fastest = min(routes, key=lambda r: (r.meat_min, r.cost.total_cost_inr))
    cheapest = min(routes, key=lambda r: (r.cost.total_cost_inr, r.meat_min))
    protected_ids: set[str] = {
        fastest.id,
        cheapest.id,
        "ridecheap_direct",
        "car_direct",
        "car_fuel",
        "carpool_blablacar",
        "bus_direct",
        "bus_alternate",
        "express_train",
        "metro_plus_train",
        "domestic_flight",
        "hub_b_sc",
        "hub_b_mgbs",
        "hub_b_myp",
    }

    by_mode: dict[str, list[RouteOption]] = {}
    for route in routes:
        by_mode.setdefault(route.primary_mode, []).append(route)
    for mode_routes in by_mode.values():
        protected_ids.add(min(mode_routes, key=lambda r: (r.meat_min, r.cost.total_cost_inr)).id)
        protected_ids.add(min(mode_routes, key=lambda r: (r.cost.total_cost_inr, r.meat_min)).id)

    kept: list[RouteOption] = []
    for route in routes:
        if route.id in protected_ids:
            kept.append(route)
            continue
        same_mode = by_mode.get(route.primary_mode, [])
        dominated = any(
            other.id != route.id
            and other.meat_min <= route.meat_min - 5.0
            and other.cost.total_cost_inr <= route.cost.total_cost_inr
            for other in same_mode
        )
        if not dominated:
            kept.append(route)

    if len(kept) <= max_routes:
        return kept

    guaranteed = [r for r in kept if r.id in protected_ids]
    guaranteed_ids = {r.id for r in guaranteed}
    rest = [r for r in kept if r.id not in guaranteed_ids]
    rest.sort(key=lambda r: (r.meat_min, r.cost.total_cost_inr))
    return guaranteed + rest[: max(0, max_routes - len(guaranteed))]


def optimize_custom_places(
    req: OptimizeRequest,
    origin_node: StopNode,
    dest_node: StopNode,
    live_routes: list[LiveRoadRoute],
    graph: CorridorGraph,
    weather: WeatherSnapshot,
    road_legs: LegLookup | None = None,
    transit_routes: list[LiveRoadRoute] | None = None,
    bus_hubs: tuple[TransitHub, ...] | None = None,
    metro_hubs: tuple[TransitHub, ...] | None = None,
    rail_hubs: tuple[TransitHub, ...] | None = None,
    airport_hubs: tuple[TransitHub, ...] | None = None,
    major_airport_ids: frozenset[str] | None = None,
    live_flights: dict[tuple[str, str], list[LiveFlightOffer]] | None = None,
) -> OptimizeResponse:
    """Real-time multi-modal optimization between any two arbitrary places in India."""
    base_dt = _parse_departure_dt(req.departure_time)
    direct_km = haversine_km(origin_node.lat, origin_node.lon, dest_node.lat, dest_node.lon)
    est_km = road_estimate_km(origin_node, dest_node)
    primary = (
        live_routes[0]
        if live_routes and live_routes[0].distance_km >= direct_km * 0.90
        else LiveRoadRoute(
            distance_km=est_km,
            live_duration_min=round(max(10.0, est_km * 2.1), 1),
            static_duration_min=round(max(10.0, est_km * 2.1), 1),
            points=[(origin_node.lat, origin_node.lon), (dest_node.lat, dest_node.lon)],
            summary="Direct Road Path",
            source="baseline_fallback",
        )
    )

    delay_min = round(max(0.0, primary.live_duration_min - primary.static_duration_min), 1)
    primary_seg = SegmentState(
        from_id=origin_node.id,
        to_id=dest_node.id,
        distance_km=primary.distance_km,
        base_duration_min=primary.static_duration_min,
        traffic_delay_min=delay_min,
        effective_duration_min=primary.live_duration_min,
        geometry=primary.points,
        source=primary.source,  # type: ignore[arg-type]
    )

    road_summary = _clean_road_summary(primary.summary)
    within_urban = primary.distance_km <= _MAX_URBAN_RIDECHEAP_KM
    quotes = estimate_ridecheap_quotes(
        pickup=origin_node,
        destination=dest_node,
        distance_km=primary.distance_km,
        traffic_duration_min=primary.live_duration_min,
        luggage_mode=req.luggage_mode,
        night_safety=req.night_safety,
        weather=weather,
        toll_inr=primary.toll_inr,
        depart_dt=base_dt,
    )
    groups = group_ridecheap_by_category(quotes)
    cheapest_ride = quotes[0]

    env_notes: list[str] = []
    if weather.precipitation_mm >= 1.0:
        env_notes.append(f"Rain {weather.precipitation_mm:.1f}mm")
    if weather.aqi is not None and weather.aqi >= 150:
        env_notes.append(f"AQI {weather.aqi}")
    if weather.elevation_gain_m >= 150.0:
        env_notes.append(f"+{int(weather.elevation_gain_m)}m climb")
    env_suffix = f" ({', '.join(env_notes)})" if env_notes else ""

    options: list[RouteOption] = []
    if within_urban:
        bike_exposure_min = 0.0
        if cheapest_ride.vehicle_type == "bike_taxi":
            if weather.precipitation_mm >= 5.0:
                bike_exposure_min += 6.0
            if weather.aqi is not None and weather.aqi >= 200:
                bike_exposure_min += 4.0
        bike_opt = _make_direct_option(
            "ridecheap_direct",
            f"Direct {cheapest_ride.provider} ({road_summary})",
            "ridecheap",
            "ridecheap_switch",
            LegSpec(
                origin_node,
                dest_node,
                cheapest_ride.vehicle_type,
                f"{cheapest_ride.provider} ({road_summary})",
                primary.distance_km,
                cheapest_ride.estimated_duration_min,
                delay_min,
                3.0,
                3,
                cheapest_ride.estimated_fare_inr,
                cheapest_ride.fare_band_inr,
                primary.points,
                primary.instructions,
            ),
            primary_seg,
            weather,
            base_dt,
            False,
            f"Live {primary.source.replace('_', ' ')} path via {road_summary}{env_suffix}.",
            ridecheap_quote=cheapest_ride,
            quotes=quotes,
            groups=groups,
            drop_node=origin_node,
        )
        if bike_exposure_min > 0:
            bike_opt = bike_opt.model_copy(
                update={"meat_min": round(bike_opt.meat_min + bike_exposure_min, 1)}
            )
        options.append(bike_opt)

    is_bus_terminal_pair = (origin_node.id in graph.stops or origin_node.id.startswith("B_")) and (
        dest_node.id in graph.stops or dest_node.id.startswith("B_")
    )

    toll_note = (
        f" Incl. ₹{int(round(primary.toll_inr))} highway tolls." if primary.toll_inr > 0 else ""
    )

    if primary.distance_km <= 80.0 or is_bus_terminal_pair:
        bus_fare, bus_mode = estimate_bus_fare(primary.distance_km)
        bus_dur = round(
            primary.live_duration_min
            * (1.32 if primary.distance_km > 80 else 1.24)
            * _road_env_multiplier(weather, is_bus=True),
            1,
        )
        bus_label = (
            f"Intercity Bus ({road_summary})"
            if primary.distance_km > 80
            else f"Regional City Bus ({road_summary})"
        )
        bus_spread = max(5.0, round(bus_fare * 0.12)) if bus_fare >= 150 else 5.0
        options.append(
            _make_direct_option(
                "bus_direct",
                (
                    f"Intercity Bus ({road_summary})"
                    if primary.distance_km > 80
                    else f"City / State Bus ({road_summary})"
                ),
                "bus",
                "direct_lateral",
                LegSpec(
                    origin_node,
                    dest_node,
                    bus_mode,
                    bus_label,
                    primary.distance_km,
                    bus_dur,
                    delay_min,
                    5.0,
                    5,
                    bus_fare,
                    (max(15.0, bus_fare - bus_spread), bus_fare + bus_spread),
                    primary.points,
                    primary.instructions,
                ),
                primary_seg,
                weather,
                base_dt,
                req.mahalakshmi_eligible,
                f"Road-based public transit estimate along {road_summary}.",
                ridecheap_quote=cheapest_ride if within_urban else None,
                quotes=quotes if within_urban else [],
                groups=groups if within_urban else [],
                drop_node=origin_node if within_urban else None,
                data_authenticity="Live Road + Tariff",
            )
        )

    # Focused car/ride lineup: 1 Own Car + 1 BlaBlaCar Carpool + 1 Rapido/Cab Drive (no alt clutter)
    if within_urban:
        fuel_fare = float(round(max(25.0, primary.distance_km * 6.8 + primary.toll_inr)))
        fuel_dur = round(
            primary.live_duration_min * 1.02 * _road_env_multiplier(weather, is_bus=False),
            1,
        )
        options.append(
            _make_direct_option(
                "car_fuel",
                f"Own Car (Fuel + Tolls — {road_summary})",
                "car",
                "direct_lateral",
                LegSpec(
                    origin_node,
                    dest_node,
                    "car",
                    f"Own Car Drive ({road_summary})",
                    primary.distance_km,
                    fuel_dur,
                    delay_min,
                    2.0,
                    2,
                    fuel_fare,
                    (
                        float(round(max(20.0, primary.distance_km * 6.0 + primary.toll_inr))),
                        float(round(max(30.0, primary.distance_km * 7.8 + primary.toll_inr))),
                    ),
                    primary.points,
                    primary.instructions,
                ),
                primary_seg,
                weather,
                base_dt,
                False,
                f"Own vehicle fuel + toll estimate along {road_summary}{env_suffix}{toll_note}",
                data_authenticity="Live Road + Tariff",
            )
        )
    else:
        fuel_fare = float(round(primary.distance_km * 6.8 + primary.toll_inr))
        fuel_dur = round(
            primary.live_duration_min
            * (1.08 if primary.distance_km > 150 else 1.02)
            * _road_env_multiplier(weather, is_bus=False),
            1,
        )
        options.append(
            _make_direct_option(
                "car_fuel",
                f"Own Car (Fuel + Tolls — {road_summary})",
                "car",
                "direct_lateral",
                LegSpec(
                    origin_node,
                    dest_node,
                    "car",
                    f"Own Car Drive ({road_summary})",
                    primary.distance_km,
                    fuel_dur,
                    delay_min,
                    2.0,
                    2,
                    fuel_fare,
                    (
                        float(round(primary.distance_km * 6.0 + primary.toll_inr)),
                        float(round(primary.distance_km * 7.8 + primary.toll_inr)),
                    ),
                    primary.points,
                    primary.instructions,
                ),
                primary_seg,
                weather,
                base_dt,
                False,
                f"Own vehicle fuel + toll estimate along {road_summary}{env_suffix}{toll_note}",
                data_authenticity="Live Road + Tariff",
            )
        )
        toll_share = round(primary.toll_inr / 3.0)
        pool_fare = float(round(max(85.0, primary.distance_km * 2.3 + toll_share)))
        pool_dur = round(
            primary.live_duration_min
            * (1.16 if primary.distance_km > 150 else 1.08)
            * _road_env_multiplier(weather, is_bus=False),
            1,
        )
        options.append(
            _make_direct_option(
                "carpool_blablacar",
                f"BlaBlaCar Carpool ({road_summary})",
                "car",
                "split_lateral",
                LegSpec(
                    origin_node,
                    dest_node,
                    "carpool",
                    f"BlaBlaCar Shared Seat ({road_summary})",
                    primary.distance_km,
                    pool_dur,
                    delay_min,
                    12.0,
                    10,
                    pool_fare,
                    (
                        float(round(max(70.0, primary.distance_km * 1.9 + toll_share))),
                        float(round(max(110.0, primary.distance_km * 2.8 + toll_share))),
                    ),
                    primary.points,
                    primary.instructions,
                ),
                primary_seg,
                weather,
                base_dt,
                False,
                f"Shared intercity carpool seat estimate along {road_summary}{env_suffix}",
                data_authenticity="Live Road + Tariff",
            )
        )
        car_fare = float(round(primary.distance_km * 10.5 + primary.toll_inr))
        car_dur = round(
            primary.live_duration_min
            * (1.14 if primary.distance_km > 150 else 1.05)
            * _road_env_multiplier(weather, is_bus=False),
            1,
        )
        options.append(
            _make_direct_option(
                "car_direct",
                f"Car / Cab Drive · Rapido ({road_summary})",
                "car",
                "direct_lateral",
                LegSpec(
                    origin_node,
                    dest_node,
                    "cab",
                    f"Rapido / Intercity Cab ({road_summary})",
                    primary.distance_km,
                    car_dur,
                    delay_min,
                    5.0,
                    5,
                    car_fare,
                    (
                        float(round(primary.distance_km * 9.0 + primary.toll_inr)),
                        float(round(primary.distance_km * 12.0 + primary.toll_inr)),
                    ),
                    primary.points,
                    primary.instructions,
                ),
                primary_seg,
                weather,
                base_dt,
                False,
                (
                    f"Live {primary.source.replace('_', ' ')} highway cab / Rapido"
                    f"{env_suffix}{toll_note}"
                ),
                data_authenticity="Live Road + Tariff",
            )
        )

    legs_map = road_legs or {}
    mm_opts, mm_stops = add_multimodal_options(
        req,
        origin_node,
        dest_node,
        direct_km,
        weather,
        base_dt,
        road_legs=legs_map,
        transit_routes=transit_routes,
        rail_hubs=rail_hubs,
        airport_hubs=airport_hubs,
        major_airport_ids=major_airport_ids,
        metro_hubs=metro_hubs,
        live_flights=live_flights,
    )
    hub_opts, hub_stops = build_city_hub_transfer_routes(
        req,
        origin_node,
        dest_node,
        direct_km,
        legs_map,
        weather,
        base_dt,
        bus_hubs=bus_hubs,
        metro_hubs=metro_hubs,
    )
    options.extend(mm_opts)
    options.extend(hub_opts)
    mm_stops.extend(hub_stops)

    if len(live_routes) >= 2 and (primary.distance_km <= 80.0 or is_bus_terminal_pair):
        alt = live_routes[1]
        alt_summary = _clean_road_summary(alt.summary, "Alternate Road")
        if alt.distance_km >= direct_km * 0.90 and (
            abs(alt.distance_km - primary.distance_km) >= 0.8 or alt_summary != road_summary
        ):
            alt_delay = round(max(0.0, alt.live_duration_min - alt.static_duration_min), 1)
            alt_seg = SegmentState(
                from_id=origin_node.id,
                to_id=dest_node.id,
                distance_km=alt.distance_km,
                base_duration_min=alt.static_duration_min,
                traffic_delay_min=alt_delay,
                effective_duration_min=alt.live_duration_min,
                geometry=alt.points,
                source=alt.source,  # type: ignore[arg-type]
            )
            alt_fare, alt_mode = estimate_bus_fare(alt.distance_km)
            alt_spread = max(5.0, round(alt_fare * 0.12)) if alt_fare >= 150 else 5.0
            options.append(
                _make_direct_option(
                    "bus_alternate",
                    f"Alternate Road ({alt_summary})",
                    "bus",
                    "split_lateral",
                    LegSpec(
                        origin_node,
                        dest_node,
                        alt_mode,
                        f"Alternate Bus ({alt_summary})",
                        alt.distance_km,
                        round(
                            alt.live_duration_min
                            * 1.2
                            * _road_env_multiplier(weather, is_bus=True),
                            1,
                        ),
                        alt_delay,
                        6.0,
                        6,
                        alt_fare,
                        (max(15.0, alt_fare - alt_spread), alt_fare + alt_spread),
                        alt.points,
                        alt.instructions,
                    ),
                    alt_seg,
                    weather,
                    base_dt,
                    req.mahalakshmi_eligible,
                    f"Alternate live road corridor via {alt_summary}.",
                )
            )

    valid_options = [o for o in options if route_passes_distance_guard(o, origin_node, dest_node)]
    if not valid_options:
        valid_options = options
    valid_options = _prune_pareto_routes(valid_options, max_routes=16)

    slowest = max(valid_options, key=lambda o: o.meat_min)
    updated = [
        o.model_copy(
            update={"minutes_saved_vs_baseline": round(max(0.0, slowest.meat_min - o.meat_min), 1)}
        )
        for o in valid_options
    ]
    badged = _assign_badges(updated, req.max_extra_budget)
    badged.sort(key=lambda r: (r.meat_min, r.cost.total_cost_inr))
    fastest = badged[0]

    if within_urban:
        footer_quotes, footer_groups = quotes, groups
    else:
        hub_with_rides = next((o for o in badged if o.drop_ridecheap_groups), None)
        footer_quotes = hub_with_rides.drop_ridecheap_options if hub_with_rides else []
        footer_groups = hub_with_rides.drop_ridecheap_groups if hub_with_rides else []

    decision = SwitchDecision(
        should_switch=len(badged) > 1 and (delay_min >= 10.0 or direct_km >= 75.0),
        recommended_stop_id=origin_node.id,
        recommended_stop_name=origin_node.name,
        headline=f"Fastest: {fastest.name} ({_fmt_dur_label(fastest.duration_range_min)})",
        reason=(
            f"Live road geometry ({primary.source.replace('_', ' ')}) over {primary.distance_km} km"
            + (f" with +{delay_min:.0f}m live delay." if delay_min > 0 else ".")
        ),
        net_minutes_saved=fastest.minutes_saved_vs_baseline,
        catch_probability=fastest.catch_probability,
        recommended_option_id=fastest.id,
        fallback_ridecheap=footer_quotes[0] if footer_quotes else None,
    )

    all_stops = [origin_node, dest_node, *mm_stops, *list(graph.stops.values())]
    dedup_stops = list({s.id: s for s in all_stops}.values())
    note = (
        "Road times use Google Routes TRAFFIC_AWARE."
        if primary.source == "google_routes_live"
        else (
            "Road times use Amazon Location Service (geo-routes); Rail/Air use open timetables."
            if primary.source == "aws_location_routes"
            else (
                "Road times use live OSRM; Rail/Air/Ship/Metro use open timetables & tariff bands."
            )
        )
    )

    return OptimizeResponse(
        origin=origin_node,
        destination=dest_node,
        stops=dedup_stops,
        segments=[primary_seg],
        weather=weather,
        routes=badged,
        switch_decision=decision,
        ridecheap_options=footer_quotes,
        ridecheap_groups=footer_groups,
        data_sources=_collect_data_sources([primary_seg], weather),
        realtime_note=note,
    )


def _fmt_dur_label(rng: tuple[int, int]) -> str:
    low, high = rng
    if high < 60:
        return f"{low}–{high} min"
    lh, lm = divmod(low, 60)
    hh, hm = divmod(high, 60)
    return f"{lh}h {lm}m – {hh}h {hm}m"


def optimize_corridor(
    req: OptimizeRequest,
    graph: CorridorGraph,
    segments: list[SegmentState],
    weather: WeatherSnapshot,
    settings: Settings,
) -> OptimizeResponse:
    """Evaluate paths between any benchmark From/To pair, sorted fastest-first with ranges."""
    seg_map, edge_map = _build_bidirectional_maps(graph, segments)
    if not req.origin_id or req.origin_id not in graph.stops:
        raise ValueError(f"Unknown origin_id: {req.origin_id!r}")
    if not req.destination_id or req.destination_id not in graph.stops:
        raise ValueError(f"Unknown destination_id: {req.destination_id!r}")
    origin_node = graph.stops[req.origin_id]
    dest_node = graph.stops[req.destination_id]
    base_dt = _parse_departure_dt(req.departure_time)

    is_inbound_regional = origin_node.id in {"GDK", "SHMP"} and dest_node.id not in {
        "GDK",
        "SHMP",
    }
    effective_trunk_paid = req.trunk_ticket_paid if is_inbound_regional else 0.0

    bus_paths = _find_bus_paths(origin_node.id, dest_node.id, edge_map)
    built_bus_options: list[RouteOption] = []

    bus_env_mult = _road_env_multiplier(weather, is_bus=True)
    for idx, path in enumerate(bus_paths):
        if len(path) < 2:
            continue
        strategy = _classify_strategy(path, idx)
        hops, cost_legs, legs, onward_bands = _build_hops_and_costs(
            path=path,
            seg_map=seg_map,
            edge_map=edge_map,
            graph=graph,
            mahalakshmi_eligible=req.mahalakshmi_eligible,
            trunk_ticket_paid=effective_trunk_paid,
            base_dt=base_dt,
            weather=weather,
        )
        transfer_count = max(1, sum(1 for h in hops[1:] if h.wait_min > 0))
        expected_dur = round(hops[-1].arrive_offset_min, 1)
        p_catch = compute_catch_probability(strategy, legs, weather, transfer_count=transfer_count)
        meat = compute_meat_min(
            sum(
                round(
                    s.effective_duration_min
                    * bus_env_mult
                    * (1.22 if s.distance_km >= 40.0 and s.source != "baseline_fallback" else 1.0),
                    1,
                )
                for s in legs
            ),
            p_catch,
            transfer_count=transfer_count,
            strategy=strategy,
        )
        cost = build_cost_breakdown(
            effective_trunk_paid, cost_legs, req.mahalakshmi_eligible, onward_bands
        )

        rc_leg_info = _pick_urban_ridecheap_leg(path, seg_map, graph)
        drop_quotes: list[RideCheapQuote] = []
        drop_groups = []
        drop_stop: StopNode | None = None
        if rc_leg_info is not None:
            rc_from, rc_to, rc_seg, _ = rc_leg_info
            drop_stop = rc_from
            drop_offset = next((h.depart_offset_min for h in hops if h.from_id == rc_from.id), 0.0)
            drop_quotes = estimate_ridecheap_quotes(
                pickup=rc_from,
                destination=rc_to,
                distance_km=rc_seg.distance_km,
                traffic_duration_min=rc_seg.effective_duration_min,
                luggage_mode=req.luggage_mode,
                night_safety=req.night_safety,
                weather=weather,
                depart_dt=base_dt + timedelta(minutes=drop_offset),
            )
            drop_groups = group_ridecheap_by_category(drop_quotes)

        notes = (
            "Connects via JBS/Secunderabad bottleneck."
            if strategy == "usual_trunk"
            else (
                "Two-hop lateral link via Suchitra Junction."
                if strategy == "split_lateral"
                else f"Direct connection via {' → '.join(path)}."
            )
        )

        existing_ids = {o.id for o in built_bus_options}
        built_bus_options.append(
            RouteOption(
                id=strategy if strategy not in existing_ids else f"{strategy}_{idx}",
                name=_path_name(path, strategy),
                primary_mode="bus",
                strategy=strategy,
                stops=path,
                polyline=_polyline_from_hops(hops, path, graph),
                expected_duration_min=expected_dur,
                duration_range_min=_total_duration_range(hops),
                meat_min=meat,
                minutes_saved_vs_baseline=0.0,
                catch_probability=p_catch,
                cost=cost,
                hops=hops,
                drop_stop_id=drop_stop.id if drop_stop else None,
                drop_stop_name=drop_stop.name if drop_stop else None,
                drop_ridecheap=drop_quotes[0] if drop_quotes else None,
                drop_ridecheap_options=drop_quotes,
                drop_ridecheap_groups=drop_groups,
                data_authenticity="Verified GTFS",
                notes=notes,
            )
        )

    baseline = next(
        (o for o in built_bus_options if o.strategy == "usual_trunk"),
        max(built_bus_options, key=lambda o: o.meat_min),
    )

    direct_bus = next(
        (o for o in built_bus_options if o.strategy == "direct_lateral"),
        built_bus_options[0],
    )
    rc_candidate = _pick_urban_ridecheap_leg(direct_bus.stops, seg_map, graph)
    if rc_candidate is None:
        rc_from, rc_to = origin_node, dest_node
        rc_seg = _direct_pair_segment(rc_from, rc_to, seg_map)
        rc_path = [origin_node.id, dest_node.id]
        rc_leg_idx = 0
        rc_drop_offset = 0.0
    else:
        rc_from, rc_to, rc_seg, rc_leg_idx = rc_candidate
        rc_path = direct_bus.stops
        rc_drop_offset = (
            direct_bus.hops[rc_leg_idx].depart_offset_min
            if rc_leg_idx < len(direct_bus.hops)
            else 0.0
        )

    ridecheap_options = estimate_ridecheap_quotes(
        pickup=rc_from,
        destination=rc_to,
        distance_km=rc_seg.distance_km,
        traffic_duration_min=rc_seg.effective_duration_min,
        luggage_mode=req.luggage_mode,
        night_safety=req.night_safety,
        weather=weather,
        depart_dt=base_dt + timedelta(minutes=rc_drop_offset),
    )
    ridecheap_groups = group_ridecheap_by_category(ridecheap_options)
    cheapest_ride = ridecheap_options[0]

    all_options = list(built_bus_options)
    if rc_seg.distance_km <= _MAX_URBAN_RIDECHEAP_KM:
        rc_hops, rc_cost_legs, rc_legs, rc_bands = _build_hops_and_costs(
            path=rc_path,
            seg_map=seg_map,
            edge_map=edge_map,
            graph=graph,
            mahalakshmi_eligible=req.mahalakshmi_eligible,
            trunk_ticket_paid=effective_trunk_paid,
            base_dt=base_dt,
            weather=weather,
            ridecheap_leg_index=rc_leg_idx,
            ridecheap_quote=cheapest_ride,
        )
        rc_raw_dur = (
            sum(
                round(
                    s.effective_duration_min
                    * bus_env_mult
                    * (1.22 if s.distance_km >= 40.0 and s.source != "baseline_fallback" else 1.0),
                    1,
                )
                for i, s in enumerate(rc_legs)
                if i != rc_leg_idx
            )
            + cheapest_ride.estimated_duration_min
        )
        rc_p = compute_catch_probability("ridecheap_switch", rc_legs, weather, transfer_count=1)
        rc_meat = compute_meat_min(rc_raw_dur, rc_p, transfer_count=1, strategy="ridecheap_switch")
        rc_cost = build_cost_breakdown(
            effective_trunk_paid,
            rc_cost_legs,
            mahalakshmi_eligible=req.mahalakshmi_eligible,
            onward_bands=rc_bands,
        )
        rc_name = (
            f"Direct {cheapest_ride.provider}"
            if len(rc_path) == 2
            else (
                f"{rc_from.name.split(' ')[0]} Drop + {cheapest_ride.provider}"
                if rc_leg_idx == len(rc_path) - 2
                else f"{cheapest_ride.provider} to {rc_to.name.split(' ')[0]} + Highway Bus"
            )
        )
        rc_opt = RouteOption(
            id="ridecheap_switch",
            name=rc_name,
            primary_mode="ridecheap",
            strategy="ridecheap_switch",
            stops=rc_path,
            polyline=_polyline_from_hops(rc_hops, rc_path, graph),
            expected_duration_min=round(rc_hops[-1].arrive_offset_min, 1),
            duration_range_min=_total_duration_range(rc_hops),
            meat_min=rc_meat,
            minutes_saved_vs_baseline=0.0,
            catch_probability=rc_p,
            cost=rc_cost,
            hops=rc_hops,
            ridecheap_quote=cheapest_ride,
            drop_stop_id=rc_from.id,
            drop_stop_name=rc_from.name,
            drop_ridecheap=cheapest_ride,
            drop_ridecheap_options=ridecheap_options,
            drop_ridecheap_groups=ridecheap_groups,
            data_authenticity="Live Road + Tariff",
            notes=(
                f"Fastest urban hop ({rc_from.id} → {rc_to.id}) via "
                f"{cheapest_ride.provider} ({cheapest_ride.pricing_label})."
            ),
        )
        all_options.append(rc_opt)

    # Also add MMTS / Metro / Regional Train options when corridor stops match!
    direct_km = haversine_km(origin_node.lat, origin_node.lon, dest_node.lat, dest_node.lon)
    if req.trunk_ticket_paid == 0 and direct_km >= 40.0 and direct_bus.hops:
        road_segs = [
            seg_map[(direct_bus.stops[i], direct_bus.stops[i + 1])]
            for i in range(len(direct_bus.stops) - 1)
        ]
        corridor_km = round(sum(s.distance_km for s in road_segs), 2)
        corridor_car_dur = round(
            sum(s.effective_duration_min for s in road_segs)
            * _road_env_multiplier(weather, is_bus=False),
            1,
        )
        corridor_delay = round(sum(s.traffic_delay_min for s in road_segs), 1)
        corridor_seg = SegmentState(
            from_id=origin_node.id,
            to_id=dest_node.id,
            distance_km=corridor_km,
            base_duration_min=round(sum(s.base_duration_min for s in road_segs), 1),
            traffic_delay_min=corridor_delay,
            effective_duration_min=corridor_car_dur,
            geometry=direct_bus.polyline,
            source=road_segs[0].source,
        )
        corridor_label = "Via Alwal & Shamirpet"
        for opt_id, opt_name, leg_mode, leg_lbl, fare_mid, fare_rng, wait_m, dur_mult in (
            (
                "car_fuel",
                f"Own Car (Fuel + Tolls — {corridor_label})",
                "car",
                f"Own Car Drive ({corridor_label})",
                float(round(corridor_km * 6.8)),
                (float(round(corridor_km * 6.0)), float(round(corridor_km * 7.8))),
                2.0,
                1.0,
            ),
            (
                "carpool_blablacar",
                f"BlaBlaCar Carpool ({corridor_label})",
                "carpool",
                f"BlaBlaCar Shared Seat ({corridor_label})",
                float(round(max(85.0, corridor_km * 2.3))),
                (
                    float(round(max(70.0, corridor_km * 1.9))),
                    float(round(max(110.0, corridor_km * 2.8))),
                ),
                12.0,
                1.08,
            ),
            (
                "car_direct",
                f"Car / Cab Drive · Rapido ({corridor_label})",
                "cab",
                f"Rapido / Intercity Cab ({corridor_label})",
                float(round(corridor_km * 10.5)),
                (float(round(corridor_km * 9.0)), float(round(corridor_km * 12.0))),
                5.0,
                1.05,
            ),
        ):
            all_options.append(
                _make_direct_option(
                    opt_id,
                    opt_name,
                    "car",
                    "direct_lateral" if opt_id != "carpool_blablacar" else "split_lateral",
                    LegSpec(
                        origin_node,
                        dest_node,
                        leg_mode,
                        leg_lbl,
                        corridor_km,
                        round(corridor_car_dur * dur_mult, 1),
                        corridor_delay,
                        wait_m,
                        5,
                        fare_mid,
                        fare_rng,
                        direct_bus.polyline,
                    ),
                    corridor_seg,
                    weather,
                    base_dt,
                    False,
                    f"Direct highway corridor ({corridor_label}).",
                    data_authenticity="Live Road + Tariff",
                )
            )

    mm_opts, mm_stops = add_multimodal_options(
        req, origin_node, dest_node, direct_km, weather, base_dt
    )
    all_options.extend(mm_opts)

    updated_options: list[RouteOption] = []
    for opt in all_options:
        saved = round(baseline.meat_min - opt.meat_min, 1) if opt.id != baseline.id else 0.0
        new_cost = attach_cost_per_minute(opt.cost, baseline.cost.total_cost_inr, saved)
        updated_options.append(
            opt.model_copy(update={"minutes_saved_vs_baseline": saved, "cost": new_cost})
        )

    alternatives = [o for o in updated_options if o.id != baseline.id]
    updated_baseline = next(o for o in updated_options if o.id == baseline.id)
    switch_decision = evaluate_switch_policy(
        baseline=updated_baseline,
        alternatives=alternatives,
        ridecheap_options=ridecheap_options,
        max_extra_budget=req.max_extra_budget,
        settings=settings,
    )

    badged = _assign_badges(updated_options, req.max_extra_budget)
    badged.sort(key=lambda r: (r.meat_min, r.cost.total_cost_inr))

    all_stops = [*list(graph.stops.values()), *mm_stops]
    dedup_stops = list({s.id: s for s in all_stops}.values())

    return OptimizeResponse(
        origin=origin_node,
        destination=dest_node,
        stops=dedup_stops,
        segments=segments,
        weather=weather,
        routes=badged,
        switch_decision=switch_decision,
        ridecheap_options=ridecheap_options,
        ridecheap_groups=ridecheap_groups,
        data_sources=_collect_data_sources(segments, weather),
    )
