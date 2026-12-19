"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the Fast Route backend."""

    google_maps_api_key: str
    tomtom_api_key: str
    serpapi_key: str
    searchapi_key: str
    aviationstack_key: str
    aws_use_location: bool
    routing_provider_priority: str
    bedrock_model_id: str
    cloudwatch_namespace: str
    s3_bucket: str
    s3_open_data_prefix: str
    corridor_s3_key: str
    ddb_table: str
    sns_topic_arn: str
    aws_region: str
    cors_origins: tuple[str, ...]
    cache_ttl_seconds: int
    hysteresis_min_savings_min: float
    hysteresis_min_catch_prob: float
    http_timeout_seconds: float


def _parse_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _parse_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def get_settings() -> Settings:
    """Build immutable settings from environment variables with safe local defaults."""
    default_origins = ("http://localhost:5173", "http://127.0.0.1:5173")
    raw_origins = os.getenv("CORS_ORIGINS", ",".join(default_origins))
    origins = tuple(o.strip() for o in raw_origins.split(",") if o.strip())
    return Settings(
        google_maps_api_key=os.getenv("GOOGLE_MAPS_API_KEY", "").strip(),
        tomtom_api_key=os.getenv("TOMTOM_API_KEY", "").strip(),
        serpapi_key=os.getenv("SERPAPI_KEY", "").strip(),
        searchapi_key=os.getenv("SEARCHAPI_KEY", "").strip(),
        aviationstack_key=os.getenv("AVIATIONSTACK_KEY", "").strip(),
        aws_use_location=os.getenv("AWS_USE_LOCATION", "false").strip().lower()
        in {"1", "true", "yes"},
        routing_provider_priority=(
            os.getenv("ROUTING_PROVIDER_PRIORITY", "auto").strip().lower() or "auto"
        ),
        bedrock_model_id=os.getenv("BEDROCK_MODEL_ID", "").strip(),
        cloudwatch_namespace=os.getenv("CLOUDWATCH_NAMESPACE", "").strip(),
        s3_bucket=os.getenv("FASTROUTE_S3_BUCKET", "").strip(),
        s3_open_data_prefix=os.getenv("FASTROUTE_S3_OPEN_DATA_PREFIX", "open_data").strip("/"),
        corridor_s3_key=os.getenv("FASTROUTE_CORRIDOR_S3_KEY", "corridor_graph.json").strip(),
        ddb_table=os.getenv(
            "FASTROUTE_DDB_TABLE",
            "FastRouteState" if os.getenv("AWS_LAMBDA_FUNCTION_NAME") else "",
        ).strip(),
        sns_topic_arn=os.getenv("FASTROUTE_SNS_TOPIC_ARN", "").strip(),
        aws_region=os.getenv("AWS_REGION", "ap-south-1").strip(),
        cors_origins=origins or default_origins,
        cache_ttl_seconds=_parse_int("CACHE_TTL_SECONDS", 300),
        hysteresis_min_savings_min=_parse_float("HYSTERESIS_MIN_SAVINGS_MIN", 15.0),
        hysteresis_min_catch_prob=_parse_float("HYSTERESIS_MIN_CATCH_PROB", 0.80),
        http_timeout_seconds=_parse_float("HTTP_TIMEOUT_SECONDS", 4.0),
    )
