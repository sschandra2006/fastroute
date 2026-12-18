"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the Fast Route backend."""

    google_maps_api_key: str
    tomtom_api_key: str
    amadeus_client_id: str
    amadeus_client_secret: str
    amadeus_host: str
    s3_bucket: str
    corridor_s3_key: str
    ddb_table: str
    sns_topic_arn: str
    aws_region: str
    cors_origins: tuple[str, ...]
    cache_ttl_seconds: int
    hysteresis_min_savings_min: float
    hysteresis_min_catch_prob: float
    http_timeout_seconds: float


def get_settings() -> Settings:
    """Build immutable settings from environment variables with safe local defaults."""
    raw_origins = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    )
    origins = tuple(o.strip() for o in raw_origins.split(",") if o.strip())
    return Settings(
        google_maps_api_key=os.getenv("GOOGLE_MAPS_API_KEY", "").strip(),
        tomtom_api_key=os.getenv("TOMTOM_API_KEY", "").strip(),
        amadeus_client_id=os.getenv("AMADEUS_CLIENT_ID", "").strip(),
        amadeus_client_secret=os.getenv("AMADEUS_CLIENT_SECRET", "").strip(),
        amadeus_host=os.getenv(
            "AMADEUS_HOST", "https://test.api.amadeus.com"
        ).strip().rstrip("/"),
        s3_bucket=os.getenv("FASTROUTE_S3_BUCKET", "").strip(),
        corridor_s3_key=os.getenv("FASTROUTE_CORRIDOR_S3_KEY", "corridor_graph.json").strip(),
        ddb_table=os.getenv("FASTROUTE_DDB_TABLE", "FastRouteState").strip(),
        sns_topic_arn=os.getenv("FASTROUTE_SNS_TOPIC_ARN", "").strip(),
        aws_region=os.getenv("AWS_REGION", "ap-south-1").strip(),
        cors_origins=origins or ("*",),
        cache_ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS", "300")),
        hysteresis_min_savings_min=float(os.getenv("HYSTERESIS_MIN_SAVINGS_MIN", "15.0")),
        hysteresis_min_catch_prob=float(os.getenv("HYSTERESIS_MIN_CATCH_PROB", "0.80")),
        http_timeout_seconds=float(os.getenv("HTTP_TIMEOUT_SECONDS", "4.0")),
    )
