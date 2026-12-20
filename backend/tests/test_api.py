"""FastAPI TestClient contract tests for Fast Route endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_health_endpoint() -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["service"] == "fastroute"
    assert body["corridor_nodes"] >= 6
    assert "google_maps_configured" in body


def test_places_search_and_custom_arbitrary_places_routing() -> None:
    search_resp = client.get("/places/search", params={"q": "Alwal"})
    assert search_resp.status_code == 200
    search_data = search_resp.json()
    assert any(p["id"] == "ALWL" for p in search_data["results"])

    # Arbitrary custom origin & destination places in Hyderabad (Hitech City -> Charminar)
    custom_resp = client.post(
        "/optimize",
        json={
            "origin_id": "CUSTOM",
            "destination_id": "CUSTOM",
            "origin_place": {
                "id": "CUSTOM",
                "name": "Hitech City",
                "lat": 17.4435,
                "lon": 78.3772,
                "address": "HITEC City, Hyderabad",
            },
            "destination_place": {
                "id": "CUSTOM",
                "name": "Charminar",
                "lat": 17.3616,
                "lon": 78.4747,
                "address": "Charminar, Hyderabad",
            },
            "trunk_ticket_paid": 0,
        },
    )
    assert custom_resp.status_code == 200
    data = custom_resp.json()
    assert data["origin"]["name"] == "Hitech City"
    assert data["destination"]["name"] == "Charminar"
    assert len(data["routes"]) >= 4
    modes = {r["primary_mode"] for r in data["routes"]}
    assert "metro" in modes or "mmts" in modes or "ridecheap" in modes
    meats = [r["meat_min"] for r in data["routes"]]
    assert meats == sorted(meats)


def test_interstate_and_coastal_multimodal_routes() -> None:
    # Interstate: Gandimaisamma X Roads -> Deshnok (Rajasthan, ~1500 km)
    resp = client.post(
        "/optimize",
        json={
            "origin_id": "GDM",
            "destination_id": "CUSTOM",
            "destination_place": {
                "id": "CUSTOM",
                "name": "Deshnok",
                "lat": 27.7916,
                "lon": 73.3442,
                "address": "Deshnok, Bikaner, Rajasthan",
            },
            "trunk_ticket_paid": 0,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    modes = {r["primary_mode"] for r in data["routes"]}
    # Without live flight API keys configured in test env, never fabricate synthetic flights
    assert {"train", "bus"}.issubset(modes)
    assert "airplane" not in modes
    bus_route = next(r for r in data["routes"] if r["primary_mode"] == "bus")
    # Never clamped to ₹450! Must reflect realistic 1500km interstate bus fare
    assert bus_route["cost"]["total_cost_inr"] >= 2000.0
    # Footer Ride Apps should reflect local hub transfer, not ₹8000+ inter-state bike
    if data["ridecheap_groups"]:
        assert data["ridecheap_groups"][0]["fare_range_inr"][1] < 1500.0

    # Coastal Ship: Mumbai -> Mandwa/Alibaug
    ship_resp = client.post(
        "/optimize",
        json={
            "origin_id": "CUSTOM",
            "destination_id": "CUSTOM",
            "origin_place": {
                "id": "CUSTOM",
                "name": "Mumbai CSMT",
                "lat": 18.9398,
                "lon": 72.8355,
                "address": "Mumbai",
            },
            "destination_place": {
                "id": "CUSTOM",
                "name": "Alibaug",
                "lat": 18.6414,
                "lon": 72.8722,
                "address": "Alibaug, Maharashtra",
            },
            "trunk_ticket_paid": 0,
        },
    )
    assert ship_resp.status_code == 200
    ship_modes = {r["primary_mode"] for r in ship_resp.json()["routes"]}
    assert "ship" in ship_modes

    # Telangana regional multi-hub: Bhadrachalam -> Gandimaisamma X Roads
    bdcr_resp = client.post(
        "/optimize",
        json={
            "origin_id": "CUSTOM",
            "destination_id": "GDM",
            "origin_place": {
                "id": "CUSTOM",
                "name": "Bhadrachalam",
                "lat": 17.6688,
                "lon": 80.8936,
                "address": "Bhadrachalam, Telangana",
            },
            "trunk_ticket_paid": 0,
        },
    )
    assert bdcr_resp.status_code == 200
    bdcr_data = bdcr_resp.json()
    names = " | ".join(r["name"] for r in bdcr_data["routes"])
    assert "Secunderabad" in names
    assert "MGBS" in names
    assert "Miyapur" in names
    assert "Express Train" in names
    assert len(bdcr_data["routes"]) >= 5


def test_google_polyline_decoder() -> None:
    from data.google_maps import decode_polyline

    pts = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    assert len(pts) == 3
    assert pts[0] == (38.5, -120.2)


def test_optimize_and_journey_evaluate_endpoints() -> None:
    payload = {
        "origin_id": "GDK",
        "destination_id": "GDM",
        "trunk_ticket_paid": 430,
        "mahalakshmi_eligible": False,
        "max_extra_budget": 250,
    }
    resp = client.post("/optimize", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["routes"]) >= 4
    # Fastest path is always first and carries genuine time/cost ranges
    meats = [r["meat_min"] for r in data["routes"]]
    assert meats == sorted(meats)
    assert all(len(r["hops"]) >= 2 for r in data["routes"])
    assert all(r["duration_range_min"][0] <= r["duration_range_min"][1] for r in data["routes"])
    assert all(
        r["cost"]["cost_range_inr"][0] <= r["cost"]["cost_range_inr"][1]
        for r in data["routes"]
    )
    assert len(data["ridecheap_groups"]) == 3
    assert "Regional Bus/Rail/Air Tariff Bands" in data["data_sources"]
    assert data["weather"]["source"] in {"google_weather", "open_meteo", "baseline_fallback"}
    assert all(seg["source"] != "simulated" for seg in data["segments"])

    # Dynamic From -> To test (Alwal -> Gandimaisamma)
    alwl_resp = client.post(
        "/optimize",
        json={"origin_id": "ALWL", "destination_id": "GDM", "trunk_ticket_paid": 430},
    )
    assert alwl_resp.status_code == 200
    alwl_data = alwl_resp.json()
    assert alwl_data["origin"]["id"] == "ALWL"
    assert alwl_data["destination"]["id"] == "GDM"
    assert alwl_data["routes"][0]["drop_ridecheap"] is not None
    assert len(alwl_data["routes"][0]["drop_ridecheap_groups"]) == 3

    eval_resp = client.post("/journey/evaluate", json=payload)
    assert eval_resp.status_code == 200
    assert eval_resp.json()["weather"]["fog_risk"] in {
        "clear",
        "haze",
        "moderate_fog",
        "dense_fog",
    }


def test_reverse_journey_gdm_to_gdk_pricing_is_realistic() -> None:
    resp = client.post(
        "/optimize",
        json={"origin_id": "GDM", "destination_id": "GDK", "trunk_ticket_paid": 430},
    )
    assert resp.status_code == 200
    data = resp.json()
    for route in data["routes"]:
        # Full 200 km GDM->GDK trip must include regional trunk fares (>= ₹430), never ₹35-₹70
        assert route["cost"]["total_cost_inr"] >= 430.0
        # RideCheap must only cover urban leg (<= 45 km), never ₹1000+ inter-district bike
        assert route["cost"]["total_cost_inr"] < 800.0
        assert not route["cost"]["formula"].startswith("0 +")


def test_nearest_stops_geolocation_endpoint() -> None:
    # Coordinates right near Alwal Junction (17.502, 78.505)
    resp = client.get("/stops/nearest", params={"lat": 17.502, "lon": 78.505})
    assert resp.status_code == 200
    data = resp.json()
    assert data["nearest_stop"]["stop"]["id"] == "ALWL"
    assert data["nearest_stop"]["straight_km"] < 0.5
    assert len(data["stops_ranked"]) == 6


def test_ridecheap_endpoint() -> None:
    resp = client.post(
        "/ridecheap",
        json={"pickup_id": "ALWL", "destination_id": "GDM"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["cheapest_quote"]["is_cheapest"] is True
    assert len(data["quotes"]) >= 5


def test_custom_cache_never_collides_across_sequential_origins() -> None:
    # 1. Urban origin first (populates pair cache near MYP/SC/MGBS with short ~10-15 km legs)
    r1 = client.post(
        "/optimize",
        json={
            "origin_id": "CUSTOM",
            "destination_id": "GDM",
            "origin_place": {
                "id": "CUSTOM",
                "name": "Hitech City",
                "lat": 17.4486,
                "lon": 78.3832,
                "address": "Hitech City, Hyderabad, Telangana",
            },
        },
    )
    assert r1.status_code == 200

    # 2. Far origin to same GDM destination immediately after (Bhadradri Kothagudem ~245+ km air)
    r2 = client.post(
        "/optimize",
        json={
            "origin_id": "CUSTOM",
            "destination_id": "GDM",
            "origin_place": {
                "id": "CUSTOM",
                "name": "Bhadradri Kothagudem",
                "lat": 17.55,
                "lon": 80.62,
                "address": "Bhadradri Kothagudem, Telangana",
            },
        },
    )
    assert r2.status_code == 200
    routes = r2.json()["routes"]
    assert len(routes) >= 4
    for route in routes:
        total_km = sum(h["distance_km"] for h in route["hops"])
        assert total_km >= 210.0, f"Truncated distance on {route['name']}: {total_km} km"
        if route["primary_mode"] != "airplane":
            assert route["duration_range_min"][0] >= 180, (
                f"Unrealistic duration on {route['name']}: {route['duration_range_min']}"
            )


def test_all_india_multimodal_corridors_work_dynamically() -> None:
    # Intra-Delhi NCR -> Delhi Metro + Ride App + City Bus
    ncr = client.post(
        "/optimize",
        json={
            "origin_id": "CUSTOM",
            "destination_id": "CUSTOM",
            "origin_place": {
                "id": "CUSTOM",
                "name": "Connaught Place",
                "lat": 28.6315,
                "lon": 77.2167,
                "address": "New Delhi, Delhi",
            },
            "destination_place": {
                "id": "CUSTOM",
                "name": "Botanical Garden",
                "lat": 28.5641,
                "lon": 77.3342,
                "address": "Noida, Uttar Pradesh",
            },
        },
    )
    assert ncr.status_code == 200
    ncr_names = " | ".join(r["name"] for r in ncr.json()["routes"])
    assert "Delhi Metro" in ncr_names

    # Regional intercity: Pune -> Nashik (~165 km straight)
    pn = client.post(
        "/optimize",
        json={
            "origin_id": "CUSTOM",
            "destination_id": "CUSTOM",
            "origin_place": {
                "id": "CUSTOM",
                "name": "Pune",
                "lat": 18.5204,
                "lon": 73.8567,
                "address": "Pune, Maharashtra",
            },
            "destination_place": {
                "id": "CUSTOM",
                "name": "Nashik",
                "lat": 19.9975,
                "lon": 73.7898,
                "address": "Nashik, Maharashtra",
            },
        },
    )
    assert pn.status_code == 200
    pn_routes = pn.json()["routes"]
    assert any(r["primary_mode"] == "train" for r in pn_routes)
    assert any(r["id"].startswith("hub_") for r in pn_routes)
    for route in pn_routes:
        assert sum(h["distance_km"] for h in route["hops"]) >= 145.0


def test_madhya_pradesh_to_pondicherry_all_possibilities() -> None:
    # Verify "Pondicherry" alias & exact word ranking places Puducherry city (~11.93, 79.83) first
    p_search = client.get("/places/search", params={"q": "Pondicherry"})
    assert p_search.status_code == 200
    p_res = p_search.json()["results"]
    assert len(p_res) >= 1
    assert p_res[0]["name"].lower() == "puducherry"
    assert 11.7 <= p_res[0]["lat"] <= 12.1

    # Verify Madhya Pradesh -> Puducherry yields Flight, Train, Rail+Bus, Bus Hubs & Direct Bus
    resp = client.post(
        "/optimize",
        json={
            "origin_id": "CUSTOM",
            "destination_id": "CUSTOM",
            "origin_place": {
                "id": "CUSTOM",
                "name": "Madhya Pradesh",
                "lat": 23.81434,
                "lon": 77.53407,
                "address": "State Center, India",
            },
            "destination_place": p_res[0],
        },
    )
    assert resp.status_code == 200
    routes = resp.json()["routes"]
    modes = {r["primary_mode"] for r in routes}
    assert {"train", "bus"}.issubset(modes)
    assert "airplane" not in modes
    assert len(routes) >= 5
    assert routes[0]["badge"] == "Fastest"
    assert any(r["badge"] == "Cheapest" for r in routes)
    for r in routes:
        assert sum(h["distance_km"] for h in r["hops"]) >= 1150.0


def test_jalgaon_to_gandimaisamma_authenticity_no_fake_interstate_bus() -> None:
    resp = client.post(
        "/optimize",
        json={
            "origin_id": "CUSTOM",
            "destination_id": "GDM",
            "origin_place": {
                "id": "CUSTOM",
                "name": "Jalgaon",
                "lat": 21.01007,
                "lon": 75.5696,
                "address": "Maharashtra, India",
            },
        },
    )
    assert resp.status_code == 200
    routes = resp.json()["routes"]
    names = [r["name"] for r in routes]
    ids = {r["id"] for r in routes}

    # Never synthesize a direct Interstate Bus from car driving or route via suburban Miyapur
    assert not any("Interstate Bus (Road Route" in n for n in names)
    assert "hub_b_myp" not in ids
    assert "car_direct" in ids
    assert "hub_b_sc" in ids

    # En-route hub selection picks Jalgaon/Bhusawal rail instead of Indore detour
    train_opt = next(r for r in routes if r["id"] == "express_train")
    assert "(JL " in train_opt["name"] or "(BSL " in train_opt["name"]
    assert sum(h["distance_km"] for h in train_opt["hops"]) < 950.0
    # Never fabricate synthetic flights when live airline keys are not configured
    assert "domestic_flight" not in ids

    assert routes[0]["badge"] == "Fastest"
    cheapest = next(r for r in routes if r["badge"] == "Cheapest")
    assert cheapest["primary_mode"] == "train"
    for r in routes:
        assert r["data_authenticity"] in {
            "Verified GTFS",
            "Live Transit API",
            "Live Airline API",
            "Open Dataset Timetable",
            "Live Road + Tariff",
            "Hub-Anchored Estimate",
        }


def test_dynamic_open_datasets_load_and_match_real_trains() -> None:
    import asyncio

    from data.live_hubs import (
        ensure_open_datasets_loaded,
        find_real_trains_between,
        get_airport_hubs,
        get_rail_hubs,
    )

    asyncio.run(ensure_open_datasets_loaded(timeout_s=15.0))
    rails = get_rail_hubs(major_only=False)
    airports = get_airport_hubs()
    assert len(rails) >= 500
    assert len(airports) >= 50

    # Real train check: Jalgaon (21.01, 75.56) -> Secunderabad (17.43, 78.50)
    trains = find_real_trains_between(21.0185, 75.5628, 17.4344, 78.5018, "JL", "SC")
    assert isinstance(trains, list)


def test_missing_origin_destination_returns_400_no_hardcoded_defaults() -> None:
    opt_resp = client.post("/optimize", json={})
    assert opt_resp.status_code == 400
    rc_resp = client.post("/ridecheap", json={})
    assert rc_resp.status_code == 400


def test_places_reverse_returns_real_place_not_corridor_stop() -> None:
    resp = client.get("/places/reverse", params={"lat": 17.5476, "lon": 78.4041})
    assert resp.status_code == 200
    data = resp.json()
    assert data["place"]["id"] == "CUSTOM"
    assert 17.54 <= data["place"]["lat"] <= 17.55
    assert 78.40 <= data["place"]["lon"] <= 78.41
    assert "alwal" not in data["place"]["name"].lower()
