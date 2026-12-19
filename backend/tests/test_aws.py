"""Unit tests for Amazon AWS Location, S3, DynamoDB, CloudWatch, Bedrock & Google Weather."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from unittest.mock import MagicMock, patch

from config import Settings
from data.aws_location import fetch_aws_routes, search_aws_places
from data.aws_services import (
    ddb_cache_get,
    ddb_cache_put,
    emit_cloudwatch_metrics,
    generate_bedrock_advice,
    s3_read_json,
    s3_write_json,
)
from data.weather import _WEATHER_CACHE, fetch_corridor_weather


def _aws_settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "google_maps_api_key": "",
        "tomtom_api_key": "",
        "serpapi_key": "",
        "searchapi_key": "",
        "aviationstack_key": "",
        "aws_use_location": True,
        "routing_provider_priority": "auto",
        "bedrock_model_id": "amazon.nova-micro-v1:0",
        "cloudwatch_namespace": "FastRoute/Optimizer",
        "s3_bucket": "fastroute-test-bucket",
        "s3_open_data_prefix": "open_data",
        "corridor_s3_key": "corridor_graph.json",
        "ddb_table": "FastRouteState",
        "sns_topic_arn": "arn:aws:sns:ap-south-1:123456789012:FastRouteSwitchAlerts",
        "aws_region": "ap-south-1",
        "cors_origins": ("http://localhost:5173",),
        "cache_ttl_seconds": 300,
        "hysteresis_min_savings_min": 15.0,
        "hysteresis_min_catch_prob": 0.80,
        "http_timeout_seconds": 4.0,
    }
    base.update(overrides)
    return Settings(**base)


def test_aws_location_places_and_routes() -> None:
    cfg = _aws_settings()
    fake_gp = MagicMock()
    fake_gp.search_text.return_value = {
        "ResultItems": [
            {
                "Title": "Puducherry",
                "Position": [79.8306, 11.9341],
                "Address": {"Label": "Puducherry, India"},
            }
        ]
    }
    fake_gr = MagicMock()
    fake_gr.calculate_routes.side_effect = [
        {
            "Routes": [
                {
                    "Summary": {
                        "Distance": 152400.0,
                        "Duration": 9180.0,
                        "Tolls": {"Total": {"Currency": "INR", "Value": 185.0}},
                    },
                    "Legs": [
                        {
                            "Geometry": {
                                "LineString": [[78.48, 17.38], [79.15, 17.50], [80.62, 17.55]]
                            }
                        }
                    ],
                }
            ]
        },
        {
            "Routes": [
                {"Summary": {"Distance": 152400.0, "Duration": 8280.0}},
            ]
        },
        {
            "Routes": [
                {
                    "Summary": {"Distance": 148000.0, "Duration": 9600.0},
                    "Legs": [
                        {
                            "Geometry": {
                                "LineString": [[78.48, 17.38], [80.62, 17.55]]
                            }
                        }
                    ],
                }
            ]
        },
    ]

    def _client(svc: str, **_: Any) -> MagicMock:
        return fake_gp if svc == "geo-places" else fake_gr

    with patch("data.aws_location.boto3.client", side_effect=_client):
        places = asyncio.run(search_aws_places("Puducherry", cfg))
        routes = asyncio.run(fetch_aws_routes(17.38, 78.48, 17.55, 80.62, cfg, alternatives=True))

    assert len(places) == 1
    assert places[0].name == "Puducherry"
    assert places[0].lat == 11.9341
    assert places[0].lon == 79.8306
    assert len(routes) == 2
    assert routes[0].source == "aws_location_routes"
    assert routes[0].distance_km == 152.4
    assert routes[0].static_duration_min == 138.0
    assert routes[0].live_duration_min == 153.0
    assert routes[0].toll_inr == 185.0
    assert routes[1].distance_km == 148.0
    assert routes[0].points[0] == (17.38, 78.48)


def test_aws_provider_priority_selects_aws_before_google() -> None:
    from data.traffic import _road_provider_order

    aws_first = _aws_settings(google_maps_api_key="k", routing_provider_priority="aws")
    google_first = _aws_settings(google_maps_api_key="k", routing_provider_priority="auto")
    assert _road_provider_order(aws_first) == ("aws", "google")
    assert _road_provider_order(google_first) == ("google", "aws")


def test_aws_s3_ddb_cloudwatch_and_bedrock() -> None:
    cfg = _aws_settings()
    fake_table = MagicMock()
    fake_table.get_item.return_value = {
        "Item": {"pk": "k1", "expires_at": 9999999999.0, "payload": json.dumps({"ok": True})}
    }
    fake_ddb = MagicMock()
    fake_ddb.Table.return_value = fake_table

    fake_body = MagicMock()
    fake_body.read.return_value = b'{"stations": 8000}'
    fake_s3 = MagicMock()
    fake_s3.get_object.return_value = {"Body": fake_body}

    fake_cw = MagicMock()
    fake_br = MagicMock()
    fake_br.converse.return_value = {
        "output": {"message": {"content": [{"text": "Take Morning Flight JLG->HYD."}]}}
    }

    def _client(svc: str, **_: Any) -> MagicMock:
        if svc == "s3":
            return fake_s3
        if svc == "cloudwatch":
            return fake_cw
        return fake_br

    with (
        patch("data.aws_services.boto3.resource", return_value=fake_ddb),
        patch("data.aws_services.boto3.client", side_effect=_client),
    ):
        ddb_cache_put("k1", {"ok": True}, 300, cfg)
        got_ddb = ddb_cache_get("k1", cfg)
        s3_write_json("open_data/rail_stations.json", {"stations": 8000}, cfg)
        got_s3 = s3_read_json("open_data/rail_stations.json", cfg)
        asyncio.run(emit_cloudwatch_metrics(5, 120.0, 42.5, cfg))
        advice = asyncio.run(
            generate_bedrock_advice(
                "Jalgaon", "Gandimaisamma", "Flight", "3h-4h", "Train", "₹450", cfg
            )
        )

    assert got_ddb == {"ok": True}
    assert got_s3 == {"stations": 8000}
    fake_cw.put_metric_data.assert_called_once()
    assert advice == "Take Morning Flight JLG->HYD."


def test_google_weather_api_with_fallback() -> None:
    _WEATHER_CACHE.clear()
    cfg = _aws_settings(google_maps_api_key="fake-google-key", ddb_table="")
    fake_weather = MagicMock()
    fake_weather.json.return_value = {
        "temperature": {"degrees": 29.4, "unit": "CELSIUS"},
        "relativeHumidity": 72,
        "visibility": {"distance": 9.5, "unit": "KILOMETERS"},
        "wind": {"speed": {"value": 11.2}},
        "precipitation": {"qpf": {"quantity": 3.4}},
        "weatherCondition": {"description": {"text": "Light Rain"}},
    }
    fake_weather.raise_for_status = MagicMock()

    fake_elev = MagicMock()
    fake_elev.json.return_value = {
        "results": [{"elevation": 510.0}, {"elevation": 590.0}, {"elevation": 540.0}]
    }
    fake_elev.raise_for_status = MagicMock()

    fake_aqi = MagicMock()
    fake_aqi.json.return_value = {"indexes": [{"aqi": 78}]}
    fake_aqi.raise_for_status = MagicMock()

    async def _fake_get(url: str, *_: Any, **__: Any) -> MagicMock:
        if "elevation" in str(url):
            return fake_elev
        return fake_weather

    async def _fake_post(*_: Any, **__: Any) -> MagicMock:
        return fake_aqi

    with (
        patch("data.weather.httpx.AsyncClient.get", side_effect=_fake_get),
        patch("data.weather.httpx.AsyncClient.post", side_effect=_fake_post),
    ):
        snap = asyncio.run(
            fetch_corridor_weather(
                cfg, lat=11.934, lon=79.830, origin_lat=17.385, origin_lon=78.486
            )
        )

    assert snap.source == "google_weather"
    assert snap.temperature_c == 29.4
    assert snap.visibility_m == 9500.0
    assert snap.precipitation_mm == 3.4
    assert snap.condition == "Light Rain"
    assert snap.aqi == 78
    assert snap.air_quality_source == "google_air_quality"
    assert snap.elevation_source == "google_elevation"
    assert snap.elevation_gain_m == 80.0
    assert snap.fog_risk == "clear"
    _WEATHER_CACHE.clear()


def test_live_flights_serpapi_and_aviationstack() -> None:
    from data.live_flights import _OFFER_CACHE, fetch_live_flight_offers

    _OFFER_CACHE.clear()
    cfg_serp = _aws_settings(serpapi_key="serp-test", ddb_table="")
    fake_serp = MagicMock()
    fake_serp.json.return_value = {
        "best_flights": [
            {
                "price": 4850,
                "total_duration": 85,
                "flights": [
                    {
                        "airline": "IndiGo",
                        "flight_number": "6E 2131",
                        "departure_airport": {"id": "HYD", "time": "2026-12-20 07:15"},
                        "arrival_airport": {"id": "BLR", "time": "2026-12-20 08:40"},
                    }
                ],
            }
        ]
    }
    fake_serp.raise_for_status = MagicMock()

    async def _fake_get_serp(*_: Any, **__: Any) -> MagicMock:
        return fake_serp

    with patch("data.live_flights.httpx.AsyncClient.get", side_effect=_fake_get_serp):
        offers = asyncio.run(fetch_live_flight_offers("HYD", "BLR", cfg_serp))

    assert len(offers) == 1
    assert offers[0].carrier == "IndiGo"
    assert offers[0].flight_code == "6E 2131"
    assert offers[0].price_inr == 4850.0
    assert offers[0].departure_iso == "2026-12-20T07:15"
    assert offers[0].duration_min == 85.0

    _OFFER_CACHE.clear()
    cfg_av = _aws_settings(aviationstack_key="av-test", ddb_table="")
    fake_av = MagicMock()
    fake_av.json.return_value = {
        "data": [
            {
                "airline": {"name": "Air India", "iata": "AI"},
                "flight": {"iata": "AI543"},
                "departure": {"scheduled": "2026-12-20T09:00:00+00:00"},
                "arrival": {"scheduled": "2026-12-20T11:15:00+00:00"},
            }
        ]
    }
    fake_av.raise_for_status = MagicMock()

    async def _fake_get_av(*_: Any, **__: Any) -> MagicMock:
        return fake_av

    with patch("data.live_flights.httpx.AsyncClient.get", side_effect=_fake_get_av):
        av_offers = asyncio.run(fetch_live_flight_offers("HYD", "DEL", cfg_av))

    assert len(av_offers) == 1
    assert av_offers[0].flight_code == "AI543"
    assert av_offers[0].duration_min == 135.0
    assert av_offers[0].price_inr == 0.0
    _OFFER_CACHE.clear()
