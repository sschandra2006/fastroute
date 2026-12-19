"""Dynamic open-data loaders: DataMeet Railways, OurAirports India, and OSM Overpass."""

from __future__ import annotations

import asyncio
import contextlib
import csv
import io
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import httpx

from config import Settings
from data.aws_services import ddb_cache_get, ddb_cache_put, s3_read_json, s3_write_json
from data.multimodal_hubs import (
    AIRPORT_HUBS,
    BUS_HUBS,
    MAJOR_GATEWAY_AIRPORT_IDS,
    METRO_HUBS,
    RAIL_HUBS,
    TransitHub,
    dist_km,
)

_CACHE_DIR = (
    Path("/tmp/fastroute_cache")
    if os.getenv("AWS_LAMBDA_FUNCTION_NAME")
    else Path(__file__).resolve().parent / ".cache"
)
_STATIONS_INDEX_PATH = _CACHE_DIR / "rail_stations.json"
_TRAINS_INDEX_PATH = _CACHE_DIR / "rail_trains.json"
_AIRPORTS_INDEX_PATH = _CACHE_DIR / "airports_in.json"
_TTL_SECONDS = 7 * 24 * 3600

_DATAMEET_STATIONS_URL = (
    "https://raw.githubusercontent.com/datameet/railways/master/stations.json"
)
_DATAMEET_TRAINS_URL = (
    "https://raw.githubusercontent.com/datameet/railways/master/trains.json"
)
_OURAIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
_OVERPASS_URL = "https://overpass-api.de/api/interpreter"

_LOAD_LOCK = asyncio.Lock()
_LOADED = False

_DYNAMIC_RAIL_MAJOR: tuple[TransitHub, ...] = ()
_DYNAMIC_RAIL_ALL: tuple[TransitHub, ...] = ()
_DYNAMIC_AIRPORTS: tuple[TransitHub, ...] = ()
_DYNAMIC_MAJOR_AIR_IDS: frozenset[str] = MAJOR_GATEWAY_AIRPORT_IDS
_TRAIN_ROUTES: list[dict[str, object]] = []

_OVERPASS_CACHE: dict[tuple[float, float], tuple[float, list[TransitHub], list[TransitHub]]] = {}


@dataclass(frozen=True)
class MatchedTrain:
    """Real scheduled Indian Railways service matching two corridor coordinates."""

    number: str
    name: str
    train_type: str
    from_code: str
    to_code: str
    departure: str
    arrival: str
    duration_min: float
    distance_km: float
    points: list[tuple[float, float]]


def _is_fresh(path: Path) -> bool:
    return path.exists() and (time.time() - path.stat().st_mtime) < _TTL_SECONDS


def _downsample_coords(raw_coords: list[list[float]], max_pts: int = 120) -> list[list[float]]:
    if len(raw_coords) <= max_pts:
        return [[round(float(c[1]), 4), round(float(c[0]), 4)] for c in raw_coords if len(c) >= 2]
    step = (len(raw_coords) - 1) / (max_pts - 1)
    out: list[list[float]] = []
    for k in range(max_pts):
        pt = raw_coords[round(k * step)]
        if len(pt) >= 2:
            out.append([round(float(pt[1]), 4), round(float(pt[0]), 4)])
    return out


def _build_indexes_sync(
    stations_bytes: bytes | None,
    trains_bytes: bytes | None,
    airports_bytes: bytes | None,
) -> None:
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    major_codes: set[str] = {h.code for h in RAIL_HUBS}

    if trains_bytes:
        raw_trains = json.loads(trains_bytes).get("features", [])
        train_rows: list[dict[str, object]] = []
        for feat in raw_trains:
            props = feat.get("properties") or {}
            geom = feat.get("geometry") or {}
            coords = geom.get("coordinates") or []
            if geom.get("type") != "LineString" or len(coords) < 2:
                continue
            pts = _downsample_coords(coords)
            if len(pts) < 2:
                continue
            fc = str(props.get("from_station_code") or "").strip()
            tc = str(props.get("to_station_code") or "").strip()
            if fc:
                major_codes.add(fc)
            if tc:
                major_codes.add(tc)
            dur_h = float(props.get("duration_h") or 0)
            dur_m = float(props.get("duration_m") or 0)
            total_min = round(max(20.0, dur_h * 60.0 + dur_m), 1)
            lats = [p[0] for p in pts]
            lons = [p[1] for p in pts]
            train_rows.append(
                {
                    "n": str(props.get("number") or ""),
                    "nm": str(props.get("name") or "Express"),
                    "tp": str(props.get("type") or "Exp"),
                    "fc": fc,
                    "tc": tc,
                    "dep": str(props.get("departure") or "")[:5],
                    "arr": str(props.get("arrival") or "")[:5],
                    "dur": total_min,
                    "km": float(props.get("distance") or 0.0),
                    "bb": [min(lats), max(lats), min(lons), max(lons)],
                    "pts": pts,
                }
            )
        _TRAINS_INDEX_PATH.write_text(json.dumps(train_rows), encoding="utf-8")

    if stations_bytes:
        raw_st = json.loads(stations_bytes).get("features", [])
        st_rows: list[dict[str, object]] = []
        for feat in raw_st:
            geom = feat.get("geometry") or {}
            coords = geom.get("coordinates") if isinstance(geom, dict) else None
            if not coords or len(coords) < 2:
                continue
            props = feat.get("properties") or {}
            code = str(props.get("code") or "").strip()
            name = str(props.get("name") or "").strip()
            if not code or not name or code.startswith("XX-"):
                continue
            st_rows.append(
                {
                    "c": code,
                    "n": f"{name} ({code})",
                    "lat": round(float(coords[1]), 4),
                    "lon": round(float(coords[0]), 4),
                    "mj": code in major_codes,
                }
            )
        _STATIONS_INDEX_PATH.write_text(json.dumps(st_rows), encoding="utf-8")

    if airports_bytes:
        reader = csv.DictReader(io.StringIO(airports_bytes.decode("utf-8", errors="ignore")))
        ap_rows: list[dict[str, object]] = []
        for row in reader:
            if row.get("iso_country") != "IN" or row.get("scheduled_service") != "yes":
                continue
            iata = (row.get("iata_code") or "").strip().upper()
            if len(iata) != 3:
                continue
            ap_type = row.get("type") or ""
            if ap_type not in {"large_airport", "medium_airport", "small_airport"}:
                continue
            try:
                lat = round(float(row["latitude_deg"]), 4)
                lon = round(float(row["longitude_deg"]), 4)
            except (KeyError, TypeError, ValueError):
                continue
            city = (row.get("municipality") or row.get("name") or iata).strip()
            ap_rows.append(
                {
                    "c": iata,
                    "n": f"{city} Airport ({iata})",
                    "lat": lat,
                    "lon": lon,
                    "lg": ap_type == "large_airport",
                }
            )
        _AIRPORTS_INDEX_PATH.write_text(json.dumps(ap_rows), encoding="utf-8")


def _hydrate_from_disk() -> None:
    global _DYNAMIC_RAIL_MAJOR, _DYNAMIC_RAIL_ALL, _DYNAMIC_AIRPORTS
    global _DYNAMIC_MAJOR_AIR_IDS, _TRAIN_ROUTES

    curated_r = {h.code: h for h in RAIL_HUBS}
    if _STATIONS_INDEX_PATH.exists():
        raw_st = json.loads(_STATIONS_INDEX_PATH.read_text(encoding="utf-8"))
        all_st: list[TransitHub] = []
        major_st: list[TransitHub] = []
        seen_codes: set[str] = set()
        for row in raw_st:
            code = str(row["c"])
            if code in seen_codes:
                continue
            seen_codes.add(code)
            hub = curated_r.get(code) or TransitHub(
                id=f"R_{code}",
                code=code,
                name=str(row["n"]),
                lat=float(row["lat"]),
                lon=float(row["lon"]),
                kind="train",
            )
            all_st.append(hub)
            if row.get("mj") or code in curated_r:
                major_st.append(hub)
        for h in RAIL_HUBS:
            if h.code not in seen_codes:
                all_st.append(h)
                major_st.append(h)
        _DYNAMIC_RAIL_ALL = tuple(all_st)
        _DYNAMIC_RAIL_MAJOR = tuple(major_st)

    if _TRAINS_INDEX_PATH.exists():
        _TRAIN_ROUTES = json.loads(_TRAINS_INDEX_PATH.read_text(encoding="utf-8"))

    curated_a = {h.code: h for h in AIRPORT_HUBS}
    if _AIRPORTS_INDEX_PATH.exists():
        raw_ap = json.loads(_AIRPORTS_INDEX_PATH.read_text(encoding="utf-8"))
        ap_list: list[TransitHub] = []
        major_ids: set[str] = set(MAJOR_GATEWAY_AIRPORT_IDS)
        seen_iata: set[str] = set()
        for row in raw_ap:
            iata = str(row["c"])
            if iata in seen_iata:
                continue
            seen_iata.add(iata)
            hub = curated_a.get(iata) or TransitHub(
                id=f"A_{iata}",
                code=iata,
                name=str(row["n"]),
                lat=float(row["lat"]),
                lon=float(row["lon"]),
                kind="airplane",
            )
            ap_list.append(hub)
            if row.get("lg"):
                major_ids.add(hub.id)
        for h in AIRPORT_HUBS:
            if h.code not in seen_iata:
                ap_list.append(h)
        _DYNAMIC_AIRPORTS = tuple(ap_list)
        _DYNAMIC_MAJOR_AIR_IDS = frozenset(major_ids)


async def ensure_open_datasets_loaded(
    timeout_s: float = 8.0,
    settings: Settings | None = None,
) -> None:
    """Hydrate open India rail & airport datasets from local cache, Amazon S3, or GitHub/CSV."""
    global _LOADED
    if _LOADED:
        return
    async with _LOAD_LOCK:
        if _LOADED:
            return
        need_st = not _is_fresh(_STATIONS_INDEX_PATH)
        need_tr = not _is_fresh(_TRAINS_INDEX_PATH)
        need_ap = not _is_fresh(_AIRPORTS_INDEX_PATH)

        if (need_st or need_tr or need_ap) and settings and settings.s3_bucket:
            _CACHE_DIR.mkdir(parents=True, exist_ok=True)
            prefix = settings.s3_open_data_prefix
            for needed, path, s3_name in (
                (need_st, _STATIONS_INDEX_PATH, f"{prefix}/rail_stations.json"),
                (need_tr, _TRAINS_INDEX_PATH, f"{prefix}/rail_trains.json"),
                (need_ap, _AIRPORTS_INDEX_PATH, f"{prefix}/airports_in.json"),
            ):
                if needed:
                    s3_obj = await asyncio.to_thread(s3_read_json, s3_name, settings)
                    if s3_obj is not None:
                        await asyncio.to_thread(
                            path.write_text, json.dumps(s3_obj), "utf-8"
                        )
            need_st = not _is_fresh(_STATIONS_INDEX_PATH)
            need_tr = not _is_fresh(_TRAINS_INDEX_PATH)
            need_ap = not _is_fresh(_AIRPORTS_INDEX_PATH)

        if need_st or need_tr or need_ap:
            try:
                async with httpx.AsyncClient(timeout=timeout_s) as client:
                    st_b: bytes | None = None
                    tr_b: bytes | None = None
                    ap_b: bytes | None = None
                    reqs = []
                    if need_st:
                        reqs.append(("st", client.get(_DATAMEET_STATIONS_URL)))
                    if need_tr:
                        reqs.append(("tr", client.get(_DATAMEET_TRAINS_URL)))
                    if need_ap:
                        reqs.append(("ap", client.get(_OURAIRPORTS_URL)))
                    resps = await asyncio.gather(*(r[1] for r in reqs), return_exceptions=True)
                    for (tag, _), res in zip(reqs, resps, strict=True):
                        if isinstance(res, httpx.Response) and res.status_code == 200:
                            if tag == "st":
                                st_b = res.content
                            elif tag == "tr":
                                tr_b = res.content
                            elif tag == "ap":
                                ap_b = res.content
                    await asyncio.to_thread(_build_indexes_sync, st_b, tr_b, ap_b)
                    if settings and settings.s3_bucket:
                        prefix = settings.s3_open_data_prefix
                        for path, s3_name in (
                            (_STATIONS_INDEX_PATH, f"{prefix}/rail_stations.json"),
                            (_TRAINS_INDEX_PATH, f"{prefix}/rail_trains.json"),
                            (_AIRPORTS_INDEX_PATH, f"{prefix}/airports_in.json"),
                        ):
                            if path.exists():
                                raw_txt = await asyncio.to_thread(path.read_text, "utf-8")
                                data = json.loads(raw_txt)
                                await asyncio.to_thread(s3_write_json, s3_name, data, settings)
            except (httpx.HTTPError, OSError, ValueError):
                pass
        with contextlib.suppress(OSError, ValueError):
            await asyncio.to_thread(_hydrate_from_disk)
        if _STATIONS_INDEX_PATH.exists() and _AIRPORTS_INDEX_PATH.exists():
            _LOADED = True


def get_rail_hubs(major_only: bool = True) -> tuple[TransitHub, ...]:
    """Return dynamic Indian Railway stations (8,000+ index with curated fallback)."""
    if not _LOADED and _STATIONS_INDEX_PATH.exists():
        _hydrate_from_disk()
    if major_only and _DYNAMIC_RAIL_MAJOR:
        return _DYNAMIC_RAIL_MAJOR
    if _DYNAMIC_RAIL_ALL:
        return _DYNAMIC_RAIL_ALL
    return RAIL_HUBS


def get_airport_hubs() -> tuple[TransitHub, ...]:
    """Return all scheduled Indian airports dynamically via OurAirports."""
    if not _LOADED and _AIRPORTS_INDEX_PATH.exists():
        _hydrate_from_disk()
    return _DYNAMIC_AIRPORTS or AIRPORT_HUBS


def get_major_gateway_airport_ids() -> frozenset[str]:
    if not _LOADED and _AIRPORTS_INDEX_PATH.exists():
        _hydrate_from_disk()
    return _DYNAMIC_MAJOR_AIR_IDS


def minutes_until_departure(
    hhmm_str: str,
    station_arrive_dt: datetime,
    min_buffer_min: float = 20.0,
) -> float | None:
    """Return minutes until next daily scheduled departure after arriving at station."""
    cleaned = hhmm_str.strip()
    if not cleaned or ":" not in cleaned:
        return None
    parts = cleaned.split(":")
    try:
        dep_h = int(parts[0])
        dep_m = int(parts[1])
    except ValueError:
        return None
    if not (0 <= dep_h <= 23 and 0 <= dep_m <= 59):
        return None
    dep_total = dep_h * 60 + dep_m
    arr_total = station_arrive_dt.hour * 60 + station_arrive_dt.minute
    wait = (dep_total - arr_total) % 1440
    if wait < min_buffer_min:
        wait += 1440
    return float(wait)


def find_real_trains_between(
    a_lat: float,
    a_lon: float,
    b_lat: float,
    b_lon: float,
    a_code: str | None = None,
    b_code: str | None = None,
    limit: int = 4,
    depart_dt: datetime | None = None,
) -> list[MatchedTrain]:
    """Find real scheduled Indian Railways trains from DataMeet whose track connects A -> B."""
    if not _LOADED and _TRAINS_INDEX_PATH.exists():
        _hydrate_from_disk()
    if not _TRAIN_ROUTES:
        return []

    direct = dist_km(a_lat, a_lon, b_lat, b_lon)
    direct_hits: list[tuple[float, MatchedTrain]] = []
    corridor_hits: list[tuple[float, MatchedTrain]] = []

    for row in _TRAIN_ROUTES:
        fc = str(row["fc"])
        tc = str(row["tc"])
        pts_raw = row["pts"]
        if not isinstance(pts_raw, list) or len(pts_raw) < 2:
            continue

        if a_code and b_code and fc == a_code and tc == b_code:
            pts = [(float(p[0]), float(p[1])) for p in pts_raw]
            dur = float(row["dur"])  # type: ignore[arg-type]
            km_v = float(row["km"])  # type: ignore[arg-type]
            dep_str = str(row["dep"])
            wait_pen = 0.0
            if depart_dt is not None:
                w = minutes_until_departure(dep_str, depart_dt)
                if w is not None:
                    wait_pen = w * 0.65
            direct_hits.append(
                (
                    dur + wait_pen,
                    MatchedTrain(
                        number=str(row["n"]),
                        name=str(row["nm"]),
                        train_type=str(row["tp"]),
                        from_code=fc,
                        to_code=tc,
                        departure=dep_str,
                        arrival=str(row["arr"]),
                        duration_min=dur,
                        distance_km=km_v if km_v > 0 else round(direct * 1.15, 1),
                        points=pts,
                    ),
                )
            )
            continue

        if len(direct_hits) >= max(limit, 8):
            continue

        bb = row["bb"]
        if not isinstance(bb, list) or len(bb) < 4:
            continue
        min_lat, max_lat, min_lon, max_lon = (
            float(bb[0]) - 0.3,
            float(bb[1]) + 0.3,
            float(bb[2]) - 0.3,
            float(bb[3]) + 0.3,
        )
        if not (
            min_lat <= a_lat <= max_lat
            and min_lon <= a_lon <= max_lon
            and min_lat <= b_lat <= max_lat
            and min_lon <= b_lon <= max_lon
        ):
            continue

        best_i, best_d_a = -1, 999.0
        best_j, best_d_b = -1, 999.0
        for idx, pt in enumerate(pts_raw):
            plat, plon = float(pt[0]), float(pt[1])
            da = dist_km(a_lat, a_lon, plat, plon)
            if da < best_d_a:
                best_d_a, best_i = da, idx
        if best_d_a > 28.0 or best_i < 0:
            continue
        for idx in range(best_i + 1, len(pts_raw)):
            pt = pts_raw[idx]
            plat, plon = float(pt[0]), float(pt[1])
            db = dist_km(b_lat, b_lon, plat, plon)
            if db < best_d_b:
                best_d_b, best_j = db, idx
        if best_d_b <= 28.0 and best_j > best_i:
            sub = [
                (float(pts_raw[k][0]), float(pts_raw[k][1]))
                for k in range(best_i, best_j + 1)
            ]
            if len(sub) >= 2:
                cum_km = 0.0
                seg_km = 0.0
                for k in range(1, len(pts_raw)):
                    d_step = dist_km(
                        float(pts_raw[k - 1][0]),
                        float(pts_raw[k - 1][1]),
                        float(pts_raw[k][0]),
                        float(pts_raw[k][1]),
                    )
                    cum_km += d_step
                    if best_i < k <= best_j:
                        seg_km += d_step
                seg_ratio = (
                    seg_km / cum_km
                    if cum_km > 0.1
                    else (best_j - best_i) / max(1, len(pts_raw) - 1)
                )
                full_km = float(row["km"]) or max(cum_km, direct * 1.15)  # type: ignore[arg-type]
                full_dur = float(row["dur"]) or max(45.0, (full_km / 60.0) * 60.0)  # type: ignore[arg-type]
                est_km = round(max(direct * 1.02, full_km * seg_ratio), 1)
                est_dur = round(max(45.0, full_dur * seg_ratio), 1)
                dep_str = str(row["dep"])
                wait_pen = 0.0
                if depart_dt is not None and a_code and fc == a_code:
                    w = minutes_until_departure(dep_str, depart_dt)
                    if w is not None:
                        wait_pen = w * 0.65
                score = (
                    best_d_a
                    + best_d_b
                    + est_km * 0.08
                    + wait_pen
                    + (0.0 if row["tp"] in {"SF", "Exp"} else 30.0)
                )
                corridor_hits.append(
                    (
                        score,
                        MatchedTrain(
                            number=str(row["n"]),
                            name=str(row["nm"]),
                            train_type=str(row["tp"]),
                            from_code=fc,
                            to_code=tc,
                            departure=dep_str,
                            arrival=str(row["arr"]),
                            duration_min=est_dur,
                            distance_km=est_km,
                            points=sub,
                        ),
                    )
                )

    if direct_hits:
        direct_hits.sort(key=lambda item: item[0])
        return [item[1] for item in direct_hits[:limit]]
    corridor_hits.sort(key=lambda item: item[0])
    return [item[1] for item in corridor_hits[:limit]]


def _slug_code(name: str) -> str:
    letters = re.sub(r"[^A-Za-z]", "", name).upper()
    return (letters[:4] or "HUB")[:4]


async def fetch_overpass_bus_and_metro(
    lat: float,
    lon: float,
    settings: Settings,
) -> tuple[list[TransitHub], list[TransitHub]]:
    """Query OSM Overpass for bus_station and subway hubs around coordinates (cached 15m)."""
    key = (round(lat, 2), round(lon, 2))
    now = time.time()
    cached = _OVERPASS_CACHE.get(key)
    if cached and cached[0] > now:
        return cached[1], cached[2]

    ddb_osm = await asyncio.to_thread(ddb_cache_get, f"overpass:{key[0]}:{key[1]}", settings)
    if ddb_osm is not None:
        try:
            b_list = [TransitHub(**h) for h in ddb_osm.get("buses", [])]
            m_list = [TransitHub(**h) for h in ddb_osm.get("metros", [])]
            ttl = max(600.0, float(settings.cache_ttl_seconds))
            _OVERPASS_CACHE[key] = (now + ttl, b_list, m_list)
            return b_list, m_list
        except (TypeError, ValueError):
            pass

    query = (
        f"[out:json][timeout:4];("
        f'node["amenity"="bus_station"](around:30000,{key[0]},{key[1]});'
        f'node["station"="subway"](around:18000,{key[0]},{key[1]});'
        f");out 14;"
    )
    buses: list[TransitHub] = []
    metros: list[TransitHub] = []
    try:
        async with httpx.AsyncClient(timeout=min(3.5, settings.http_timeout_seconds)) as client:
            resp = await client.post(_OVERPASS_URL, data={"data": query})
            resp.raise_for_status()
            payload = resp.json()
            if payload.get("remark") and not payload.get("elements"):
                return [], []
            for idx, el in enumerate(payload.get("elements", [])):
                tags = el.get("tags") or {}
                name = str(tags.get("name") or "").strip()
                if not name:
                    continue
                elat = round(float(el["lat"]), 4)
                elon = round(float(el["lon"]), 4)
                if tags.get("station") == "subway":
                    metros.append(
                        TransitHub(
                            id=f"OSM_M_{el.get('id', idx)}",
                            code=f"{_slug_code(name)}-M",
                            name=name if "metro" in name.lower() else f"{name} Metro",
                            lat=elat,
                            lon=elon,
                            kind="metro",
                        )
                    )
                elif tags.get("amenity") == "bus_station":
                    buses.append(
                        TransitHub(
                            id=f"OSM_B_{el.get('id', idx)}",
                            code=f"{_slug_code(name)}-BUS",
                            name=name,
                            lat=elat,
                            lon=elon,
                            kind="bus",
                            intercity=True,
                        )
                    )
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return [], []

    if buses or metros:
        _OVERPASS_CACHE[key] = (
            now + max(600.0, float(settings.cache_ttl_seconds)),
            buses,
            metros,
        )
        await asyncio.to_thread(
            ddb_cache_put,
            f"overpass:{key[0]}:{key[1]}",
            {
                "buses": [h.__dict__ for h in buses],
                "metros": [h.__dict__ for h in metros],
            },
            max(600, int(settings.cache_ttl_seconds)),
            settings,
        )
    else:
        _OVERPASS_CACHE[key] = (now + 30.0, [], [])
    return buses, metros


def merge_hub_sets(
    primary: tuple[TransitHub, ...],
    discovered: list[TransitHub],
    dedup_km: float = 2.0,
) -> tuple[TransitHub, ...]:
    """Merge curated hubs with OSM Overpass discovered hubs, deduplicated spatially."""
    if not discovered:
        return primary
    merged = list(primary)
    for hub in discovered:
        if not any(dist_km(hub.lat, hub.lon, ex.lat, ex.lon) <= dedup_km for ex in merged):
            merged.append(hub)
    return tuple(merged)


def static_metro_fallback(lat: float, lon: float) -> list[TransitHub]:
    return [h for h in METRO_HUBS if dist_km(lat, lon, h.lat, h.lon) <= 45.0]


def static_bus_fallback(lat: float, lon: float) -> list[TransitHub]:
    return [h for h in BUS_HUBS if dist_km(lat, lon, h.lat, h.lon) <= 45.0]
