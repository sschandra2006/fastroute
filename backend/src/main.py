"""FastAPI application and AWS Lambda Mangum entrypoint for Fast Route."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import Coroutine
from math import ceil, floor

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum

from config import Settings, get_settings
from data.aws_services import (
    _get_ddb_table,
    emit_cloudwatch_metrics,
    generate_bedrock_advice,
)
from data.google_maps import reverse_geocode, search_places
from data.gtfs_loader import load_corridor_graph
from data.live_flights import LiveFlightOffer, fetch_live_flight_offers
from data.live_hubs import (
    ensure_open_datasets_loaded,
    fetch_overpass_bus_and_metro,
    get_airport_hubs,
    get_major_gateway_airport_ids,
    get_rail_hubs,
    merge_hub_sets,
)
from data.multimodal_hubs import BUS_HUBS, METRO_HUBS, best_enroute_hub
from data.traffic import (
    fetch_batch_road_legs,
    fetch_corridor_segments,
    fetch_live_pair_routes,
    fetch_live_transit_routes,
)
from data.weather import fetch_corridor_weather
from engine.ridecheap import estimate_ridecheap_quotes, group_ridecheap_by_category
from engine.router import (
    _parse_departure_dt,
    collect_custom_hub_pairs,
    haversine_km,
    optimize_corridor,
    optimize_custom_places,
)
from models import (
    HealthResponse,
    NearestStopCandidate,
    NearestStopsResponse,
    OptimizeRequest,
    OptimizeResponse,
    PlacePoint,
    PlaceReverseResponse,
    PlaceSearchResponse,
    RideCheapRequest,
    RideCheapResponse,
    StopNode,
)

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title="Fast Route + RideCheap API",
        version="0.1.0",
        description="Real-time transit switch & fare optimizer with Google Routes / OSRM.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "fastroute", "status": "ok", "health": "/health"}

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        graph = load_corridor_graph()
        cfg = get_settings()
        active_aws: list[str] = []
        if cfg.s3_bucket:
            active_aws.append("Amazon S3")
        if cfg.ddb_table:
            active_aws.append("Amazon DynamoDB")
        if cfg.aws_use_location:
            active_aws.append("Amazon Location Service")
        if cfg.bedrock_model_id:
            active_aws.append("Amazon Bedrock")
        if cfg.cloudwatch_namespace:
            active_aws.append("Amazon CloudWatch")
        if cfg.sns_topic_arn:
            active_aws.append("Amazon SNS")
        return HealthResponse(
            status="ok",
            service="fastroute",
            corridor_nodes=len(graph.stops),
            google_maps_configured=bool(cfg.google_maps_api_key),
            tomtom_configured=bool(cfg.tomtom_api_key),
            s3_configured=bool(cfg.s3_bucket),
            ddb_configured=bool(cfg.ddb_table),
            aws_location_configured=cfg.aws_use_location,
            bedrock_configured=bool(cfg.bedrock_model_id),
            cloudwatch_configured=bool(cfg.cloudwatch_namespace),
            sns_configured=bool(cfg.sns_topic_arn),
            aws_services_active=active_aws,
        )

    @app.get("/places/search", response_model=PlaceSearchResponse)
    async def places_search(
        q: str = Query(default="", max_length=120),
        lat: float | None = Query(default=None, ge=-90.0, le=90.0),
        lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    ) -> PlaceSearchResponse:
        graph = load_corridor_graph()
        cfg = get_settings()
        provider, results = await search_places(q, graph, cfg, bias_lat=lat, bias_lon=lon)
        return PlaceSearchResponse(query=q, provider=provider, results=results)

    @app.get("/places/reverse", response_model=PlaceReverseResponse)
    async def places_reverse(
        lat: float = Query(..., ge=-90.0, le=90.0),
        lon: float = Query(..., ge=-180.0, le=180.0),
    ) -> PlaceReverseResponse:
        cfg = get_settings()
        provider, place = await reverse_geocode(lat, lon, cfg)
        return PlaceReverseResponse(provider=provider, place=place)

    @app.get("/stops/nearest", response_model=NearestStopsResponse)
    async def nearest_stops(
        lat: float = Query(..., ge=-90.0, le=90.0),
        lon: float = Query(..., ge=-180.0, le=180.0),
    ) -> NearestStopsResponse:
        graph = load_corridor_graph()
        candidates: list[NearestStopCandidate] = []
        for stop in graph.stops.values():
            straight = haversine_km(lat, lon, stop.lat, stop.lon)
            road = round(straight * 1.25, 2)
            low_eta = max(1, floor((road / 30.0) * 60.0))
            high_eta = max(low_eta + 2, ceil((road / 18.0) * 60.0))
            candidates.append(
                NearestStopCandidate(
                    stop=stop,
                    straight_km=straight,
                    road_km=road,
                    eta_range_min=(low_eta, high_eta),
                )
            )
        candidates.sort(key=lambda c: c.straight_km)
        return NearestStopsResponse(
            user_lat=lat,
            user_lon=lon,
            nearest_stop=candidates[0],
            stops_ranked=candidates,
        )

    @app.post("/optimize", response_model=OptimizeResponse)
    async def optimize(req: OptimizeRequest) -> OptimizeResponse:
        return await _evaluate_corridor(req, persist=False)

    @app.post("/journey/evaluate", response_model=OptimizeResponse)
    async def evaluate_journey(req: OptimizeRequest) -> OptimizeResponse:
        return await _evaluate_corridor(req, persist=True)

    @app.post("/ridecheap", response_model=RideCheapResponse)
    async def ridecheap(req: RideCheapRequest) -> RideCheapResponse:
        cfg = get_settings()
        graph = load_corridor_graph()
        if not req.pickup_id or not req.destination_id:
            raise HTTPException(
                status_code=400, detail="pickup_id and destination_id are required."
            )
        if req.pickup_id not in graph.stops or req.destination_id not in graph.stops:
            raise HTTPException(status_code=404, detail="Unknown pickup or destination stop id.")
        if req.pickup_id == req.destination_id:
            raise HTTPException(
                status_code=400, detail="Pickup and destination must be different."
            )
        pickup = graph.stops[req.pickup_id]
        dest = graph.stops[req.destination_id]
        depart_dt = _parse_departure_dt(req.departure_time)
        segments, weather = await asyncio.gather(
            fetch_corridor_segments(graph, cfg, depart_dt=depart_dt),
            fetch_corridor_weather(
                cfg,
                lat=dest.lat,
                lon=dest.lon,
                origin_lat=pickup.lat,
                origin_lon=pickup.lon,
            ),
        )
        seg = next(
            (s for s in segments if s.from_id == req.pickup_id and s.to_id == req.destination_id),
            None,
        )
        if seg is None:
            seg = next(
                (
                    s
                    for s in segments
                    if s.from_id == req.destination_id and s.to_id == req.pickup_id
                ),
                None,
            )
        if seg is not None:
            distance_km = seg.distance_km
            duration_min = seg.effective_duration_min
        else:
            straight_km = haversine_km(pickup.lat, pickup.lon, dest.lat, dest.lon)
            distance_km = round(max(1.0, straight_km * 1.25), 2)
            duration_min = round(max(5.0, (distance_km / 28.0) * 60.0), 1)
        quotes = estimate_ridecheap_quotes(
            pickup=pickup,
            destination=dest,
            distance_km=distance_km,
            traffic_duration_min=duration_min,
            luggage_mode=req.luggage_mode,
            night_safety=req.night_safety,
            weather=weather,
            depart_dt=depart_dt,
        )
        groups = group_ridecheap_by_category(quotes)
        return RideCheapResponse(
            pickup=pickup,
            destination=dest,
            distance_km=distance_km,
            estimated_duration_min=duration_min,
            quotes=quotes,
            groups=groups,
            cheapest_quote=quotes[0],
        )

    return app


def _persist_decision(response: OptimizeResponse, settings: Settings) -> None:
    if not settings.ddb_table:
        return
    try:
        ddb = _get_ddb_table(settings.ddb_table, settings.aws_region)
        ddb.put_item(
            Item={
                "pk": f"decision:{int(time.time())}:{uuid.uuid4().hex[:8]}",
                "expires_at": int(time.time()) + 86400,
                "should_switch": response.switch_decision.should_switch,
                "headline": response.switch_decision.headline,
                "payload": json.dumps(response.switch_decision.model_dump()),
            }
        )
    except (BotoCoreError, ClientError) as exc:
        logger.warning("Failed to persist decision to DynamoDB: %s", type(exc).__name__)
        return


def _to_stop_node(
    place: PlacePoint,
    role: str,
    fallback_id: str,
    known_stop_ids: set[str] | None = None,
) -> StopNode:
    node_id = (
        fallback_id
        if (place.id == "CUSTOM" or (known_stop_ids is not None and place.id not in known_stop_ids))
        else place.id
    )
    return StopNode(
        id=node_id,
        name=place.name,
        lat=place.lat,
        lon=place.lon,
        role=role,  # type: ignore[arg-type]
        modes=["Live Road", "Transit", "RideCheap"],
    )


async def _evaluate_corridor(req: OptimizeRequest, persist: bool) -> OptimizeResponse:
    t0 = time.perf_counter()
    cfg = get_settings()
    graph = load_corridor_graph()
    origin_target = req.origin_place or (
        graph.stops.get(req.origin_id) if req.origin_id else None
    )
    dest_target = req.destination_place or (
        graph.stops.get(req.destination_id) if req.destination_id else None
    )
    if origin_target is None or dest_target is None:
        if (req.origin_place is None and not req.origin_id) or (
            req.destination_place is None and not req.destination_id
        ):
            raise HTTPException(
                status_code=400,
                detail="Both origin and destination must be provided.",
            )
        raise HTTPException(
            status_code=404,
            detail="Unknown origin or destination stop id.",
        )
    weather = await fetch_corridor_weather(
        cfg,
        lat=dest_target.lat,
        lon=dest_target.lon,
        origin_lat=origin_target.lat,
        origin_lon=origin_target.lon,
    )

    has_custom_origin = req.origin_place is not None and req.origin_place.id not in graph.stops
    has_custom_dest = (
        req.destination_place is not None and req.destination_place.id not in graph.stops
    )

    if has_custom_origin or has_custom_dest:
        known_ids = set(graph.stops.keys())
        if not has_custom_origin and req.origin_id not in known_ids:
            raise HTTPException(status_code=404, detail="Unknown origin stop id.")
        if not has_custom_dest and req.destination_id not in known_ids:
            raise HTTPException(status_code=404, detail="Unknown destination stop id.")
        origin_node = (
            _to_stop_node(req.origin_place, "origin", "CUSTOM_ORIGIN", known_ids)
            if has_custom_origin and req.origin_place is not None
            else graph.stops[req.origin_id or ""]
        )
        dest_node = (
            _to_stop_node(req.destination_place, "destination", "CUSTOM_DEST", known_ids)
            if has_custom_dest and req.destination_place is not None
            else graph.stops[req.destination_id or ""]
        )
        if haversine_km(origin_node.lat, origin_node.lon, dest_node.lat, dest_node.lon) < 0.1:
            raise HTTPException(
                status_code=400, detail="Origin and destination must be different places."
            )
        await ensure_open_datasets_loaded(settings=cfg)
        depart_dt = _parse_departure_dt(req.departure_time)
        (
            live_routes,
            transit_routes,
            (o_bus, o_met),
            (d_bus, d_met),
        ) = await asyncio.gather(
            fetch_live_pair_routes(origin_node, dest_node, cfg, depart_dt=depart_dt),
            fetch_live_transit_routes(origin_node, dest_node, cfg, depart_dt=depart_dt),
            fetch_overpass_bus_and_metro(origin_node.lat, origin_node.lon, cfg),
            fetch_overpass_bus_and_metro(dest_node.lat, dest_node.lon, cfg),
        )
        merged_buses = merge_hub_sets(BUS_HUBS, o_bus + d_bus)
        merged_metros = merge_hub_sets(METRO_HUBS, o_met + d_met)
        r_hubs = get_rail_hubs(major_only=True)
        a_hubs = get_airport_hubs()
        major_air_ids = get_major_gateway_airport_ids()
        hub_pairs = collect_custom_hub_pairs(
            origin_node,
            dest_node,
            bus_hubs=merged_buses,
            rail_hubs=r_hubs,
            airport_hubs=a_hubs,
            major_airport_ids=major_air_ids,
        )

        flight_tasks: dict[tuple[str, str], Coroutine[object, object, list[LiveFlightOffer]]] = {}
        direct_km = haversine_km(origin_node.lat, origin_node.lon, dest_node.lat, dest_node.lon)
        if direct_km >= 280.0 and (
            cfg.serpapi_key or cfg.searchapi_key or cfg.aviationstack_key
        ):
            a_o = best_enroute_hub(
                origin_node.lat,
                origin_node.lon,
                dest_node.lat,
                dest_node.lon,
                a_hubs,
                280.0,
                "origin",
            )
            a_d = best_enroute_hub(
                origin_node.lat,
                origin_node.lon,
                dest_node.lat,
                dest_node.lon,
                a_hubs,
                280.0,
                "dest",
            )
            if a_o and a_d and a_o[0].id != a_d[0].id:
                flight_tasks[(a_o[0].code, a_d[0].code)] = fetch_live_flight_offers(
                    a_o[0].code, a_d[0].code, cfg, depart_dt=depart_dt
                )
            maj_h = tuple(h for h in a_hubs if h.id in major_air_ids)
            g_o = best_enroute_hub(
                origin_node.lat,
                origin_node.lon,
                dest_node.lat,
                dest_node.lon,
                maj_h,
                320.0,
                "origin",
            )
            g_d = best_enroute_hub(
                origin_node.lat,
                origin_node.lon,
                dest_node.lat,
                dest_node.lon,
                maj_h,
                320.0,
                "dest",
            )
            if (
                g_o
                and g_d
                and g_o[0].id != g_d[0].id
                and (g_o[0].code, g_d[0].code) not in flight_tasks
            ):
                flight_tasks[(g_o[0].code, g_d[0].code)] = fetch_live_flight_offers(
                    g_o[0].code, g_d[0].code, cfg, depart_dt=depart_dt
                )

        flight_keys = list(flight_tasks.keys())

        async def _gather_flights() -> list[list[LiveFlightOffer]]:
            if not flight_keys:
                return []
            return list(await asyncio.gather(*[flight_tasks[k] for k in flight_keys]))

        road_legs, flight_lists = await asyncio.gather(
            fetch_batch_road_legs(hub_pairs, cfg),
            _gather_flights(),
        )
        live_flights: dict[tuple[str, str], list[LiveFlightOffer]] = {
            k: fl for k, fl in zip(flight_keys, flight_lists, strict=True)
        }
        result = optimize_custom_places(
            req,
            origin_node,
            dest_node,
            live_routes,
            graph,
            weather,
            road_legs=road_legs,
            transit_routes=transit_routes,
            bus_hubs=merged_buses,
            metro_hubs=merged_metros,
            rail_hubs=r_hubs,
            airport_hubs=a_hubs,
            major_airport_ids=major_air_ids,
            live_flights=live_flights,
        )
    else:
        origin_id = req.origin_place.id if req.origin_place else req.origin_id
        dest_id = req.destination_place.id if req.destination_place else req.destination_id
        if (
            not origin_id
            or not dest_id
            or origin_id not in graph.stops
            or dest_id not in graph.stops
        ):
            raise HTTPException(status_code=404, detail="Unknown origin or destination stop id.")
        if origin_id == dest_id:
            raise HTTPException(status_code=400, detail="Origin and destination must be different.")
        patched_req = req.model_copy(update={"origin_id": origin_id, "destination_id": dest_id})
        corridor_depart = _parse_departure_dt(req.departure_time)
        segments = await fetch_corridor_segments(graph, cfg, depart_dt=corridor_depart)
        result = optimize_corridor(patched_req, graph, segments, weather, cfg)

    if cfg.bedrock_model_id and result.routes:
        fastest_r = result.routes[0]
        cheapest_r = min(result.routes, key=lambda r: r.cost.total_cost_inr)
        advice = await generate_bedrock_advice(
            result.origin.name,
            result.destination.name,
            fastest_r.name,
            f"{fastest_r.duration_range_min[0]}-{fastest_r.duration_range_min[1]} min",
            cheapest_r.name,
            f"INR {int(cheapest_r.cost.cost_range_inr[0])}",
            cfg,
        )
        if advice:
            result = result.model_copy(
                update={
                    "switch_decision": result.switch_decision.model_copy(
                        update={"reason": f"{result.switch_decision.reason} · AI Tip: {advice}"}
                    ),
                    "data_sources": [*result.data_sources, "Amazon Bedrock AI"],
                }
            )

    if cfg.cloudwatch_namespace and result.routes:
        await emit_cloudwatch_metrics(
            len(result.routes),
            result.routes[0].expected_duration_min,
            (time.perf_counter() - t0) * 1000.0,
            cfg,
        )

    if persist:
        await asyncio.to_thread(_persist_decision, result, cfg)
    return result


app = create_app()
handler = Mangum(app)
