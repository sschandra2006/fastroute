"""Amadeus Self-Service Flight Offers API client (live flights & INR fares)."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from config import Settings

_IST = ZoneInfo("Asia/Kolkata")
_TOKEN_CACHE: tuple[float, str] | None = None
_OFFER_CACHE: dict[tuple[str, str, str], tuple[float, list[LiveFlightOffer]]] = {}


@dataclass(frozen=True)
class LiveFlightOffer:
    """Real scheduled commercial flight offer returned by Amadeus Flight Offers API."""

    carrier: str
    flight_code: str
    origin_iata: str
    dest_iata: str
    departure_iso: str
    arrival_iso: str
    duration_min: float
    stops: int
    price_inr: float


def _parse_iso_duration_min(raw: str) -> float:
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?", raw.strip())
    if not m:
        return 90.0
    hours = int(m.group(1) or 0)
    mins = int(m.group(2) or 0)
    return float(max(35, hours * 60 + mins))


async def _get_amadeus_token(client: httpx.AsyncClient, settings: Settings) -> str | None:
    global _TOKEN_CACHE
    now = time.time()
    if _TOKEN_CACHE and _TOKEN_CACHE[0] > now + 30.0:
        return _TOKEN_CACHE[1]
    try:
        resp = await client.post(
            f"{settings.amadeus_host}/v1/security/oauth2/token",
            data={
                "grant_type": "client_credentials",
                "client_id": settings.amadeus_client_id,
                "client_secret": settings.amadeus_client_secret,
            },
        )
        resp.raise_for_status()
        payload = resp.json()
        token = str(payload["access_token"])
        expires_in = float(payload.get("expires_in", 1799))
        _TOKEN_CACHE = (now + expires_in, token)
        return token
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return None


async def fetch_live_flight_offers(
    origin_iata: str,
    dest_iata: str,
    settings: Settings,
) -> list[LiveFlightOffer]:
    """Fetch live commercial flights & INR prices via Amadeus if credentials exist."""
    if not settings.amadeus_client_id or not settings.amadeus_client_secret:
        return []
    dep_date = (datetime.now(_IST) + timedelta(days=1)).strftime("%Y-%m-%d")
    cache_key = (origin_iata, dest_iata, dep_date)
    now = time.time()
    cached = _OFFER_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    try:
        async with httpx.AsyncClient(timeout=max(5.0, settings.http_timeout_seconds)) as client:
            token = await _get_amadeus_token(client, settings)
            if not token:
                return []
            resp = await client.get(
                f"{settings.amadeus_host}/v2/shopping/flight-offers",
                headers={"Authorization": f"Bearer {token}"},
                params={
                    "originLocationCode": origin_iata,
                    "destinationLocationCode": dest_iata,
                    "departureDate": dep_date,
                    "adults": 1,
                    "currencyCode": "INR",
                    "max": 3,
                },
            )
            resp.raise_for_status()
            offers: list[LiveFlightOffer] = []
            for item in resp.json().get("data", []):
                itin = (item.get("itineraries") or [{}])[0]
                segs = itin.get("segments") or []
                if not segs:
                    continue
                first_seg, last_seg = segs[0], segs[-1]
                carrier = str(first_seg.get("carrierCode") or "")
                num = str(first_seg.get("number") or "")
                price_raw = (item.get("price") or {}).get("total")
                if not price_raw:
                    continue
                offers.append(
                    LiveFlightOffer(
                        carrier=carrier,
                        flight_code=f"{carrier}-{num}".strip("-"),
                        origin_iata=origin_iata,
                        dest_iata=dest_iata,
                        departure_iso=str((first_seg.get("departure") or {}).get("at") or ""),
                        arrival_iso=str((last_seg.get("arrival") or {}).get("at") or ""),
                        duration_min=_parse_iso_duration_min(str(itin.get("duration") or "")),
                        stops=max(0, len(segs) - 1),
                        price_inr=round(float(price_raw)),
                    )
                )
            _OFFER_CACHE[cache_key] = (now + max(300.0, float(settings.cache_ttl_seconds)), offers)
            return offers
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return []
