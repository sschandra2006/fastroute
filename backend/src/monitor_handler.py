"""EventBridge-scheduled corridor watcher that logs snapshots and publishes SNS alerts."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from config import get_settings
from data.aws_services import _get_aws_client, _get_ddb_table, emit_cloudwatch_metrics
from data.gtfs_loader import load_corridor_graph
from data.traffic import fetch_corridor_segments
from data.weather import fetch_corridor_weather
from engine.router import optimize_corridor
from models import OptimizeRequest

logger = logging.getLogger(__name__)


async def _run_check() -> dict[str, Any]:
    t0 = time.perf_counter()
    cfg = get_settings()
    graph = load_corridor_graph()
    segments = await fetch_corridor_segments(graph, cfg)
    weather = await fetch_corridor_weather(cfg)
    result = optimize_corridor(OptimizeRequest(), graph, segments, weather, cfg)

    if cfg.cloudwatch_namespace and result.routes:
        await emit_cloudwatch_metrics(
            len(result.routes),
            result.routes[0].expected_duration_min,
            (time.perf_counter() - t0) * 1000.0,
            cfg,
        )

    if cfg.ddb_table:
        try:
            ddb = _get_ddb_table(cfg.ddb_table, cfg.aws_region)
            ddb.put_item(
                Item={
                    "pk": f"monitor:{int(time.time())}:{uuid.uuid4().hex[:8]}",
                    "expires_at": int(time.time()) + 86400,
                    "should_switch": result.switch_decision.should_switch,
                    "headline": result.switch_decision.headline,
                    "payload": json.dumps(result.switch_decision.model_dump()),
                }
            )
        except (BotoCoreError, ClientError) as exc:
            logger.warning("Monitor DynamoDB put_item failed: %s", type(exc).__name__)

    if cfg.sns_topic_arn and result.switch_decision.should_switch:
        try:
            sns = _get_aws_client("sns", cfg.aws_region)
            sns.publish(
                TopicArn=cfg.sns_topic_arn,
                Subject=f"Fast Route Alert: {result.switch_decision.headline}",
                Message=result.switch_decision.reason,
            )
        except (BotoCoreError, ClientError) as exc:
            logger.warning("Monitor SNS publish failed: %s", type(exc).__name__)

    return {
        "status": "checked",
        "should_switch": result.switch_decision.should_switch,
        "headline": result.switch_decision.headline,
    }


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """AWS Lambda entrypoint triggered by EventBridge schedule."""
    _ = event, context
    return asyncio.run(_run_check())
