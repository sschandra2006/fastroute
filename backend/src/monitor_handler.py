"""EventBridge-scheduled corridor watcher that logs snapshots and publishes SNS alerts."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from config import get_settings
from data.gtfs_loader import load_corridor_graph
from data.traffic import fetch_corridor_segments
from data.weather import fetch_corridor_weather
from engine.router import optimize_corridor
from models import OptimizeRequest


async def _run_check() -> dict[str, Any]:
    cfg = get_settings()
    graph = load_corridor_graph()
    segments = await fetch_corridor_segments(graph, cfg)
    weather = await fetch_corridor_weather(cfg)
    result = optimize_corridor(OptimizeRequest(), graph, segments, weather, cfg)

    if cfg.ddb_table:
        try:
            ddb = boto3.resource("dynamodb", region_name=cfg.aws_region).Table(cfg.ddb_table)
            ddb.put_item(
                Item={
                    "pk": f"monitor:{int(time.time())}",
                    "expires_at": int(time.time()) + 86400,
                    "should_switch": result.switch_decision.should_switch,
                    "headline": result.switch_decision.headline,
                    "payload": json.dumps(result.switch_decision.model_dump()),
                }
            )
        except (BotoCoreError, ClientError):
            pass

    if cfg.sns_topic_arn and result.switch_decision.should_switch:
        try:
            sns = boto3.client("sns", region_name=cfg.aws_region)
            sns.publish(
                TopicArn=cfg.sns_topic_arn,
                Subject=f"Fast Route Alert: {result.switch_decision.headline}",
                Message=result.switch_decision.reason,
            )
        except (BotoCoreError, ClientError):
            pass

    return {
        "status": "checked",
        "should_switch": result.switch_decision.should_switch,
        "headline": result.switch_decision.headline,
    }


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """AWS Lambda entrypoint triggered by EventBridge schedule."""
    _ = event, context
    return asyncio.run(_run_check())
