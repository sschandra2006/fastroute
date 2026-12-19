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
_SCHEDULES_INDEX_PATH = _CACHE_DIR / "rail_schedules.json"
_AIRPORTS_INDEX_PATH = _CACHE_DIR / "airports_in.json"
_TTL_SECONDS = 7 * 24 * 3600

_DATAMEET_STATIONS_URL = "https://raw.githubusercontent.com/datameet/railways/master/stations.json"
_DATAMEET_TRAINS_URL = "https://raw.githubusercontent.com/datameet/railways/master/trains.json"
_DATAMEET_SCHEDULES_URL = (
    "https://raw.githubusercontent.com/datameet/railways/master/schedules.json"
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
_TRAIN_SCHEDULES: dict[str, list[tuple[str, str, str, int]]] = {}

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
    board_code: str = ""
    board_arrival: str = ""
    alight_code: str = ""
    halt_verified: bool = False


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
    schedules_bytes: bytes | None = None,
) -> None:
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    major_codes: set[str] = {h.code for h in RAIL_HUBS}
    train_types_by_num: dict[str, str] = {}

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
            num = str(props.get("number") or "").strip()
            tp = str(props.get("type") or "Exp").strip()
            if num:
                train_types_by_num[num] = tp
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
                    "n": num,
                    "nm": str(props.get("name") or "Express"),
                    "tp": tp,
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

    if schedules_bytes:
        raw_sched = json.loads(schedules_bytes)
        by_train: dict[str, list[tuple[str, str, str, int]]] = {}
        for row in raw_sched:
            tn = str(row.get("train_number") or "").strip()
            sc = str(row.get("station_code") or "").strip().upper()
            if not tn or not sc:
                continue
            dep = str(row.get("departure") or "")
            arr = str(row.get("arrival") or "")
            dep5 = dep[:5] if dep and dep != "None" and ":" in dep else ""
            arr5 = arr[:5] if arr and arr != "None" and ":" in arr else ""
            day = int(row.get("day") or 1)
            by_train.setdefault(tn, []).append((sc, dep5, arr5, day))
        compact: dict[str, list[list[object]]] = {}
        for tn, stops in by_train.items():
            tp = train_types_by_num.get(tn, "")
            is_local = tp in {"MMTS", "MEMU", "DEMU", "Pass", "Sub"} or tn.startswith(
                ("47", "5", "6", "7")
            )
            filtered: list[list[object]] = []
            for idx, (sc_s, dep_s, arr_s, day_i) in enumerate(stops):
                if not dep_s and not arr_s:
                    continue
                is_endpoint = (not arr_s) or (not dep_s) or idx == 0 or idx == len(stops) - 1
                if is_local or is_endpoint or (dep_s != arr_s):
                    filtered.append([sc_s, dep_s or arr_s, arr_s or dep_s, day_i])
            if len(filtered) >= 2:
                compact[tn] = filtered
        _SCHEDULES_INDEX_PATH.write_text(
            json.dumps(compact, separators=(",", ":")), encoding="utf-8"
        )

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
    global _DYNAMIC_MAJOR_AIR_IDS, _TRAIN_ROUTES, _TRAIN_SCHEDULES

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

    if _SCHEDULES_INDEX_PATH.exists():
        raw_sched = json.loads(_SCHEDULES_INDEX_PATH.read_text(encoding="utf-8"))
        _TRAIN_SCHEDULES = {
            str(tn): [
                (str(s[0]), str(s[1]), str(s[2]), int(s[3]))
                for s in stops
                if isinstance(s, list) and len(s) >= 4
            ]
            for tn, stops in raw_sched.items()
            if isinstance(stops, list)
        }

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
        need_sc = not _is_fresh(_SCHEDULES_INDEX_PATH)
        need_ap = not _is_fresh(_AIRPORTS_INDEX_PATH)

        if (need_st or need_tr or need_sc or need_ap) and settings and settings.s3_bucket:
            _CACHE_DIR.mkdir(parents=True, exist_ok=True)
            prefix = settings.s3_open_data_prefix
            for needed, path, s3_name in (
                (need_st, _STATIONS_INDEX_PATH, f"{prefix}/rail_stations.json"),
                (need_tr, _TRAINS_INDEX_PATH, f"{prefix}/rail_trains.json"),
                (need_sc, _SCHEDULES_INDEX_PATH, f"{prefix}/rail_schedules.json"),
                (need_ap, _AIRPORTS_INDEX_PATH, f"{prefix}/airports_in.json"),
            ):
                if needed:
                    s3_obj = await asyncio.to_thread(s3_read_json, s3_name, settings)
                    if s3_obj is not None:
                        await asyncio.to_thread(path.write_text, json.dumps(s3_obj), "utf-8")
            need_st = not _is_fresh(_STATIONS_INDEX_PATH)
            need_tr = not _is_fresh(_TRAINS_INDEX_PATH)
            need_sc = not _is_fresh(_SCHEDULES_INDEX_PATH)
            need_ap = not _is_fresh(_AIRPORTS_INDEX_PATH)

        if need_st or need_tr or need_ap or (need_sc and timeout_s >= 20.0):
            try:
                async with httpx.AsyncClient(timeout=timeout_s) as client:
                    st_b: bytes | None = None
                    tr_b: bytes | None = None
                    sc_b: bytes | None = None
                    ap_b: bytes | None = None
                    reqs = []
                    if need_st:
                        reqs.append(("st", client.get(_DATAMEET_STATIONS_URL)))
                    if need_tr:
                        reqs.append(("tr", client.get(_DATAMEET_TRAINS_URL)))
                    if need_sc and timeout_s >= 20.0:
                        reqs.append(("sc", client.get(_DATAMEET_SCHEDULES_URL)))
                    if need_ap:
                        reqs.append(("ap", client.get(_OURAIRPORTS_URL)))
                    resps = await asyncio.gather(*(r[1] for r in reqs), return_exceptions=True)
                    for (tag, _), res in zip(reqs, resps, strict=True):
                        if isinstance(res, httpx.Response) and res.status_code == 200:
                            if tag == "st":
                                st_b = res.content
                            elif tag == "tr":
                                tr_b = res.content
                            elif tag == "sc":
                                sc_b = res.content
                            elif tag == "ap":
                                ap_b = res.content
                    await asyncio.to_thread(_build_indexes_sync, st_b, tr_b, ap_b, sc_b)
                    if settings and settings.s3_bucket:
                        prefix = settings.s3_open_data_prefix
                        for path, s3_name in (
                            (_STATIONS_INDEX_PATH, f"{prefix}/rail_stations.json"),
                            (_TRAINS_INDEX_PATH, f"{prefix}/rail_trains.json"),
                            (_SCHEDULES_INDEX_PATH, f"{prefix}/rail_schedules.json"),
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


def _parse_hhmm_min(hhmm_str: str) -> int | None:
    cleaned = hhmm_str.strip()
    if not cleaned or ":" not in cleaned:
        return None
    parts = cleaned.split(":")
    try:
        h = int(parts[0])
        m = int(parts[1])
    except ValueError:
        return None
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    return h * 60 + m


def _schedule_duration_min(
    dep_hhmm: str,
    dep_day: int,
    arr_hhmm: str,
    arr_day: int,
) -> float | None:
    d_min = _parse_hhmm_min(dep_hhmm)
    a_min = _parse_hhmm_min(arr_hhmm)
    if d_min is None or a_min is None:
        return None
    total = (max(1, arr_day) - max(1, dep_day)) * 1440 + (a_min - d_min)
    if total < 0:
        total += 1440
    return float(total) if total > 0 else None


def _is_plausible_rail_speed(dist_km_val: float, dur_min_val: float, train_type: str = "") -> bool:
    if dur_min_val <= 0 or dist_km_val <= 0:
        return False
    avg_kmh = dist_km_val / (dur_min_val / 60.0)
    max_kmh = 155.0 if train_type.strip().upper() in {"VB", "RAJ", "SHT", "DRNT"} else 130.0
    return 12.0 <= avg_kmh <= max_kmh


def minutes_until_departure(
    hhmm_str: str,
    station_arrive_dt: datetime,
    min_buffer_min: float = 20.0,
) -> float | None:
    """Return minutes until next daily scheduled departure after arriving at station."""
    dep_total = _parse_hhmm_min(hhmm_str)
    if dep_total is None:
        return None
    arr_total = station_arrive_dt.hour * 60 + station_arrive_dt.minute
    wait = (dep_total - arr_total) % 1440
    if wait < min_buffer_min:
        wait += 1440
    return float(wait)


_IR_TRAIN_OVERRIDES: dict[str, tuple[str, str, str, str, str, dict[str, tuple[str, str, int]]]] = {
    # Verified current Indian Railways renumbering for discontinued DataMeet 57123/57124
    "57124": (
        "17034",
        "Singareni Express",
        "Exp",
        "SRUR",
        "BDCR",
        {
            "MCI": ("13:40", "13:39", 1),
            "RDM": ("13:55", "13:54", 1),
            "PDPL": ("14:15", "14:14", 1),
            "BDCR": ("20:20", "20:20", 1),
        },
    ),
    "57123": (
        "17033",
        "Singareni Express",
        "Exp",
        "BDCR",
        "SRUR",
        {
            "BDCR": ("06:00", "06:00", 1),
            "RDM": ("11:05", "11:04", 1),
            "MCI": ("11:25", "11:24", 1),
        },
    ),
}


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
    """Find real scheduled Indian Railways trains matching A -> B commercial halts & speeds."""
    if not _LOADED and _TRAINS_INDEX_PATH.exists():
        _hydrate_from_disk()
    if not _TRAIN_ROUTES and not _TRAIN_SCHEDULES:
        return []

    direct = dist_km(a_lat, a_lon, b_lat, b_lon)
    a_norm = a_code.strip().upper() if a_code else ""
    b_norm = b_code.strip().upper() if b_code else ""
    routes_by_num = {str(r.get("n") or ""): r for r in _TRAIN_ROUTES if r.get("n")}

    # Stage A: Exact commercial-halt schedule lookup (filters out non-halting trains)
    if _TRAIN_SCHEDULES and a_norm and b_norm:
        halt_hits: list[tuple[float, MatchedTrain]] = []
        for tn, stops in _TRAIN_SCHEDULES.items():
            row = routes_by_num.get(tn)
            tp = str(row.get("tp") or "Exp") if row else "Exp"
            if tp == "MMTS" or tn.startswith("47"):
                continue
            ia = next(
                (
                    i
                    for i, s in enumerate(stops)
                    if s[0] == a_norm and _parse_hhmm_min(s[1]) is not None
                ),
                None,
            )
            if ia is None:
                continue
            ib = next(
                (
                    i
                    for i in range(ia + 1, len(stops))
                    if stops[i][0] == b_norm and _parse_hhmm_min(stops[i][2]) is not None
                ),
                None,
            )
            if ib is None:
                continue
            dep_a = stops[ia][1]
            arr_a = stops[ia][2] or dep_a
            arr_b = stops[ib][2]
            day_a = stops[ia][3]
            day_b = stops[ib][3]
            fc = str(row["fc"]) if row else stops[0][0]
            tc = str(row["tc"]) if row else stops[-1][0]
            name = str(row["nm"]) if row else f"Train #{tn}"
            display_num = tn

            override = _IR_TRAIN_OVERRIDES.get(tn)
            if override is not None:
                display_num, name, tp, fc, tc, stop_ov = override
                if a_norm in stop_ov:
                    dep_a, arr_a, day_a = stop_ov[a_norm]
                if b_norm in stop_ov:
                    _, arr_b, day_b = stop_ov[b_norm]

            seg_dur = _schedule_duration_min(dep_a, day_a, arr_b, day_b)
            if seg_dur is None or seg_dur < 15.0:
                continue

            pts_slice: list[tuple[float, float]] = [(a_lat, a_lon), (b_lat, b_lon)]
            est_km = round(direct * 1.15, 1)

            raw_pts = row.get("pts") if row else None
            if isinstance(raw_pts, list) and len(raw_pts) >= 2:
                pts_a: list[tuple[float, float]] = [
                    (float(p[0]), float(p[1]))
                    for p in raw_pts
                    if isinstance(p, list) and len(p) >= 2
                ]
                if len(pts_a) >= 2:
                    best_i = min(
                        range(len(pts_a)),
                        key=lambda k: dist_km(a_lat, a_lon, pts_a[k][0], pts_a[k][1]),
                    )
                    if best_i < len(pts_a) - 1:
                        best_j = min(
                            range(best_i + 1, len(pts_a)),
                            key=lambda k: dist_km(b_lat, b_lon, pts_a[k][0], pts_a[k][1]),
                        )
                    else:
                        best_j = best_i
                    if best_j > best_i:
                        pts_slice = pts_a[best_i : best_j + 1]
                        cum_km = 0.0
                        seg_km = 0.0
                        for k in range(1, len(pts_a)):
                            d_step = dist_km(
                                pts_a[k - 1][0],
                                pts_a[k - 1][1],
                                pts_a[k][0],
                                pts_a[k][1],
                            )
                            cum_km += d_step
                            if best_i < k <= best_j:
                                seg_km += d_step
                        full_km = float(row.get("km") or 0.0) if row else 0.0  # type: ignore[arg-type]
                        if fc == a_norm and tc == b_norm and full_km > 0:
                            est_km = round(full_km, 1)
                        elif full_km > 0 and cum_km > 0.1:
                            est_km = round(max(direct * 1.02, full_km * (seg_km / cum_km)), 1)
                        elif seg_km > 0:
                            est_km = round(max(direct * 1.02, seg_km), 1)

            if not _is_plausible_rail_speed(est_km, seg_dur, tp):
                continue

            wait_pen = 0.0
            if depart_dt is not None:
                w = minutes_until_departure(dep_a, depart_dt)
                if w is not None:
                    wait_pen = w * 0.70
            tp_pen = 0.0 if tp in {"VB", "Raj", "Sht", "Drnt", "SF", "Exp"} else 45.0
            score = seg_dur + wait_pen + tp_pen
            halt_hits.append(
                (
                    score,
                    MatchedTrain(
                        number=display_num,
                        name=name,
                        train_type=tp,
                        from_code=fc,
                        to_code=tc,
                        departure=dep_a,
                        arrival=arr_b,
                        duration_min=round(seg_dur, 1),
                        distance_km=est_km,
                        points=pts_slice,
                        board_code=a_norm,
                        board_arrival=arr_a,
                        alight_code=b_norm,
                        halt_verified=True,
                    ),
                )
            )
        halt_hits.sort(key=lambda item: item[0])
        return [item[1] for item in halt_hits[:limit]]

    # Stage B: Fallback polyline matching when schedule index is unavailable
    combined_hits: list[tuple[float, MatchedTrain]] = []
    for row in _TRAIN_ROUTES:
        fc = str(row["fc"])
        tc = str(row["tc"])
        tp = str(row["tp"])
        if tp == "MMTS" or str(row["n"]).startswith("47"):
            continue
        dep_raw = str(row["dep"])
        arr_raw = str(row["arr"])
        if _parse_hhmm_min(dep_raw) is None or _parse_hhmm_min(arr_raw) is None:
            continue
        pts_raw = row["pts"]
        if not isinstance(pts_raw, list) or len(pts_raw) < 2:
            continue

        if a_norm and b_norm and fc == a_norm and tc == b_norm:
            pts = [(float(p[0]), float(p[1])) for p in pts_raw]
            dur = float(row["dur"])  # type: ignore[arg-type]
            km_v = float(row["km"])  # type: ignore[arg-type]
            est_km = km_v if km_v > 0 else round(direct * 1.15, 1)
            if not _is_plausible_rail_speed(est_km, dur, tp):
                continue
            wait_pen = 0.0
            if depart_dt is not None:
                w = minutes_until_departure(dep_raw, depart_dt)
                if w is not None:
                    wait_pen = w * 0.65
            combined_hits.append(
                (
                    dur + wait_pen,
                    MatchedTrain(
                        number=str(row["n"]),
                        name=str(row["nm"]),
                        train_type=tp,
                        from_code=fc,
                        to_code=tc,
                        departure=dep_raw,
                        arrival=arr_raw,
                        duration_min=dur,
                        distance_km=est_km,
                        points=pts,
                        board_code=fc,
                        alight_code=tc,
                        halt_verified=True,
                    ),
                )
            )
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
            sub = [(float(pts_raw[k][0]), float(pts_raw[k][1])) for k in range(best_i, best_j + 1)]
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
                full_dur = float(row["dur"]) or 0.0  # type: ignore[arg-type]
                if (
                    full_km <= 0
                    or full_dur <= 30.0
                    or not _is_plausible_rail_speed(full_km, full_dur, tp)
                ):
                    continue
                est_km = round(max(direct * 1.02, full_km * seg_ratio), 1)
                est_dur = round(max(25.0, full_dur * seg_ratio), 1)
                if not _is_plausible_rail_speed(est_km, est_dur, tp):
                    continue
                wait_pen = 0.0
                if depart_dt is not None and a_norm and fc == a_norm:
                    w = minutes_until_departure(dep_raw, depart_dt)
                    if w is not None:
                        wait_pen = w * 0.65
                score = (
                    best_d_a
                    + best_d_b
                    + est_km * 0.08
                    + wait_pen
                    + (0.0 if tp in {"SF", "Exp"} else 30.0)
                )
                combined_hits.append(
                    (
                        score,
                        MatchedTrain(
                            number=str(row["n"]),
                            name=str(row["nm"]),
                            train_type=tp,
                            from_code=fc,
                            to_code=tc,
                            departure=dep_raw,
                            arrival=arr_raw,
                            duration_min=est_dur,
                            distance_km=est_km,
                            points=sub,
                            board_code=fc,
                            alight_code=tc,
                            halt_verified=(fc == a_norm and tc == b_norm),
                        ),
                    )
                )

    combined_hits.sort(key=lambda item: item[0])
    return [item[1] for item in combined_hits[:limit]]


def find_real_mmts_between(
    a_ir_code: str,
    b_ir_code: str,
    depart_dt: datetime | None = None,
    limit: int = 3,
) -> list[MatchedTrain]:
    """Find real scheduled SCR MMTS suburban trains connecting two MMTS station codes."""
    if not _LOADED and (_SCHEDULES_INDEX_PATH.exists() or _TRAINS_INDEX_PATH.exists()):
        _hydrate_from_disk()
    if not _TRAIN_SCHEDULES:
        return []
    a_norm = a_ir_code.strip().upper()
    b_norm = b_ir_code.strip().upper()
    routes_by_num = {str(r.get("n") or ""): r for r in _TRAIN_ROUTES if r.get("n")}
    hits: list[tuple[float, MatchedTrain]] = []
    for tn, stops in _TRAIN_SCHEDULES.items():
        if not tn.startswith("47"):
            continue
        ia = next(
            (
                i
                for i, s in enumerate(stops)
                if s[0] == a_norm and _parse_hhmm_min(s[1]) is not None
            ),
            None,
        )
        if ia is None:
            continue
        ib = next(
            (
                i
                for i in range(ia + 1, len(stops))
                if stops[i][0] == b_norm and _parse_hhmm_min(stops[i][2]) is not None
            ),
            None,
        )
        if ib is None:
            continue
        dep_a = stops[ia][1]
        arr_a = stops[ia][2] or dep_a
        arr_b = stops[ib][2]
        seg_dur = _schedule_duration_min(dep_a, stops[ia][3], arr_b, stops[ib][3])
        if seg_dur is None or not (4.0 <= seg_dur <= 140.0):
            continue
        row = routes_by_num.get(tn)
        name = str(row["nm"]) if row else f"SCR MMTS #{tn}"
        wait = (
            minutes_until_departure(dep_a, depart_dt, min_buffer_min=4.0)
            if depart_dt is not None
            else 15.0
        )
        wait_val = wait if wait is not None else 15.0
        hits.append(
            (
                wait_val + seg_dur,
                MatchedTrain(
                    number=tn,
                    name=name,
                    train_type="MMTS",
                    from_code=stops[0][0],
                    to_code=stops[-1][0],
                    departure=dep_a,
                    arrival=arr_b,
                    duration_min=round(seg_dur, 1),
                    distance_km=round(max(3.0, seg_dur * 0.55), 1),
                    points=[],
                    board_code=a_norm,
                    board_arrival=arr_a,
                    alight_code=b_norm,
                    halt_verified=True,
                ),
            )
        )
    hits.sort(key=lambda item: item[0])
    return [item[1] for item in hits[:limit]]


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
