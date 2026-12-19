"""Live Flight Offers & Schedules client (SerpApi Google Flights, SearchApi, Aviationstack)."""

from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from config import Settings
from data.aws_services import ddb_cache_get, ddb_cache_put

_IST = ZoneInfo("Asia/Kolkata")
_FLIGHT_CACHE_TTL = 3600
_OFFER_CACHE: dict[tuple[str, str, str], tuple[float, list[LiveFlightOffer]]] = {}


@dataclass(frozen=True)
class LiveFlightOffer:
    """Real scheduled commercial flight offer with INR fare (when provided) and timing."""

    carrier: str
    flight_code: str
    origin_iata: str
    dest_iata: str
    departure_iso: str
    arrival_iso: str
    duration_min: float
    stops: int
    price_inr: float


def _normalize_iso_time(raw: str) -> str:
    text = raw.strip()
    if not text:
        return ""
    # SerpApi/SearchApi return "YYYY-MM-DD HH:MM" while ISO strings have "T".
    if " " in text and "T" not in text:
        return text.replace(" ", "T", 1)
    return text


def _parse_google_flights_payload(
    payload: dict[str, Any],
    origin_iata: str,
    dest_iata: str,
) -> list[LiveFlightOffer]:
    """Parse Google Flights JSON structure shared by SerpApi and SearchApi."""
    groups = [
        *(payload.get("best_flights") or []),
        *(payload.get("other_flights") or []),
    ]
    offers: list[LiveFlightOffer] = []
    for itin in groups[:5]:
        if not isinstance(itin, dict):
            continue
        legs = itin.get("flights") or []
        if not isinstance(legs, list) or not legs:
            continue
        first_leg = legs[0]
        last_leg = legs[-1]
        if not isinstance(first_leg, dict) or not isinstance(last_leg, dict):
            continue
        price_raw = itin.get("price")
        if price_raw is None:
            continue
        try:
            price_val = round(float(str(price_raw).replace(",", "").lstrip("₹$INR ")))
        except ValueError:
            continue
        if price_val <= 0:
            continue
        total_dur = float(itin.get("total_duration") or first_leg.get("duration") or 90.0)
        airline = str(first_leg.get("airline") or "").strip()
        flight_num = str(first_leg.get("flight_number") or airline).strip()
        dep_time = _normalize_iso_time(
            str((first_leg.get("departure_airport") or {}).get("time") or "")
        )
        arr_time = _normalize_iso_time(
            str((last_leg.get("arrival_airport") or {}).get("time") or "")
        )
        offers.append(
            LiveFlightOffer(
                carrier=airline,
                flight_code=flight_num,
                origin_iata=origin_iata,
                dest_iata=dest_iata,
                departure_iso=dep_time,
                arrival_iso=arr_time,
                duration_min=max(35.0, round(total_dur, 1)),
                stops=max(0, len(legs) - 1),
                price_inr=float(price_val),
            )
        )
    offers.sort(key=lambda o: (o.price_inr, o.duration_min))
    return offers[:3]


def _parse_aviationstack_payload(
    payload: dict[str, Any],
    origin_iata: str,
    dest_iata: str,
) -> list[LiveFlightOffer]:
    offers: list[LiveFlightOffer] = []
    for item in (payload.get("data") or [])[:5]:
        if not isinstance(item, dict):
            continue
        airline_obj = item.get("airline") or {}
        flight_obj = item.get("flight") or {}
        dep_obj = item.get("departure") or {}
        arr_obj = item.get("arrival") or {}
        dep_iso = str(dep_obj.get("scheduled") or dep_obj.get("estimated") or "")
        arr_iso = str(arr_obj.get("scheduled") or arr_obj.get("estimated") or "")
        dur_min = 90.0
        if dep_iso and arr_iso:
            try:
                t0 = datetime.fromisoformat(dep_iso.replace("Z", "+00:00"))
                t1 = datetime.fromisoformat(arr_iso.replace("Z", "+00:00"))
                diff = (t1 - t0).total_seconds() / 60.0
                if diff >= 30.0:
                    dur_min = round(diff, 1)
            except ValueError:
                pass
        carrier = str(airline_obj.get("name") or airline_obj.get("iata") or "").strip()
        code = str(flight_obj.get("iata") or flight_obj.get("number") or carrier).strip()
        if not code:
            continue
        offers.append(
            LiveFlightOffer(
                carrier=carrier,
                flight_code=code,
                origin_iata=origin_iata,
                dest_iata=dest_iata,
                departure_iso=dep_iso,
                arrival_iso=arr_iso,
                duration_min=dur_min,
                stops=0,
                price_inr=0.0,
            )
        )
    return offers[:3]


async def fetch_live_flight_offers(
    origin_iata: str,
    dest_iata: str,
    settings: Settings,
    depart_dt: datetime | None = None,
) -> list[LiveFlightOffer]:
    """Fetch live commercial flights & INR prices via SerpApi, SearchApi, or Aviationstack."""
    if not (settings.serpapi_key or settings.searchapi_key or settings.aviationstack_key):
        return []
    now_ist = datetime.now(_IST)
    if depart_dt is not None:
        target = depart_dt.astimezone(_IST) if depart_dt.tzinfo else depart_dt.replace(tzinfo=_IST)
        dep_date = (
            target.strftime("%Y-%m-%d")
            if target.date() >= now_ist.date()
            else now_ist.strftime("%Y-%m-%d")
        )
    else:
        dep_date = (now_ist + timedelta(days=1)).strftime("%Y-%m-%d")
    cache_key = (origin_iata, dest_iata, dep_date)
    now = time.time()
    cached = _OFFER_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    ddb_key = f"flight:{origin_iata}:{dest_iata}:{dep_date}"
    ddb_hit = await asyncio.to_thread(ddb_cache_get, ddb_key, settings)
    if ddb_hit is not None:
        try:
            loaded = [LiveFlightOffer(**item) for item in ddb_hit.get("offers", [])]
            if loaded:
                _OFFER_CACHE[cache_key] = (now + _FLIGHT_CACHE_TTL, loaded)
                return loaded
        except (TypeError, ValueError):
            pass

    offers: list[LiveFlightOffer] = []
    async with httpx.AsyncClient(timeout=max(5.0, settings.http_timeout_seconds)) as client:
        if settings.serpapi_key and not offers:
            try:
                resp = await client.get(
                    "https://serpapi.com/search.json",
                    params={
                        "engine": "google_flights",
                        "departure_id": origin_iata,
                        "arrival_id": dest_iata,
                        "type": "2",
                        "outbound_date": dep_date,
                        "currency": "INR",
                        "hl": "en",
                        "gl": "in",
                        "api_key": settings.serpapi_key,
                    },
                )
                resp.raise_for_status()
                offers = _parse_google_flights_payload(resp.json(), origin_iata, dest_iata)
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                offers = []

        if settings.searchapi_key and not offers:
            try:
                resp = await client.get(
                    "https://www.searchapi.io/api/v1/search",
                    params={
                        "engine": "google_flights",
                        "departure_id": origin_iata,
                        "arrival_id": dest_iata,
                        "flight_type": "one_way",
                        "outbound_date": dep_date,
                        "currency": "INR",
                        "gl": "in",
                        "hl": "en",
                        "api_key": settings.searchapi_key,
                    },
                )
                resp.raise_for_status()
                offers = _parse_google_flights_payload(resp.json(), origin_iata, dest_iata)
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                offers = []

        if settings.aviationstack_key and not offers:
            try:
                resp = await client.get(
                    "http://api.aviationstack.com/v1/flights",
                    params={
                        "access_key": settings.aviationstack_key,
                        "dep_iata": origin_iata,
                        "arr_iata": dest_iata,
                        "limit": 3,
                    },
                )
                resp.raise_for_status()
                offers = _parse_aviationstack_payload(resp.json(), origin_iata, dest_iata)
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                offers = []

    if offers:
        _OFFER_CACHE[cache_key] = (now + _FLIGHT_CACHE_TTL, offers)
        await asyncio.to_thread(
            ddb_cache_put,
            ddb_key,
            {"offers": [asdict(o) for o in offers]},
            _FLIGHT_CACHE_TTL,
            settings,
        )
    return offers
