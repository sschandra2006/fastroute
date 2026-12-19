"""All-India multi-modal route builders & physical distance validation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import ceil, floor
from typing import Literal

from data.google_maps import LiveRoadRoute
from data.live_flights import LiveFlightOffer
from data.live_hubs import (
    find_real_mmts_between,
    find_real_trains_between,
    get_airport_hubs,
    get_major_gateway_airport_ids,
    get_rail_hubs,
    minutes_until_departure,
)
from data.multimodal_hubs import (
    BUS_HUBS,
    METRO_HUBS,
    MMTS_HUBS,
    SHIP_PORTS,
    TransitHub,
    best_enroute_hub,
    dist_km,
    nearest_hub,
    top_hubs,
)
from data.traffic import CoordPairKey, coord_pair_key
from engine.cost import build_cost_breakdown
from engine.reliability import compute_catch_probability, compute_meat_min
from engine.ridecheap import estimate_ridecheap_quotes, group_ridecheap_by_category
from models import (
    OptimizeRequest,
    RideCheapQuote,
    RouteHop,
    RouteOption,
    SegmentState,
    StopNode,
    WeatherSnapshot,
)

LegLookup = dict[CoordPairKey, LiveRoadRoute]


@dataclass(frozen=True)
class LegSpec:
    """Intermediate specification for building a single route hop cleanly."""

    from_node: StopNode
    to_node: StopNode
    mode: str
    label: str
    distance_km: float
    duration_min: float
    delay_min: float
    wait_min: float
    wait_pad_high: int
    fare_inr: float
    fare_band: tuple[float, float]
    points: list[tuple[float, float]]
    instructions: tuple[str, ...] = ()
    sched_dep_hhmm: str = ""
    sched_arr_hhmm: str = ""


def road_estimate_km(a: StopNode, b: StopNode) -> float:
    return max(0.5, round(dist_km(a.lat, a.lon, b.lat, b.lon) * 1.25, 2))


def traffic_status(delay_min: float) -> Literal["clear", "moderate", "heavy"]:
    if delay_min >= 15.0:
        return "heavy"
    if delay_min >= 5.0:
        return "moderate"
    return "clear"


def _fmt_hhmm_12h(hhmm: str, day_diff: int = 0) -> str:
    parts = hhmm.strip().split(":")
    if len(parts) < 2:
        return ""
    try:
        h, m = int(parts[0]), int(parts[1])
    except ValueError:
        return ""
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return ""
    suffix = f" (+{day_diff}d)" if day_diff > 0 else ""
    period = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12:02d}:{m:02d} {period}{suffix}"


def _scheduled_board_window(
    base_dt: datetime,
    dep_offset_min: float,
    sched_dep_hhmm: str,
    sched_arr_hhmm: str = "",
) -> str:
    target_dt = base_dt + timedelta(minutes=dep_offset_min)
    day_diff = max(0, (target_dt.date() - base_dt.date()).days)
    dep_lbl = _fmt_hhmm_12h(sched_dep_hhmm, day_diff)
    if not dep_lbl:
        return ""
    arr_lbl = _fmt_hhmm_12h(sched_arr_hhmm, day_diff) if sched_arr_hhmm else ""
    if arr_lbl and arr_lbl != dep_lbl:
        # Omit duplicate (+1d) on the left bound for compact display when both share the same day
        left = arr_lbl.replace(f" (+{day_diff}d)", "") if day_diff > 0 else arr_lbl
        return f"{left} – {dep_lbl}"
    return dep_lbl


def fmt_clock(base_dt: datetime, offset_min: float) -> str:
    target = base_dt + timedelta(minutes=offset_min)
    clock = target.strftime("%I:%M %p")
    day_diff = (target.date() - base_dt.date()).days
    if day_diff > 0:
        return f"{clock} (+{day_diff}d)"
    return clock


def hop_duration_range(duration_min: float, traffic_delay_min: float) -> tuple[int, int]:
    low = max(3, floor(duration_min * 0.92))
    spread = 4 if traffic_delay_min > 0 else 2
    high = max(low + 2, ceil(duration_min * 1.15) + spread)
    return (low, high)


def total_duration_range(hops: list[RouteHop]) -> tuple[int, int]:
    low = sum(h.duration_range_min[0] + int(h.wait_min) for h in hops)
    high = sum(
        h.duration_range_min[1] + int(h.wait_min + (4 if h.wait_min > 0 else 0)) for h in hops
    )
    return (low, max(low + 2, high))


def estimate_bus_fare(distance_km: float) -> tuple[float, str]:
    if distance_km <= 4.5:
        return 20.0, "ordinary"
    if distance_km <= 12.0:
        return 35.0, "metro_express"
    if distance_km <= 25.0:
        return 50.0, "metro_express"
    if distance_km <= 45.0:
        return 60.0, "deluxe"
    return round(distance_km * 2.1), "trunk"


def hub_to_stop(hub: TransitHub) -> StopNode:
    return StopNode(
        id=hub.id,
        name=hub.name,
        lat=hub.lat,
        lon=hub.lon,
        role="transfer_hub",
        modes=[hub.kind.upper()],
    )


def arc_points(
    a_lat: float,
    a_lon: float,
    b_lat: float,
    b_lon: float,
    steps: int = 18,
) -> list[tuple[float, float]]:
    return [
        (
            round(a_lat + (b_lat - a_lat) * (i / steps), 5),
            round(a_lon + (b_lon - a_lon) * (i / steps), 5),
        )
        for i in range(steps + 1)
    ]


def lookup_leg_metrics(
    a: StopNode,
    b: StopNode,
    road_legs: LegLookup,
    bus_factor: float = 1.16,
) -> tuple[float, float, float, list[tuple[float, float]]]:
    """Resolve live road metrics keyed strictly by (lat, lon) with physical distance guard."""
    direct = dist_km(a.lat, a.lon, b.lat, b.lon)
    live = road_legs.get(coord_pair_key(a.lat, a.lon, b.lat, b.lon))
    if live is not None and live.distance_km >= direct * 0.90:
        delay = round(max(0.0, live.live_duration_min - live.static_duration_min), 1)
        return (
            live.distance_km,
            round(live.live_duration_min * bus_factor, 1),
            delay,
            live.points,
        )
    est_km = road_estimate_km(a, b)
    est_dur = round(max(12.0, est_km * 1.45 * bus_factor), 1)
    return est_km, est_dur, 0.0, arc_points(a.lat, a.lon, b.lat, b.lon, 14)


def route_passes_distance_guard(opt: RouteOption, origin: StopNode, dest: StopNode) -> bool:
    """Reject corrupted routes whose sum of hop distances is shorter than 90% of air distance."""
    min_km = dist_km(origin.lat, origin.lon, dest.lat, dest.lon) * 0.90
    if min_km < 0.2 or not opt.hops:
        return True
    return sum(h.distance_km for h in opt.hops) >= min_km


def assemble_hop_chain(
    legs: list[LegSpec],
    base_dt: datetime,
    mahalakshmi_eligible: bool,
) -> tuple[
    list[RouteHop],
    list[tuple[str, float, str]],
    list[tuple[float, float]],
    list[tuple[float, float]],
    list[SegmentState],
    float,
]:
    """Assemble typed RouteHop rows, cost legs, geometry, and cumulative timings."""
    hops: list[RouteHop] = []
    cost_legs: list[tuple[str, float, str]] = []
    onward_bands: list[tuple[float, float]] = []
    polyline: list[tuple[float, float]] = []
    segs: list[SegmentState] = []
    cursor = 0.0
    cum_low = 0
    cum_high = 0

    for idx, leg in enumerate(legs):
        dep = cursor + leg.wait_min
        arr = dep + leg.duration_min
        rng = hop_duration_range(leg.duration_min, leg.delay_min)
        wait_pad = leg.wait_pad_high if leg.wait_min > 0 else 0
        board_low = cum_low + int(leg.wait_min)
        board_high = cum_high + int(leg.wait_min) + wait_pad
        cum_low = board_low + rng[0]
        cum_high = board_high + rng[1]
        sched_win = (
            _scheduled_board_window(base_dt, dep, leg.sched_dep_hhmm, leg.sched_arr_hhmm)
            if leg.sched_dep_hhmm
            else ""
        )
        if sched_win:
            depart_window = sched_win
        elif board_high > board_low:
            depart_window = f"{fmt_clock(base_dt, board_low)} – {fmt_clock(base_dt, board_high)}"
        else:
            depart_window = fmt_clock(base_dt, board_low)
        waived = mahalakshmi_eligible and leg.mode in {"ordinary", "metro_express"}
        hops.append(
            RouteHop(
                step_number=idx + 1,
                from_code=chr(65 + idx),
                to_code=chr(65 + idx + 1),
                from_id=leg.from_node.id,
                from_name=leg.from_node.name,
                to_id=leg.to_node.id,
                to_name=leg.to_node.name,
                mode=leg.mode,
                bus_or_service=leg.label,
                distance_km=leg.distance_km,
                duration_min=leg.duration_min,
                duration_range_min=rng,
                traffic_delay_min=leg.delay_min,
                traffic_status=traffic_status(leg.delay_min),
                wait_min=leg.wait_min,
                depart_offset_min=round(dep, 1),
                arrive_offset_min=round(arr, 1),
                depart_time=fmt_clock(base_dt, dep),
                depart_window=depart_window,
                arrive_time=fmt_clock(base_dt, arr),
                arrive_window=f"{fmt_clock(base_dt, cum_low)} – {fmt_clock(base_dt, cum_high)}",
                fare_inr=0.0 if waived else leg.fare_inr,
                mahalakshmi_waived=waived,
                geometry=leg.points,
                instructions=list(leg.instructions),
            )
        )
        cost_legs.append((leg.label, leg.fare_inr, leg.mode))
        onward_bands.append(leg.fare_band)
        for pt in leg.points:
            if not polyline or polyline[-1] != pt:
                polyline.append(pt)
        segs.append(
            SegmentState(
                from_id=leg.from_node.id,
                to_id=leg.to_node.id,
                distance_km=leg.distance_km,
                base_duration_min=leg.duration_min,
                traffic_delay_min=leg.delay_min,
                effective_duration_min=leg.duration_min,
                geometry=leg.points,
                source="osrm_road_live",
            )
        )
        cursor = arr

    return hops, cost_legs, onward_bands, polyline, segs, cursor


def _feeder_leg(
    a: StopNode,
    b: StopNode,
    label_suffix: str,
    wait_min: float,
    luggage_mode: bool,
    night_safety: bool,
    road_legs: LegLookup,
    weather: WeatherSnapshot | None = None,
    depart_dt: datetime | None = None,
) -> tuple[LegSpec, list[RideCheapQuote]] | None:
    d_km, dur_road, delay, pts = lookup_leg_metrics(a, b, road_legs, bus_factor=1.0)
    if d_km < 0.15:
        return None
    if d_km < 1.2:
        walk_min = round(max(2.5, (d_km / 4.8) * 60.0), 1)
        walk_m = max(150, int(round(d_km * 1000)))
        return (
            LegSpec(
                from_node=a,
                to_node=b,
                mode="walk",
                label=f"Walk {label_suffix}",
                distance_km=d_km,
                duration_min=walk_min,
                delay_min=0.0,
                wait_min=0.0,
                wait_pad_high=2,
                fare_inr=0.0,
                fare_band=(0.0, 0.0),
                points=pts,
                instructions=(f"Walk {walk_m} m toward {b.name}",),
            ),
            [],
        )
    if d_km > 40.0:
        bus_fare, bus_mode = estimate_bus_fare(d_km)
        bus_dur = round(max(dur_road * 1.15, d_km * 1.35), 1)
        spread = max(15.0, round(bus_fare * 0.14))
        return (
            LegSpec(
                from_node=a,
                to_node=b,
                mode=bus_mode,
                label=f"Express Bus / Shuttle {label_suffix}",
                distance_km=d_km,
                duration_min=bus_dur,
                delay_min=delay,
                wait_min=wait_min,
                wait_pad_high=8,
                fare_inr=bus_fare,
                fare_band=(max(25.0, bus_fare - spread), bus_fare + spread),
                points=pts,
            ),
            [],
        )
    quotes = estimate_ridecheap_quotes(
        a,
        b,
        d_km,
        dur_road,
        luggage_mode=luggage_mode,
        night_safety=night_safety,
        weather=weather,
        depart_dt=depart_dt,
    )
    q = quotes[0]
    return (
        LegSpec(
            from_node=a,
            to_node=b,
            mode=q.vehicle_type,
            label=f"{q.provider} {label_suffix}",
            distance_km=d_km,
            duration_min=q.estimated_duration_min,
            delay_min=delay,
            wait_min=wait_min,
            wait_pad_high=3,
            fare_inr=q.estimated_fare_inr,
            fare_band=q.fare_band_inr,
            points=pts,
        ),
        quotes,
    )


def _metro_corridor_polyline(
    hub_a: TransitHub,
    hub_b: TransitHub,
    metro_hubs: tuple[TransitHub, ...],
) -> list[tuple[float, float]]:
    """Thread intermediate Metro stations along the corridor for crisp track geometry."""
    d_total = max(0.5, dist_km(hub_a.lat, hub_a.lon, hub_b.lat, hub_b.lon))
    mids: list[tuple[float, tuple[float, float]]] = []
    for st in metro_hubs:
        if st.id in {hub_a.id, hub_b.id}:
            continue
        da = dist_km(hub_a.lat, hub_a.lon, st.lat, st.lon)
        db = dist_km(st.lat, st.lon, hub_b.lat, hub_b.lon)
        if da + db <= d_total * 1.12 and da > 0.3 and db > 0.3:
            mids.append((da, (st.lat, st.lon)))
    mids.sort(key=lambda item: item[0])
    if not mids:
        return arc_points(hub_a.lat, hub_a.lon, hub_b.lat, hub_b.lon, 18)
    return [(hub_a.lat, hub_a.lon), *[pt for _, pt in mids], (hub_b.lat, hub_b.lon)]


def _urban_rail_wait_min(base_dt: datetime, default_wait: float) -> tuple[float, bool]:
    """Return realistic wait minutes accounting for 23:30–05:30 night closure."""
    mod = base_dt.hour * 60 + base_dt.minute
    if 330 <= mod <= 1410:
        return default_wait, False
    wait = (330 - mod) % 1440
    return float(max(default_wait, wait)), True


def _rail_wait_min(
    departure_str: str | None,
    station_arrive_dt: datetime,
    default_wait: float = 35.0,
) -> float:
    if not departure_str:
        return default_wait
    wait = minutes_until_departure(departure_str, station_arrive_dt, min_buffer_min=20.0)
    if wait is None:
        return default_wait
    return round(min(1440.0, max(20.0, wait)), 1)


def _rank_flights_for_time(
    offers: list[LiveFlightOffer],
    base_dt: datetime,
    airport_transfer_min: float = 30.0,
) -> list[tuple[LiveFlightOffer, float]]:
    """Order live flights by departure feasibility after airport check-in & compute wait."""
    ready_dt = base_dt + timedelta(minutes=airport_transfer_min + 90.0)
    ranked: list[tuple[int, float, LiveFlightOffer, float]] = []
    for offer in offers:
        wait_min = 90.0
        missed = 0
        if offer.departure_iso:
            try:
                dep_parsed = datetime.fromisoformat(offer.departure_iso.replace("Z", "+00:00"))
                if dep_parsed.tzinfo is None and base_dt.tzinfo is not None:
                    dep_parsed = dep_parsed.replace(tzinfo=base_dt.tzinfo)
                elif dep_parsed.tzinfo is not None and base_dt.tzinfo is not None:
                    dep_parsed = dep_parsed.astimezone(base_dt.tzinfo)
                delta_min = (dep_parsed - ready_dt).total_seconds() / 60.0
                if delta_min < 0:
                    missed = 1
                    wait_min = 120.0
                elif 0 <= delta_min <= 1440.0:
                    wait_min = round(90.0 + delta_min, 1)
            except ValueError:
                pass
        ranked.append((missed, offer.duration_min + wait_min * 0.5, offer, wait_min))
    ranked.sort(key=lambda item: (item[0], item[1], item[2].price_inr))
    return [(item[2], item[3]) for item in ranked]


def _estimate_train_fare_band(rail_km: float, train_type: str = "") -> tuple[float, float]:
    tp = train_type.strip().upper()
    if tp in {"VB", "RAJ", "SHT", "DRNT"}:
        low_r = round(max(320.0, rail_km * 1.30))
        high_r = round(max(low_r + 220.0, rail_km * 2.15))
        return float(low_r), float(high_r)
    if tp in {"PASS", "MEMU", "DEMU", "SUB"}:
        low_r = round(max(20.0, rail_km * 0.22))
        high_r = round(max(low_r + 25.0, rail_km * 0.45))
        return float(low_r), float(high_r)
    low_r = round(max(95.0, rail_km * 0.45))
    high_r = round(max(low_r + 120.0, rail_km * 1.45))
    return float(low_r), float(high_r)


def _build_hub_chain_option(
    opt_id: str,
    name: str,
    primary_mode: Literal["metro", "mmts", "train", "airplane", "ship"],
    strategy: Literal["metro_rail", "mmts_rail", "train", "airplane", "ship"],
    origin_node: StopNode,
    hub_a: TransitHub,
    hub_b: TransitHub,
    dest_node: StopNode,
    core_label: str,
    core_dist_km: float,
    core_dur_min: float,
    core_wait_min: float,
    core_fare_inr: float,
    core_band_inr: tuple[float, float],
    req: OptimizeRequest,
    base_dt: datetime,
    road_legs: LegLookup,
    notes: str,
    core_points: list[tuple[float, float]] | None = None,
    data_authenticity: Literal[
        "Verified GTFS",
        "Live Transit API",
        "Live Airline API",
        "Open Dataset Timetable",
        "Live Road + Tariff",
        "Hub-Anchored Estimate",
    ] = "Hub-Anchored Estimate",
    weather: WeatherSnapshot | None = None,
    core_sched_dep_hhmm: str = "",
    core_sched_arr_hhmm: str = "",
) -> tuple[RouteOption, list[StopNode]]:
    node_a, node_b = hub_to_stop(hub_a), hub_to_stop(hub_b)
    legs: list[LegSpec] = []
    first_quotes: list[RideCheapQuote] = []
    last_quotes: list[RideCheapQuote] = []

    first = _feeder_leg(
        origin_node,
        node_a,
        f"to {hub_a.code}",
        4.0,
        req.luggage_mode,
        req.night_safety,
        road_legs,
        weather=weather,
        depart_dt=base_dt,
    )
    if first is not None:
        legs.append(first[0])
        first_quotes = first[1]

    legs.append(
        LegSpec(
            from_node=node_a,
            to_node=node_b,
            mode=primary_mode,
            label=core_label,
            distance_km=core_dist_km,
            duration_min=core_dur_min,
            delay_min=0.0,
            wait_min=core_wait_min,
            wait_pad_high=12,
            fare_inr=core_fare_inr,
            fare_band=core_band_inr,
            points=core_points or arc_points(node_a.lat, node_a.lon, node_b.lat, node_b.lon, 24),
            sched_dep_hhmm=core_sched_dep_hhmm,
            sched_arr_hhmm=core_sched_arr_hhmm,
        )
    )

    first_dur = (first[0].wait_min + first[0].duration_min) if first is not None else 0.0
    last_mile_dt = base_dt + timedelta(minutes=first_dur + core_wait_min + core_dur_min)
    last = _feeder_leg(
        node_b,
        dest_node,
        "to Destination",
        5.0,
        req.luggage_mode,
        req.night_safety,
        road_legs,
        weather=weather,
        depart_dt=last_mile_dt,
    )
    if last is not None:
        legs.append(last[0])
        last_quotes = last[1]

    hops, cost_legs, onward_bands, polyline, _, cursor = assemble_hop_chain(
        legs, base_dt, req.mahalakshmi_eligible
    )
    stop_ids = [hops[0].from_id, *[h.to_id for h in hops]]
    drop_quotes = last_quotes or first_quotes
    drop_stop = node_b if last_quotes else origin_node
    cost = build_cost_breakdown(0.0, cost_legs, req.mahalakshmi_eligible, onward_bands)

    return (
        RouteOption(
            id=opt_id,
            name=name,
            primary_mode=primary_mode,
            strategy=strategy,
            stops=stop_ids,
            polyline=polyline,
            expected_duration_min=round(cursor, 1),
            duration_range_min=total_duration_range(hops),
            meat_min=round(cursor + 5.0, 1),
            minutes_saved_vs_baseline=0.0,
            catch_probability=0.92 if primary_mode in {"metro", "mmts", "airplane"} else 0.88,
            cost=cost,
            hops=hops,
            drop_stop_id=drop_stop.id if drop_quotes else None,
            drop_stop_name=drop_stop.name if drop_quotes else None,
            drop_ridecheap=drop_quotes[0] if drop_quotes else None,
            drop_ridecheap_options=drop_quotes,
            drop_ridecheap_groups=(group_ridecheap_by_category(drop_quotes) if drop_quotes else []),
            data_authenticity=data_authenticity,
            notes=notes,
        ),
        [node_a, node_b],
    )


def _metro_brand(hub_id: str) -> str:
    if hub_id.startswith("M_DEL"):
        return "Delhi Metro"
    if hub_id.startswith("M_BOM"):
        return "Mumbai Metro"
    if hub_id.startswith("M_BLR"):
        return "Namma Metro"
    if hub_id.startswith("M_MAA"):
        return "Chennai Metro"
    if hub_id.startswith("M_CCU"):
        return "Kolkata Metro"
    if hub_id.startswith("M_PNQ"):
        return "Pune Metro"
    if hub_id.startswith("M_COK"):
        return "Kochi Metro"
    if hub_id.startswith("M_AMD"):
        return "Ahmedabad Metro"
    if hub_id.startswith("M_JAI"):
        return "Jaipur Metro"
    if hub_id.startswith("M_NGP"):
        return "Nagpur Metro"
    if hub_id.startswith("M_LKO"):
        return "Lucknow Metro"
    return "Hyderabad Metro"


def add_multimodal_options(
    req: OptimizeRequest,
    origin_node: StopNode,
    dest_node: StopNode,
    direct_km: float,
    weather: WeatherSnapshot,
    base_dt: datetime,
    road_legs: LegLookup | None = None,
    transit_routes: list[LiveRoadRoute] | None = None,
    rail_hubs: tuple[TransitHub, ...] | None = None,
    airport_hubs: tuple[TransitHub, ...] | None = None,
    major_airport_ids: frozenset[str] | None = None,
    metro_hubs: tuple[TransitHub, ...] | None = None,
    live_flights: dict[tuple[str, str], list[LiveFlightOffer]] | None = None,
) -> tuple[list[RouteOption], list[StopNode]]:
    """Generate dynamic nationwide Metro, MMTS, Express Train, Flight, Ship & Live Transit."""
    _ = weather
    legs_map = road_legs or {}
    r_hubs = rail_hubs or get_rail_hubs(major_only=True)
    a_hubs = airport_hubs or get_airport_hubs()
    m_air_ids = major_airport_ids or get_major_gateway_airport_ids()
    m_hubs = metro_hubs or METRO_HUBS
    flights_map = live_flights or {}
    opts: list[RouteOption] = []
    extra_stops: list[StopNode] = []

    if 1.5 <= direct_km <= 55.0:
        m_a = nearest_hub(origin_node.lat, origin_node.lon, m_hubs, 18.0)
        m_b = nearest_hub(dest_node.lat, dest_node.lon, m_hubs, 18.0)
        if (
            m_a
            and m_b
            and m_a[0].id != m_b[0].id
            and _metro_brand(m_a[0].id) == _metro_brand(m_b[0].id)
        ):
            m_km = dist_km(m_a[0].lat, m_a[0].lon, m_b[0].lat, m_b[0].lon)
            if 1.5 <= m_km <= 55.0:
                brand = _metro_brand(m_a[0].id)
                m_track_km = round(max(2.0, m_km * 1.24), 1)
                lines_a = {ln for ln in m_a[0].line.split(",") if ln}
                lines_b = {ln for ln in m_b[0].line.split(",") if ln}
                needs_interchange = bool(lines_a and lines_b and not (lines_a & lines_b))
                xfer_pen = 4.5 if needs_interchange else 0.0
                fare = float(min(75, max(12, round(10 + m_track_km * 2.8))))
                m_wait, m_closed = _urban_rail_wait_min(base_dt, 6.0)
                xfer_note = " (with line interchange)" if needs_interchange else ""
                m_note = (
                    "Night closure (23:30–05:30): resumes at 05:30 AM."
                    if m_closed
                    else f"Traffic-free city metro corridor{xfer_note} + feeder ride."
                )
                opt, st = _build_hub_chain_option(
                    "metro_rail",
                    f"{brand} ({m_a[0].code} → {m_b[0].code})",
                    "metro",
                    "metro_rail",
                    origin_node,
                    m_a[0],
                    m_b[0],
                    dest_node,
                    f"{brand} ({m_a[0].code} → {m_b[0].code})",
                    m_track_km,
                    round(max(8.0, m_track_km * 1.85 + xfer_pen), 1),
                    m_wait,
                    fare,
                    (max(10.0, round(fare * 0.9)), min(75.0, fare + 5.0)),
                    req,
                    base_dt,
                    legs_map,
                    m_note,
                    core_points=_metro_corridor_polyline(m_a[0], m_b[0], m_hubs),
                    weather=weather,
                )
                opts.append(opt)
                extra_stops.extend(st)

    if 2.0 <= direct_km <= 45.0:
        mm_a = nearest_hub(origin_node.lat, origin_node.lon, MMTS_HUBS, 12.0)
        mm_b = nearest_hub(dest_node.lat, dest_node.lon, MMTS_HUBS, 12.0)
        if mm_a and mm_b and mm_a[0].id != mm_b[0].id:
            mm_km = max(3.0, dist_km(mm_a[0].lat, mm_a[0].lon, mm_b[0].lat, mm_b[0].lon))
            mm_track_km = round(max(3.0, mm_km * 1.22), 1)
            mm_station_dt = base_dt + timedelta(minutes=6.0)
            real_mmts = find_real_mmts_between(mm_a[0].code, mm_b[0].code, depart_dt=mm_station_dt)
            if real_mmts:
                mm_t = real_mmts[0]
                mm_wait_val = minutes_until_departure(
                    mm_t.departure, mm_station_dt, min_buffer_min=4.0
                )
                mm_wait = round(
                    min(240.0, max(4.0, mm_wait_val if mm_wait_val is not None else 18.0)), 1
                )
                mm_dur = mm_t.duration_min
                mm_track_km = mm_t.distance_km
                mm_title = f"MMTS #{mm_t.number} ({mm_a[0].code} → {mm_b[0].code})"
                mm_core = f"SCR MMTS #{mm_t.number} ({mm_t.departure} → {mm_t.arrival})"
                mm_note = (
                    f"DataMeet SCR MMTS schedule #{mm_t.number} "
                    f"({mm_t.departure}–{mm_t.arrival}) + feeder."
                )
                mm_auth: Literal["Open Dataset Timetable", "Hub-Anchored Estimate"] = (
                    "Open Dataset Timetable"
                )
                mm_sched_dep = mm_t.departure
                mm_sched_arr = mm_t.board_arrival
            else:
                mm_sched_dep = ""
                mm_sched_arr = ""
                mod = base_dt.hour * 60 + base_dt.minute
                is_closed = 30 <= mod < 270
                if is_closed:
                    mm_wait = float(270 - mod)
                elif (480 <= mod <= 660) or (1020 <= mod <= 1200):
                    mm_wait = (
                        18.0 if mm_a[0].line == "phase1" and mm_b[0].line == "phase1" else 40.0
                    )
                else:
                    mm_wait = (
                        35.0 if mm_a[0].line == "phase1" and mm_b[0].line == "phase1" else 55.0
                    )
                mm_dur = round(max(10.0, mm_track_km * 1.85), 1)
                mm_title = f"MMTS Suburban Train ({mm_a[0].code} → {mm_b[0].code})"
                mm_core = f"SCR MMTS Local ({mm_a[0].code} → {mm_b[0].code})"
                mm_note = (
                    "Night closure (00:30–04:30): first MMTS departs 04:30 AM."
                    if is_closed
                    else "Estimated SCR MMTS corridor + feeder ride (verify live NTES headway)."
                )
                mm_auth = "Hub-Anchored Estimate"
            opt, st = _build_hub_chain_option(
                "mmts_rail",
                mm_title,
                "mmts",
                "mmts_rail",
                origin_node,
                mm_a[0],
                mm_b[0],
                dest_node,
                mm_core,
                mm_track_km,
                mm_dur,
                mm_wait,
                10.0,
                (5.0, 20.0),
                req,
                base_dt,
                legs_map,
                mm_note,
                data_authenticity=mm_auth,
                weather=weather,
                core_sched_dep_hhmm=mm_sched_dep,
                core_sched_arr_hhmm=mm_sched_arr,
            )
            opts.append(opt)
            extra_stops.extend(st)

    if direct_km >= 75.0:
        r_a = best_enroute_hub(
            origin_node.lat,
            origin_node.lon,
            dest_node.lat,
            dest_node.lon,
            r_hubs,
            260.0,
            side="origin",
        )
        r_b = best_enroute_hub(
            origin_node.lat,
            origin_node.lon,
            dest_node.lat,
            dest_node.lon,
            r_hubs,
            260.0,
            side="dest",
        )
        if r_a and r_b and r_a[0].id != r_b[0].id:
            _, fm_road_dur, _, _ = lookup_leg_metrics(
                origin_node, hub_to_stop(r_a[0]), legs_map, bus_factor=1.0
            )
            first_mile_min = max(10.0, fm_road_dur)
            station_arr_dt = base_dt + timedelta(minutes=first_mile_min)
            real_trains = find_real_trains_between(
                r_a[0].lat,
                r_a[0].lon,
                r_b[0].lat,
                r_b[0].lon,
                r_a[0].code,
                r_b[0].code,
                limit=4,
                depart_dt=station_arr_dt,
            )
            if not real_trains:
                orig_cands = [(r_a[0], r_a[1])] + [
                    (h, d)
                    for h, d in top_hubs(origin_node.lat, origin_node.lon, r_hubs, 45.0, limit=6)
                    if h.id != r_a[0].id
                ]
                dest_cands = [(r_b[0], r_b[1])] + [
                    (h, d)
                    for h, d in top_hubs(dest_node.lat, dest_node.lon, r_hubs, 55.0, limit=6)
                    if h.id != r_b[0].id
                ]
                pair_cands: list[tuple[float, TransitHub, TransitHub]] = []
                for alt_ra, d_ra in orig_cands[:6]:
                    for alt_rb, d_rb in dest_cands[:6]:
                        if alt_ra.id == alt_rb.id or (
                            alt_ra.id == r_a[0].id and alt_rb.id == r_b[0].id
                        ):
                            continue
                        if dist_km(alt_ra.lat, alt_ra.lon, alt_rb.lat, alt_rb.lon) < 25.0:
                            continue
                        pair_cands.append((d_ra + d_rb, alt_ra, alt_rb))
                pair_cands.sort(key=lambda item: item[0])
                for _, alt_ra, alt_rb in pair_cands[:20]:
                    _, alt_fm_dur, _, _ = lookup_leg_metrics(
                        origin_node, hub_to_stop(alt_ra), legs_map, bus_factor=1.0
                    )
                    alt_arr_dt = base_dt + timedelta(minutes=max(10.0, alt_fm_dur))
                    alt_trains = find_real_trains_between(
                        alt_ra.lat,
                        alt_ra.lon,
                        alt_rb.lat,
                        alt_rb.lon,
                        alt_ra.code,
                        alt_rb.code,
                        limit=4,
                        depart_dt=alt_arr_dt,
                    )
                    if alt_trains:
                        r_a = (
                            alt_ra,
                            dist_km(origin_node.lat, origin_node.lon, alt_ra.lat, alt_ra.lon),
                        )
                        r_b = (
                            alt_rb,
                            dist_km(dest_node.lat, dest_node.lon, alt_rb.lat, alt_rb.lon),
                        )
                        station_arr_dt = alt_arr_dt
                        real_trains = alt_trains
                        break
            # Only emit train routes backed by actual DataMeet timetable entries.
            # Never fabricate a direct train when no scheduled service connects A -> B.
            train_entries = real_trains[:3]
            for t_idx, mt in enumerate(train_entries):
                rail_km = mt.distance_km
                if rail_km < 25.0:
                    continue
                is_origin_start = mt.from_code == r_a[0].code
                low_r, high_r = _estimate_train_fare_band(rail_km, mt.train_type)
                t_dur = mt.duration_min
                t_wait = (
                    _rail_wait_min(mt.departure, station_arr_dt, 35.0)
                    if is_origin_start or mt.halt_verified
                    else 35.0
                )
                tp_up = mt.train_type.strip().upper()
                rail_label = (
                    "Passenger Train"
                    if tp_up in {"PASS", "MEMU", "DEMU", "SUB"}
                    else "Express Train"
                )
                t_label = f"{mt.name} #{mt.number} ({r_a[0].code} → {r_b[0].code})"
                t_title = f"{rail_label} ({r_a[0].code} → {r_b[0].code}) · #{mt.number}"
                t_note = (
                    f"DataMeet Rail timetable #{mt.number} "
                    f"({mt.board_code or mt.from_code} {mt.departure} → "
                    f"{mt.alight_code or mt.to_code} {mt.arrival}) + station transfers."
                    if mt.halt_verified or (is_origin_start and mt.to_code == r_b[0].code)
                    else (
                        f"DataMeet Rail #{mt.number} ({mt.from_code}→{mt.to_code} corridor) — "
                        f"verify exact halt & departure time at {r_a[0].code} on IRCTC/NTES."
                    )
                )
                opt_id = "express_train" if t_idx == 0 else f"express_train_alt_{t_idx}"
                opt, st = _build_hub_chain_option(
                    opt_id,
                    t_title,
                    "train",
                    "train",
                    origin_node,
                    r_a[0],
                    r_b[0],
                    dest_node,
                    t_label,
                    rail_km,
                    t_dur,
                    t_wait,
                    float(round((low_r + high_r) / 2.0)),
                    (low_r, high_r),
                    req,
                    base_dt,
                    legs_map,
                    t_note,
                    core_points=mt.points,
                    data_authenticity="Open Dataset Timetable",
                    weather=weather,
                    core_sched_dep_hhmm=mt.departure if mt.halt_verified else "",
                    core_sched_arr_hhmm=mt.board_arrival if mt.halt_verified else "",
                )
                opts.append(opt)
                extra_stops.extend(st)

            # Composite Metro + Express Train path only when a real train exists
            m_orig = nearest_hub(origin_node.lat, origin_node.lon, m_hubs, 15.0)
            m_rail = nearest_hub(r_a[0].lat, r_a[0].lon, m_hubs, 6.0)
            if (
                train_entries
                and m_orig
                and m_rail
                and m_orig[0].id != m_rail[0].id
                and _metro_brand(m_orig[0].id) == _metro_brand(m_rail[0].id)
            ):
                mt0 = train_entries[0]
                rail_km0 = mt0.distance_km
                if rail_km0 >= 60.0:
                    m_km0 = max(
                        2.0,
                        dist_km(m_orig[0].lat, m_orig[0].lon, m_rail[0].lat, m_rail[0].lon),
                    )
                    m_fare0 = float(min(60, max(15, round(10 + m_km0 * 2.5))))
                    low_r0, high_r0 = _estimate_train_fare_band(rail_km0, mt0.train_type)
                    r_dur0 = mt0.duration_min
                    n_m_o, n_m_r = hub_to_stop(m_orig[0]), hub_to_stop(m_rail[0])
                    n_r_a, n_r_b = hub_to_stop(r_a[0]), hub_to_stop(r_b[0])
                    c_legs: list[LegSpec] = []
                    f_m = _feeder_leg(
                        origin_node,
                        n_m_o,
                        f"to {m_orig[0].code}",
                        3.0,
                        req.luggage_mode,
                        req.night_safety,
                        legs_map,
                        weather=weather,
                        depart_dt=base_dt,
                    )
                    if f_m is not None:
                        c_legs.append(f_m[0])
                    c_legs.append(
                        LegSpec(
                            n_m_o,
                            n_m_r,
                            "metro",
                            f"{_metro_brand(m_orig[0].id)} ({m_orig[0].code} → {r_a[0].code})",
                            m_km0,
                            round(max(8.0, m_km0 * 1.9), 1),
                            0.0,
                            5.0,
                            4,
                            m_fare0,
                            (max(10.0, m_fare0 - 5.0), m_fare0 + 5.0),
                            _metro_corridor_polyline(m_orig[0], m_rail[0], m_hubs),
                        )
                    )
                    mt_title = f"{mt0.name} #{mt0.number}"
                    mt0_wait = (
                        _rail_wait_min(mt0.departure, station_arr_dt, 25.0)
                        if mt0.from_code == r_a[0].code
                        else 30.0
                    )
                    c_legs.append(
                        LegSpec(
                            n_r_a,
                            n_r_b,
                            "train",
                            mt_title,
                            rail_km0,
                            r_dur0,
                            0.0,
                            mt0_wait,
                            10,
                            float(round((low_r0 + high_r0) / 2.0)),
                            (low_r0, high_r0),
                            mt0.points,
                            sched_dep_hhmm=mt0.departure if mt0.halt_verified else "",
                            sched_arr_hhmm=mt0.board_arrival if mt0.halt_verified else "",
                        )
                    )
                    arr_after_rail = base_dt + timedelta(
                        minutes=(f_m[0].wait_min + f_m[0].duration_min if f_m else 0.0)
                        + 5.0
                        + max(8.0, m_km0 * 1.9)
                        + mt0_wait
                        + r_dur0
                    )
                    f_d = _feeder_leg(
                        n_r_b,
                        dest_node,
                        "to Destination",
                        5.0,
                        req.luggage_mode,
                        req.night_safety,
                        legs_map,
                        weather=weather,
                        depart_dt=arr_after_rail,
                    )
                    if f_d is not None:
                        c_legs.append(f_d[0])
                    chops, ccl, cob, cpoly, _, ccur = assemble_hop_chain(
                        c_legs, base_dt, req.mahalakshmi_eligible
                    )
                    mt_name = f"Metro + Train ({m_orig[0].code} → {r_a[0].code} → {r_b[0].code})"
                    opts.append(
                        RouteOption(
                            id="metro_plus_train",
                            name=mt_name,
                            primary_mode="train",
                            strategy="train",
                            stops=[chops[0].from_id, *[h.to_id for h in chops]],
                            polyline=cpoly,
                            expected_duration_min=round(ccur, 1),
                            duration_range_min=total_duration_range(chops),
                            meat_min=round(ccur + 6.0, 1),
                            minutes_saved_vs_baseline=0.0,
                            catch_probability=0.90,
                            cost=build_cost_breakdown(0.0, ccl, req.mahalakshmi_eligible, cob),
                            hops=chops,
                            data_authenticity="Open Dataset Timetable",
                            notes="Uses traffic-free city Metro to reach the rail terminus.",
                        )
                    )
                    extra_stops.extend([n_m_o, n_m_r, n_r_a, n_r_b])

        # Connecting Superfast Rail + Express Bus via major junction (when distinct from r_b)
        if direct_km >= 180.0 and r_a:
            for r_gw, d_gw in top_hubs(dest_node.lat, dest_node.lon, r_hubs, 260.0, limit=3):
                if r_b and r_gw.id == r_b[0].id:
                    continue
                if r_gw.id == r_a[0].id or d_gw < 15.0:
                    continue
                mt_gw_list = find_real_trains_between(
                    r_a[0].lat,
                    r_a[0].lon,
                    r_gw.lat,
                    r_gw.lon,
                    r_a[0].code,
                    r_gw.code,
                    depart_dt=station_arr_dt,
                )
                if not mt_gw_list:
                    continue
                mt_gw = mt_gw_list[0]
                gw_km = mt_gw.distance_km
                if gw_km < 60.0:
                    continue
                low_g, high_g = _estimate_train_fare_band(gw_km, mt_gw.train_type)
                gw_dur = mt_gw.duration_min
                gw_wait = (
                    _rail_wait_min(mt_gw.departure, station_arr_dt, 30.0)
                    if mt_gw.from_code == r_a[0].code
                    else 35.0
                )
                gw_lbl = f"{mt_gw.name} #{mt_gw.number} ({r_a[0].code} → {r_gw.code})"
                opt_g, st_g = _build_hub_chain_option(
                    f"rail_gateway_{r_gw.code.lower()}",
                    f"Train + Bus via {r_gw.name.split(' (')[0]} ({r_a[0].code} → {r_gw.code})",
                    "train",
                    "train",
                    origin_node,
                    r_a[0],
                    r_gw,
                    dest_node,
                    gw_lbl,
                    gw_km,
                    gw_dur,
                    gw_wait,
                    float(round((low_g + high_g) / 2.0)),
                    (float(low_g), float(high_g)),
                    req,
                    base_dt,
                    legs_map,
                    (
                        f"DataMeet Rail #{mt_gw.number} ({mt_gw.from_code}→{mt_gw.to_code}) "
                        f"to {r_gw.name} + onward road transfer."
                    ),
                    core_points=mt_gw.points,
                    data_authenticity="Open Dataset Timetable",
                    weather=weather,
                    core_sched_dep_hhmm=mt_gw.departure if mt_gw.halt_verified else "",
                    core_sched_arr_hhmm=mt_gw.board_arrival if mt_gw.halt_verified else "",
                )
                opts.append(opt_g)
                extra_stops.extend(st_g)
                break

    if direct_km >= 280.0:
        a_a = best_enroute_hub(
            origin_node.lat,
            origin_node.lon,
            dest_node.lat,
            dest_node.lon,
            a_hubs,
            280.0,
            side="origin",
        )
        a_b = best_enroute_hub(
            origin_node.lat,
            origin_node.lon,
            dest_node.lat,
            dest_node.lon,
            a_hubs,
            280.0,
            side="dest",
        )
        added_air_pair: tuple[str, str] | None = None
        if a_a and a_b and a_a[0].id != a_b[0].id:
            air_km = round(dist_km(a_a[0].lat, a_a[0].lon, a_b[0].lat, a_b[0].lon), 1)
            if air_km >= 180.0:
                added_air_pair = (a_a[0].id, a_b[0].id)
                pair_key = (a_a[0].code, a_b[0].code)
                api_queried = pair_key in flights_map
                f_list = flights_map.get(pair_key, [])
                ranked_flights: list[tuple[LiveFlightOffer | None, float]]
                if f_list:
                    ranked_flights = [
                        (o, w) for o, w in _rank_flights_for_time(f_list, base_dt)[:3]
                    ]
                elif not api_queried:
                    ranked_flights = [(None, 90.0)]
                else:
                    ranked_flights = []
                for f_idx, (live_f, f_wait) in enumerate(ranked_flights):
                    if live_f is not None:
                        f_dur = live_f.duration_min
                        if live_f.price_inr > 0:
                            f_fare = live_f.price_inr
                            f_band = (float(f_fare), float(round(f_fare * 1.15)))
                        else:
                            low_a = round(max(2900.0, 2200.0 + air_km * 1.9))
                            high_a = round(low_a * 1.55)
                            f_fare = float(round((low_a + high_a) / 2.0))
                            f_band = (float(low_a), float(high_a))
                        f_title = f"Flight {live_f.flight_code} ({a_a[0].code} → {a_b[0].code})"
                        stop_lbl = "non-stop" if live_f.stops == 0 else f"{live_f.stops} stop"
                        f_lbl = (
                            f"Live Flight {live_f.flight_code} ({a_a[0].code} → {a_b[0].code} "
                            f"· {stop_lbl})"
                        )
                        f_auth: Literal["Live Airline API", "Hub-Anchored Estimate"] = (
                            "Live Airline API"
                        )
                        dep_hhmm = live_f.departure_iso[11:16] or "--:--"
                        arr_hhmm = live_f.arrival_iso[11:16] or "--:--"
                        f_note = (
                            f"Live airline offer ({dep_hhmm} → {arr_hhmm}) "
                            "+ 90m check-in & transfers."
                        )
                    else:
                        low_a = round(max(2900.0, 2200.0 + air_km * 1.9))
                        high_a = round(low_a * 1.55)
                        f_dur = round(max(50.0, (air_km / 760.0) * 60.0 + 25.0), 1)
                        f_fare = float(round((low_a + high_a) / 2.0))
                        f_band = (float(low_a), float(high_a))
                        f_title = f"Flight ({a_a[0].code} → {a_b[0].code})"
                        f_lbl = (
                            f"Domestic Flight ({a_a[0].code} → {a_b[0].code} "
                            "+ 90m airport check-in)"
                        )
                        f_auth = "Hub-Anchored Estimate"
                        f_note = (
                            "Fastest air corridor with airport security buffer & cab transfers."
                        )
                    f_id = "domestic_flight" if f_idx == 0 else f"domestic_flight_alt_{f_idx}"
                    opt, st = _build_hub_chain_option(
                        f_id,
                        f_title,
                        "airplane",
                        "airplane",
                        origin_node,
                        a_a[0],
                        a_b[0],
                        dest_node,
                        f_lbl,
                        air_km,
                        f_dur,
                        f_wait,
                        f_fare,
                        f_band,
                        req,
                        base_dt,
                        legs_map,
                        f_note,
                        data_authenticity=f_auth,
                        weather=weather,
                        core_sched_dep_hhmm=(
                            live_f.departure_iso[11:16]
                            if live_f is not None and ":" in live_f.departure_iso[11:16]
                            else ""
                        ),
                    )
                    opts.append(opt)
                    extra_stops.extend(st)

        major_hubs = tuple(h for h in a_hubs if h.id in m_air_ids)
        g_a = (
            best_enroute_hub(
                origin_node.lat,
                origin_node.lon,
                dest_node.lat,
                dest_node.lon,
                major_hubs,
                320.0,
                side="origin",
            )
            or a_a
        )
        g_b = best_enroute_hub(
            origin_node.lat,
            origin_node.lon,
            dest_node.lat,
            dest_node.lon,
            major_hubs,
            320.0,
            side="dest",
        )
        if g_a and g_b and g_a[0].id != g_b[0].id and (g_a[0].id, g_b[0].id) != added_air_pair:
            gw_air_km = round(dist_km(g_a[0].lat, g_a[0].lon, g_b[0].lat, g_b[0].lon), 1)
            if gw_air_km >= 180.0:
                gw_pair_key = (g_a[0].code, g_b[0].code)
                gw_api_queried = gw_pair_key in flights_map
                gf_list = flights_map.get(gw_pair_key, [])
                if gf_list or not gw_api_queried:
                    ranked_gf = _rank_flights_for_time(gf_list, base_dt) if gf_list else []
                    live_gf, g_wait = ranked_gf[0] if ranked_gf else (None, 90.0)
                    if live_gf is not None:
                        g_dur = live_gf.duration_min
                        if live_gf.price_inr > 0:
                            g_fare = live_gf.price_inr
                            g_band = (float(g_fare), float(round(g_fare * 1.15)))
                        else:
                            low_ga = round(max(3100.0, 2200.0 + gw_air_km * 1.85))
                            high_ga = round(low_ga * 1.50)
                            g_fare = float(round((low_ga + high_ga) / 2.0))
                            g_band = (float(low_ga), float(high_ga))
                        g_title = (
                            f"Flight {live_gf.flight_code} + Express "
                            f"({g_a[0].code} → {g_b[0].code})"
                        )
                        g_lbl = (
                            f"Live Hub Flight {live_gf.flight_code} ({g_a[0].code} → {g_b[0].code})"
                        )
                        g_auth: Literal["Live Airline API", "Hub-Anchored Estimate"] = (
                            "Live Airline API"
                        )
                    else:
                        low_ga = round(max(3100.0, 2200.0 + gw_air_km * 1.85))
                        high_ga = round(low_ga * 1.50)
                        g_dur = round(max(50.0, (gw_air_km / 780.0) * 60.0 + 25.0), 1)
                        g_fare = float(round((low_ga + high_ga) / 2.0))
                        g_band = (float(low_ga), float(high_ga))
                        g_title = f"Flight + Express ({g_a[0].code} → {g_b[0].code})"
                        g_lbl = f"Hub Flight ({g_a[0].code} → {g_b[0].code} + 90m airport check-in)"
                        g_auth = "Hub-Anchored Estimate"
                    opt_ga, st_ga = _build_hub_chain_option(
                        f"flight_gw_{g_b[0].code.lower()}",
                        g_title,
                        "airplane",
                        "airplane",
                        origin_node,
                        g_a[0],
                        g_b[0],
                        dest_node,
                        g_lbl,
                        gw_air_km,
                        g_dur,
                        g_wait,
                        g_fare,
                        g_band,
                        req,
                        base_dt,
                        legs_map,
                        f"Major-airport corridor via {g_b[0].name} + highway shuttle.",
                        data_authenticity=g_auth,
                        weather=weather,
                        core_sched_dep_hhmm=(
                            live_gf.departure_iso[11:16]
                            if live_gf is not None and ":" in live_gf.departure_iso[11:16]
                            else ""
                        ),
                    )
                    opts.append(opt_ga)
                    extra_stops.extend(st_ga)

    _real_ferry_pairs: frozenset[frozenset[str]] = frozenset(
        {
            frozenset({"S_BOM", "S_MDW"}),
            frozenset({"S_BOM", "S_GOA"}),
            frozenset({"S_IXZ", "S_MAA"}),
            frozenset({"S_IXZ", "S_CCU"}),
            frozenset({"S_IXZ", "S_VSKP"}),
        }
    )
    s_a = nearest_hub(origin_node.lat, origin_node.lon, SHIP_PORTS, 80.0)
    s_b = nearest_hub(dest_node.lat, dest_node.lon, SHIP_PORTS, 80.0)
    if (
        s_a
        and s_b
        and s_a[0].id != s_b[0].id
        and frozenset({s_a[0].id, s_b[0].id}) in _real_ferry_pairs
    ):
        sea_km = round(dist_km(s_a[0].lat, s_a[0].lon, s_b[0].lat, s_b[0].lon) * 1.15, 1)
        if sea_km >= 15.0:
            low_s = round(max(350.0, sea_km * 4.5))
            high_s = round(max(low_s + 200.0, sea_km * 7.2))
            opt, st = _build_hub_chain_option(
                "coastal_ship",
                f"Ferry / Ship ({s_a[0].code} → {s_b[0].code})",
                "ship",
                "ship",
                origin_node,
                s_a[0],
                s_b[0],
                dest_node,
                f"Coastal Ferry / Ro-Ro ({s_a[0].code} → {s_b[0].code})",
                sea_km,
                round(max(35.0, (sea_km / 34.0) * 60.0), 1),
                30.0,
                float(round((low_s + high_s) / 2.0)),
                (float(low_s), float(high_s)),
                req,
                base_dt,
                legs_map,
                "Coastal ferry corridor between navigable ports.",
            )
            opts.append(opt)
            extra_stops.extend(st)

    dedup_transit: list[LiveRoadRoute] = []
    seen_tr_sigs: set[tuple[object, ...]] = set()
    for tr in transit_routes or []:
        if tr.distance_km < direct_km * 0.90:
            continue
        sig = (
            tuple(
                (s.line_name, s.from_stop, s.to_stop, round(s.distance_km, 1))
                for s in tr.transit_steps
            ),
            round(tr.distance_km, 1),
            round(tr.live_duration_min, 0),
        )
        if sig in seen_tr_sigs:
            continue
        seen_tr_sigs.add(sig)
        dedup_transit.append(tr)

    for idx, tr in enumerate(dedup_transit[:2]):
        if tr.transit_steps:
            g_legs: list[LegSpec] = []
            has_subway = any("subway" in s.vehicle_type for s in tr.transit_steps)
            has_rail = any(
                "rail" in s.vehicle_type or "train" in s.vehicle_type for s in tr.transit_steps
            )
            total_t_steps = max(1, sum(1 for s in tr.transit_steps if s.travel_mode == "TRANSIT"))
            per_step_fare = round(tr.fare_inr / total_t_steps, 1) if tr.fare_inr > 0 else 0.0
            step_cursor_dt = base_dt
            prev_arrival_iso = ""
            for s_idx, step in enumerate(tr.transit_steps):
                p0 = step.points[0] if step.points else (origin_node.lat, origin_node.lon)
                p1 = step.points[-1] if step.points else (dest_node.lat, dest_node.lon)
                s_from = (
                    origin_node
                    if s_idx == 0
                    else StopNode(
                        id=f"GT_{idx}_{s_idx}A",
                        name=step.from_stop,
                        lat=p0[0],
                        lon=p0[1],
                        role="transfer_hub",
                        modes=[step.vehicle_type.upper()],
                    )
                )
                s_to = (
                    dest_node
                    if s_idx == len(tr.transit_steps) - 1
                    else StopNode(
                        id=f"GT_{idx}_{s_idx}B",
                        name=step.to_stop,
                        lat=p1[0],
                        lon=p1[1],
                        role="transfer_hub",
                        modes=[step.vehicle_type.upper()],
                    )
                )
                v_mode = (
                    "metro"
                    if "subway" in step.vehicle_type
                    else (
                        "train"
                        if "rail" in step.vehicle_type or "train" in step.vehicle_type
                        else ("walk" if step.vehicle_type == "walk" else "bus")
                    )
                )
                s_fare = (
                    0.0
                    if v_mode == "walk"
                    else (
                        per_step_fare
                        if per_step_fare > 0
                        else estimate_bus_fare(step.distance_km)[0]
                    )
                )
                s_wait = 0.0 if v_mode == "walk" else 4.0
                if v_mode != "walk" and step.departure_iso:
                    try:
                        dep_dt = datetime.fromisoformat(step.departure_iso.replace("Z", "+00:00"))
                        if dep_dt.tzinfo is None and step_cursor_dt.tzinfo is not None:
                            dep_dt = dep_dt.replace(tzinfo=step_cursor_dt.tzinfo)
                        if prev_arrival_iso:
                            prev_dt = datetime.fromisoformat(
                                prev_arrival_iso.replace("Z", "+00:00")
                            )
                            if prev_dt.tzinfo is None and dep_dt.tzinfo is not None:
                                prev_dt = prev_dt.replace(tzinfo=dep_dt.tzinfo)
                            diff_min = (dep_dt - prev_dt).total_seconds() / 60.0
                            if 1.0 <= diff_min <= 90.0:
                                s_wait = round(diff_min, 1)
                        else:
                            diff_min = (dep_dt - step_cursor_dt).total_seconds() / 60.0
                            if 1.0 <= diff_min <= 45.0:
                                s_wait = round(diff_min, 1)
                    except ValueError:
                        pass
                if step.arrival_iso:
                    prev_arrival_iso = step.arrival_iso
                elif prev_arrival_iso:
                    try:
                        prev_dt = datetime.fromisoformat(prev_arrival_iso.replace("Z", "+00:00"))
                        prev_arrival_iso = (
                            prev_dt + timedelta(minutes=s_wait + step.duration_min)
                        ).isoformat()
                    except ValueError:
                        pass
                step_cursor_dt = step_cursor_dt + timedelta(minutes=s_wait + step.duration_min)
                g_legs.append(
                    LegSpec(
                        from_node=s_from,
                        to_node=s_to,
                        mode=v_mode,
                        label=f"{step.line_name} ({step.from_stop} → {step.to_stop})"
                        if v_mode != "walk"
                        else f"Walk to {step.to_stop}",
                        distance_km=step.distance_km,
                        duration_min=step.duration_min,
                        delay_min=0.0,
                        wait_min=s_wait,
                        wait_pad_high=5,
                        fare_inr=s_fare,
                        fare_band=(s_fare, round(s_fare * 1.15)) if s_fare > 0 else (0.0, 0.0),
                        points=step.points,
                    )
                )
            hops, cost_legs, onward_bands, polyline, _, cursor = assemble_hop_chain(
                g_legs, base_dt, req.mahalakshmi_eligible
            )
            p_mode: Literal["metro", "train", "bus"] = (
                "metro" if has_subway else ("train" if has_rail else "bus")
            )
            opts.append(
                RouteOption(
                    id=f"google_transit_{idx}",
                    name=f"Live Transit ({tr.summary})",
                    primary_mode=p_mode,
                    strategy=(
                        "metro_rail" if has_subway else ("train" if has_rail else "direct_lateral")
                    ),
                    stops=[hops[0].from_id, *[h.to_id for h in hops]],
                    polyline=polyline,
                    expected_duration_min=round(cursor, 1),
                    duration_range_min=total_duration_range(hops),
                    meat_min=round(cursor + 4.0, 1),
                    minutes_saved_vs_baseline=0.0,
                    catch_probability=0.92,
                    cost=build_cost_breakdown(
                        0.0, cost_legs, req.mahalakshmi_eligible, onward_bands
                    ),
                    hops=hops,
                    data_authenticity="Live Transit API",
                    notes="Live Google Routes TRANSIT schedule, line names & stops.",
                )
            )
            continue
        fare, mode = estimate_bus_fare(tr.distance_km)
        leg = LegSpec(
            from_node=origin_node,
            to_node=dest_node,
            mode=mode,
            label=f"Google Live Transit ({tr.summary})",
            distance_km=tr.distance_km,
            duration_min=tr.live_duration_min,
            delay_min=0.0,
            wait_min=8.0,
            wait_pad_high=6,
            fare_inr=tr.fare_inr if tr.fare_inr > 0 else fare,
            fare_band=(
                (tr.fare_inr, round(tr.fare_inr * 1.15))
                if tr.fare_inr > 0
                else (max(15.0, fare * 0.85), round(fare * 1.15))
            ),
            points=tr.points,
        )
        hops, cost_legs, onward_bands, polyline, _, cursor = assemble_hop_chain(
            [leg], base_dt, req.mahalakshmi_eligible
        )
        opts.append(
            RouteOption(
                id=f"google_transit_{idx}",
                name=f"Live Transit ({tr.summary})",
                primary_mode="bus",
                strategy="direct_lateral",
                stops=[origin_node.id, dest_node.id],
                polyline=polyline,
                expected_duration_min=round(cursor, 1),
                duration_range_min=total_duration_range(hops),
                meat_min=round(cursor + 4.0, 1),
                minutes_saved_vs_baseline=0.0,
                catch_probability=0.90,
                cost=build_cost_breakdown(0.0, cost_legs, req.mahalakshmi_eligible, onward_bands),
                hops=hops,
                data_authenticity="Live Transit API",
                notes="Live Google Routes TRANSIT schedule & geometry.",
            )
        )

    return opts, extra_stops


def _candidate_city_bus_hubs(
    origin_node: StopNode,
    dest_node: StopNode,
    bus_hubs: tuple[TransitHub, ...] | None = None,
) -> list[tuple[TransitHub, bool]]:
    """Select corridor-aligned bus terminals (curated + dynamic Overpass OSM terminals)."""
    direct_km = dist_km(origin_node.lat, origin_node.lon, dest_node.lat, dest_node.lon)
    if direct_km < 22.0:
        return []

    hub_pool = bus_hubs or BUS_HUBS
    dest_radius = 165.0 if direct_km >= 200.0 else 45.0
    require_intercity = direct_km > 280.0
    scored: list[tuple[float, TransitHub, bool]] = []
    for hub in hub_pool:
        if require_intercity and not hub.intercity:
            continue
        d_orig = dist_km(origin_node.lat, origin_node.lon, hub.lat, hub.lon)
        d_dest = dist_km(dest_node.lat, dest_node.lon, hub.lat, hub.lon)
        detour_ok = (d_orig + d_dest) <= max(45.0, direct_km * 1.25)
        if not detour_ok and min(d_orig, d_dest) > 30.0:
            continue
        if d_dest <= dest_radius and 0.5 <= d_dest < d_orig and d_orig >= 12.0:
            scored.append((d_dest, hub, False))
        elif d_orig <= 45.0 and 0.5 <= d_orig < d_dest and d_dest >= 12.0:
            scored.append((d_orig, hub, True))

    scored.sort(
        key=lambda item: (
            1 if (direct_km > 200.0 and item[1].id.startswith("OSM_B_")) else 0,
            item[0],
        )
    )
    chosen: list[tuple[TransitHub, bool]] = []
    seen_ids: set[str] = set()
    for _, hub, near_origin in scored:
        if hub.id not in seen_ids:
            seen_ids.add(hub.id)
            chosen.append((hub, near_origin))
        if len(chosen) >= 4:
            break
    return chosen


def collect_custom_hub_pairs(
    origin_node: StopNode,
    dest_node: StopNode,
    bus_hubs: tuple[TransitHub, ...] | None = None,
    rail_hubs: tuple[TransitHub, ...] | None = None,
    airport_hubs: tuple[TransitHub, ...] | None = None,
    major_airport_ids: frozenset[str] | None = None,
) -> list[tuple[str, float, float, str, float, float]]:
    """Collect real hub & rail/air feeder road leg pairs to fetch concurrently."""
    direct_km = dist_km(origin_node.lat, origin_node.lon, dest_node.lat, dest_node.lon)
    r_hubs = rail_hubs or get_rail_hubs(major_only=True)
    a_hubs = airport_hubs or get_airport_hubs()
    m_air_ids = major_airport_ids or get_major_gateway_airport_ids()
    pairs: list[tuple[str, float, float, str, float, float]] = []
    for hub, _ in _candidate_city_bus_hubs(origin_node, dest_node, bus_hubs=bus_hubs):
        pairs.append((origin_node.id, origin_node.lat, origin_node.lon, hub.id, hub.lat, hub.lon))
        pairs.append((hub.id, hub.lat, hub.lon, dest_node.id, dest_node.lat, dest_node.lon))

    if direct_km >= 75.0:
        r_a = best_enroute_hub(
            origin_node.lat, origin_node.lon, dest_node.lat, dest_node.lon, r_hubs, 260.0, "origin"
        )
        if r_a and dist_km(origin_node.lat, origin_node.lon, r_a[0].lat, r_a[0].lon) >= 12.0:
            rh = r_a[0]
            pairs.append((origin_node.id, origin_node.lat, origin_node.lon, rh.id, rh.lat, rh.lon))
        for r_gw, d_r in top_hubs(dest_node.lat, dest_node.lon, r_hubs, 260.0, limit=2):
            if d_r >= 12.0:
                pairs.append(
                    (r_gw.id, r_gw.lat, r_gw.lon, dest_node.id, dest_node.lat, dest_node.lon)
                )

    if direct_km >= 280.0:
        major_hubs = tuple(h for h in a_hubs if h.id in m_air_ids)
        g_b = best_enroute_hub(
            origin_node.lat,
            origin_node.lon,
            dest_node.lat,
            dest_node.lon,
            major_hubs,
            320.0,
            "dest",
        )
        if g_b and dist_km(g_b[0].lat, g_b[0].lon, dest_node.lat, dest_node.lon) >= 12.0:
            pairs.append(
                (g_b[0].id, g_b[0].lat, g_b[0].lon, dest_node.id, dest_node.lat, dest_node.lon)
            )

    return pairs[:14]


def _bus_env_mult(weather: WeatherSnapshot) -> float:
    mult = 1.0
    if weather.precipitation_mm >= 8.0:
        mult += 0.16
    elif weather.precipitation_mm >= 1.0:
        mult += 0.08
    if weather.visibility_m < 400:
        mult += 0.16
    elif weather.visibility_m < 1200:
        mult += 0.08
    if weather.terrain_grade_pct >= 2.5 or weather.elevation_gain_m >= 180.0:
        mult += 0.07
    return mult


def build_city_hub_transfer_routes(
    req: OptimizeRequest,
    origin_node: StopNode,
    dest_node: StopNode,
    direct_km: float,
    road_legs: LegLookup,
    weather: WeatherSnapshot,
    base_dt: datetime,
    bus_hubs: tuple[TransitHub, ...] | None = None,
    metro_hubs: tuple[TransitHub, ...] | None = None,
) -> tuple[list[RouteOption], list[StopNode]]:
    """Build all-India Bus Hub & Metro-Bus transfer itineraries verified for real distance."""
    candidates = _candidate_city_bus_hubs(origin_node, dest_node, bus_hubs=bus_hubs)
    m_hubs = metro_hubs or METRO_HUBS
    if not candidates:
        return [], []

    opts: list[RouteOption] = []
    extra_stops: list[StopNode] = []
    src_short = origin_node.name.split(",")[0].split(" (")[0].strip()
    dst_short = dest_node.name.split(",")[0].split(" (")[0].strip()

    for hub, near_origin in candidates:
        hub_node = hub_to_stop(hub)
        extra_stops.append(hub_node)
        local_short = src_short if near_origin else dst_short
        remote_short = dst_short if near_origin else src_short

        env_mult = _bus_env_mult(weather)
        d1, dur1, del1, p1 = lookup_leg_metrics(
            origin_node, hub_node, road_legs, (1.1 if near_origin else 1.32) * env_mult
        )
        d2, dur2, del2, p2 = lookup_leg_metrics(
            hub_node, dest_node, road_legs, (1.32 if near_origin else 1.1) * env_mult
        )
        f1, m1 = estimate_bus_fare(d1)
        f2, m2 = estimate_bus_fare(d2)

        lbl1 = (
            f"City Bus / Feeder ({local_short} ↔ {hub.code})"
            if near_origin
            else f"Intercity / Express Bus ({remote_short} ↔ {hub.code})"
        )
        lbl2 = (
            f"Intercity / Express Bus ({hub.code} ↔ {remote_short})"
            if near_origin
            else f"City Bus / Feeder ({hub.code} ↔ {local_short})"
        )

        band1 = (
            (max(25.0, round(f1 * 0.78)), round(f1 * 1.42))
            if d1 > 45.0
            else (max(15.0, f1 - max(5.0, round(f1 * 0.12))), f1 + max(5.0, round(f1 * 0.12)))
        )
        band2 = (
            (max(25.0, round(f2 * 0.78)), round(f2 * 1.42))
            if d2 > 45.0
            else (max(15.0, f2 - max(5.0, round(f2 * 0.12))), f2 + max(5.0, round(f2 * 0.12)))
        )
        legs = [
            LegSpec(
                origin_node,
                hub_node,
                m1,
                lbl1,
                d1,
                dur1,
                del1,
                4.0,
                4,
                f1,
                band1,
                p1,
            ),
            LegSpec(
                hub_node,
                dest_node,
                m2,
                lbl2,
                d2,
                dur2,
                del2,
                8.0,
                6,
                f2,
                band2,
                p2,
            ),
        ]
        hops, cost_legs, onward_bands, polyline, segs, cursor = assemble_hop_chain(
            legs, base_dt, req.mahalakshmi_eligible
        )
        urban_a, urban_b = (origin_node, hub_node) if near_origin else (hub_node, dest_node)
        u_dist, u_dur, _, _ = lookup_leg_metrics(urban_a, urban_b, road_legs, 1.0)
        rc_quotes = (
            estimate_ridecheap_quotes(
                urban_a,
                urban_b,
                u_dist,
                u_dur,
                luggage_mode=req.luggage_mode,
                night_safety=req.night_safety,
                weather=weather,
                depart_dt=base_dt,
            )
            if u_dist <= 45.0
            else []
        )
        p_catch = compute_catch_probability("split_lateral", segs, weather, 2)
        meat = compute_meat_min(cursor, p_catch, 2, "split_lateral")

        hub_short = hub.name.split(" (")[0]
        opt = RouteOption(
            id=f"hub_{hub.id.lower()}",
            name=f"Via {hub_short} ({src_short[:12]} → {hub.code} → {dst_short[:12]})",
            primary_mode="bus",
            strategy="split_lateral",
            stops=[origin_node.id, hub_node.id, dest_node.id],
            polyline=polyline,
            expected_duration_min=round(cursor, 1),
            duration_range_min=total_duration_range(hops),
            meat_min=meat,
            minutes_saved_vs_baseline=0.0,
            catch_probability=p_catch,
            cost=build_cost_breakdown(0.0, cost_legs, req.mahalakshmi_eligible, onward_bands),
            hops=hops,
            drop_stop_id=urban_a.id,
            drop_stop_name=urban_a.name,
            drop_ridecheap=rc_quotes[0] if rc_quotes else None,
            drop_ridecheap_options=rc_quotes,
            drop_ridecheap_groups=group_ridecheap_by_category(rc_quotes) if rc_quotes else [],
            notes=f"Connects via {hub.name} intercity transfer hub.",
        )
        if route_passes_distance_guard(opt, origin_node, dest_node):
            opts.append(opt)

    # 3-hop Metro + Bus Hub option when the city endpoint has Metro near both terminal & user
    if direct_km >= 35.0:
        metro_cands: list[tuple[float, TransitHub, bool]] = []
        for h, no in candidates:
            mh = nearest_hub(h.lat, h.lon, m_hubs, 6.0)
            if mh is not None:
                c_end = origin_node if no else dest_node
                metro_cands.append((dist_km(c_end.lat, c_end.lon, h.lat, h.lon), h, no))
        if metro_cands:
            _, hub_bus, near_orig = min(
                metro_cands, key=lambda item: (item[0], 0 if item[1].id == "B_SC" else 1)
            )
        else:
            hub_bus, near_orig = candidates[-1]
        city_end = origin_node if near_orig else dest_node
        m_city = nearest_hub(city_end.lat, city_end.lon, m_hubs, 18.0)
        m_hub = nearest_hub(hub_bus.lat, hub_bus.lon, m_hubs, 8.0)
        if (
            m_city
            and m_hub
            and m_city[0].id != m_hub[0].id
            and dist_km(m_city[0].lat, m_city[0].lon, m_hub[0].lat, m_hub[0].lon) <= 45.0
        ):
            bus_node = hub_to_stop(hub_bus)
            city_m_node = hub_to_stop(m_city[0])
            extra_stops.extend([bus_node, city_m_node])
            m_km = max(3.0, dist_km(m_city[0].lat, m_city[0].lon, m_hub[0].lat, m_hub[0].lon))
            m_track_km = round(max(3.0, m_km * 1.24), 1)
            m_dur = round(m_track_km * 1.85, 1)
            m_fare = float(min(75, max(12, round(10 + m_track_km * 2.8))))
            t_a, t_b = (origin_node, bus_node) if not near_orig else (bus_node, dest_node)
            t_km, t_dur, t_del, t_pts = lookup_leg_metrics(
                t_a, t_b, road_legs, 1.14 * _bus_env_mult(weather)
            )
            t_fare, _ = estimate_bus_fare(t_km)
            u_a, u_b = (city_end, city_m_node) if near_orig else (city_m_node, city_end)
            u_km, u_dur, u_del, u_pts = lookup_leg_metrics(u_a, u_b, road_legs, 1.05)
            is_walk_feeder = u_km < 1.2
            u_mode = "walk" if is_walk_feeder else "metro_express"
            u_dur_adj = round(max(2.5, (u_km / 4.8) * 60.0), 1) if is_walk_feeder else u_dur
            u_fare = 0.0 if is_walk_feeder else estimate_bus_fare(u_km)[0]
            u_band = (0.0, 0.0) if is_walk_feeder else (max(15.0, u_fare - 10.0), u_fare + 10.0)
            u_wait = 0.0 if is_walk_feeder else 4.0

            m_pts = _metro_corridor_polyline(m_city[0], m_hub[0], m_hubs)
            if near_orig:
                legs3 = [
                    LegSpec(
                        origin_node,
                        city_m_node,
                        u_mode,
                        (
                            f"Walk to {m_city[0].name}"
                            if is_walk_feeder
                            else f"Feeder to {m_city[0].name}"
                        ),
                        u_km,
                        u_dur_adj,
                        0.0 if is_walk_feeder else u_del,
                        u_wait,
                        2 if is_walk_feeder else 4,
                        u_fare,
                        u_band,
                        u_pts,
                    ),
                    LegSpec(
                        city_m_node,
                        bus_node,
                        "metro",
                        f"Metro ({m_city[0].code} → {hub_bus.code})",
                        m_track_km,
                        m_dur,
                        0.0,
                        6.0,
                        4,
                        m_fare,
                        (max(12.0, round(m_fare * 0.9)), min(75.0, m_fare + 5.0)),
                        m_pts,
                    ),
                    LegSpec(
                        bus_node,
                        dest_node,
                        "trunk",
                        f"Intercity Express ({hub_bus.code} → {dst_short})",
                        t_km,
                        t_dur,
                        t_del,
                        10.0,
                        6,
                        t_fare,
                        (round(t_fare * 0.78), round(t_fare * 1.42)),
                        t_pts,
                    ),
                ]
                mid_ids = [city_m_node.id, bus_node.id]
                rc_from, rc_to = origin_node, city_m_node
            else:
                legs3 = [
                    LegSpec(
                        origin_node,
                        bus_node,
                        "trunk",
                        f"Intercity Express ({src_short} → {hub_bus.code})",
                        t_km,
                        t_dur,
                        t_del,
                        5.0,
                        5,
                        t_fare,
                        (round(t_fare * 0.78), round(t_fare * 1.42)),
                        t_pts,
                    ),
                    LegSpec(
                        bus_node,
                        city_m_node,
                        "metro",
                        f"Metro ({hub_bus.code} → {m_city[0].code})",
                        m_track_km,
                        m_dur,
                        0.0,
                        8.0,
                        4,
                        m_fare,
                        (max(12.0, round(m_fare * 0.9)), min(75.0, m_fare + 5.0)),
                        list(reversed(m_pts)),
                    ),
                    LegSpec(
                        city_m_node,
                        dest_node,
                        u_mode,
                        (
                            f"Walk ({m_city[0].code} → {dst_short})"
                            if is_walk_feeder
                            else f"City Bus / Ride ({m_city[0].code} → {dst_short})"
                        ),
                        u_km,
                        u_dur_adj,
                        0.0 if is_walk_feeder else u_del,
                        0.0 if is_walk_feeder else 5.0,
                        2 if is_walk_feeder else 4,
                        u_fare,
                        u_band,
                        u_pts,
                    ),
                ]
                mid_ids = [bus_node.id, city_m_node.id]
                rc_from, rc_to = city_m_node, dest_node

            hops3, cl3, ob3, poly3, _, cur3 = assemble_hop_chain(
                legs3, base_dt, req.mahalakshmi_eligible
            )
            rc3 = estimate_ridecheap_quotes(
                rc_from,
                rc_to,
                u_km,
                u_dur,
                req.luggage_mode,
                req.night_safety,
                weather=weather,
                depart_dt=base_dt,
            )
            m_brand = _metro_brand(m_city[0].id)
            combo = RouteOption(
                id=f"hub_metro_{hub_bus.id.lower()}",
                name=(
                    f"Via {hub_bus.code} + {m_brand}"
                    if hub_bus.id == "B_MGBS"
                    else f"Via {hub_bus.code} + {m_brand} ({m_city[0].code})"
                ),
                primary_mode="metro",
                strategy="metro_rail",
                stops=[origin_node.id, *mid_ids, dest_node.id],
                polyline=poly3,
                expected_duration_min=round(cur3, 1),
                duration_range_min=total_duration_range(hops3),
                meat_min=round(cur3 + 6.0, 1),
                minutes_saved_vs_baseline=0.0,
                catch_probability=0.91,
                cost=build_cost_breakdown(0.0, cl3, req.mahalakshmi_eligible, ob3),
                hops=hops3,
                drop_stop_id=rc_from.id,
                drop_stop_name=rc_from.name,
                drop_ridecheap=rc3[0] if rc3 else None,
                drop_ridecheap_options=rc3,
                drop_ridecheap_groups=group_ridecheap_by_category(rc3) if rc3 else [],
                notes=f"Combines intercity bus at {hub_bus.name} with traffic-free Metro.",
            )
            if route_passes_distance_guard(combo, origin_node, dest_node):
                opts.append(combo)

    return opts, extra_stops
