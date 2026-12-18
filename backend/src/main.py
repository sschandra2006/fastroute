"""FastAPI application and AWS Lambda Mangum entrypoint for Fast Route."""

from __future__ import annotations

import json
import time
import uuid

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum

from config import Settings, get_settings
from data.gtfs_loader import load_corridor_graph
from data.traffic import fetch_corridor_segments
from data.weather import fetch_corridor_weather
from engine.ridecheap import estimate_ridecheap_quotes
from engine.router import optimize_corridor
from models import (
    HealthResponse,
    OptimizeRequest,
    OptimizeResponse,
    RideCheapRequest,
    RideCheapResponse,
)


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title="Fast Route + RideCheap API",
        version="0.1.0",
        description="Mid-journey regional-urban transit switch & tariff optimizer.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        graph = load_corridor_graph()
        cfg = get_settings()
        return HealthResponse(
            status="ok",
            service="fastroute",
            corridor_nodes=len(graph.stops),
            tomtom_configured=bool(cfg.tomtom_api_key),
            s3_configured=bool(cfg.s3_bucket),
            ddb_configured=bool(cfg.ddb_table),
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
        if req.pickup_id not in graph.stops or req.destination_id not in graph.stops:
            raise HTTPException(status_code=404, detail="Unknown pickup or destination stop id.")
        segments = await fetch_corridor_segments(
            graph, cfg, simulated_delay_min=req.simulated_traffic_delay_min
        )
        seg = next(
            (s for s in segments if s.from_id == req.pickup_id and s.to_id == req.destination_id),
            None,
        )
        if seg is None:
            seg = next(
                (s for s in segments if s.from_id == "ALWL" and s.to_id == "GDM"),
                segments[0],
            )
        pickup = graph.stops[req.pickup_id]
        dest = graph.stops[req.destination_id]
        quotes = estimate_ridecheap_quotes(
            pickup=pickup,
            destination=dest,
            distance_km=seg.distance_km,
            traffic_duration_min=seg.effective_duration_min,
            luggage_mode=req.luggage_mode,
            night_safety=req.night_safety,
        )
        return RideCheapResponse(
            pickup=pickup,
            destination=dest,
            distance_km=seg.distance_km,
            estimated_duration_min=seg.effective_duration_min,
            quotes=quotes,
            cheapest_quote=quotes[0],
        )

    return app


def _persist_decision(response: OptimizeResponse, settings: Settings) -> None:
    if not settings.ddb_table:
        return
    try:
        ddb = boto3.resource("dynamodb", region_name=settings.aws_region).Table(settings.ddb_table)
        ddb.put_item(
            Item={
                "pk": f"decision:{int(time.time())}:{uuid.uuid4().hex[:8]}",
                "expires_at": int(time.time()) + 86400,
                "should_switch": response.switch_decision.should_switch,
                "headline": response.switch_decision.headline,
                "payload": json.dumps(response.switch_decision.model_dump()),
            }
        )
    except (BotoCoreError, ClientError):
        return


async def _evaluate_corridor(req: OptimizeRequest, persist: bool) -> OptimizeResponse:
    cfg = get_settings()
    graph = load_corridor_graph()
    if req.origin_id not in graph.stops or req.destination_id not in graph.stops:
        raise HTTPException(status_code=404, detail="Unknown origin or destination stop id.")
    segments = await fetch_corridor_segments(
        graph, cfg, simulated_delay_min=req.simulated_traffic_delay_min
    )
    weather = await fetch_corridor_weather(cfg, simulated_fog_level=req.simulated_fog_level)
    result = optimize_corridor(req, graph, segments, weather, cfg)
    if persist:
        _persist_decision(result, cfg)
    return result


app = create_app()
handler = Mangum(app)
