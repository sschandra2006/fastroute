# Fast Route (`fastroute`) + RideCheap

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Demo Video](https://img.shields.io/badge/Demo-YouTube_(<3_min)-FF0000?logo=youtube&logoColor=white)](https://youtu.be/iKd4tBimenY)
[![AWS](https://img.shields.io/badge/AWS-Location_%7C_DynamoDB_%7C_S3_%7C_SAM-232F3E?logo=amazonaws&logoColor=white)](template.yaml)
[![Hackathon](https://img.shields.io/badge/WeMakeDevs_x_AWS-Winter_Hacks_2026-00A1C9)](https://github.com/sschandra2006/fastroute)
[![Tests](https://img.shields.io/badge/Tests-135_pytest_%7C_17_Vitest_%7C_6_E2E-brightgreen)](#running-tests--verification)

**An AWS-powered, winter-ready multi-modal Indian transit optimizer** covering **Bus, Metro, MMTS, Rail, Flight, Coastal Ferry/Ship, Walk, BlaBlaCar Carpool, and Ride-Hailing (Rapido, Uber, Ola, Namma Yatri)** — built to help commuters compare real-time routes, weather/fog delays, air quality (AQI), and realistic cost & time ranges in one clean, mobile-first web app.

> **Demo Video (< 3 min):** https://youtu.be/iKd4tBimenY  
> **Public Repository:** https://github.com/sschandra2006/fastroute

---

## Why Fast Route for Winter?

In Indian winters, early-morning and late-night **fog, haze, and smog** turn missed bus or rail transfers into long, cold waits. Commuters usually bounce across 5+ apps just to check road traffic, train numbers, ride-hailing estimates, and weather visibility.

Fast Route solves that by combining:
1. **Live weather, fog risk, visibility (`km`), temperature (`°C`), and AQI** directly above the route list (with automatic winter delay buffers when visibility drops or temperatures fall).
2. **Reliability-weighted routing (`MEAT` & `P(catch)`)** that penalizes fragile connections during dense fog, rain, and peak traffic so you are less likely to get stranded at a transfer hub.
3. **Side-by-side multi-modal ranking** showing **#1 Quickest**, **#2 Cheapest**, and active-only first-vehicle filter chips so you immediately see the best way to travel.

---

## Important Note on Cost & Time Accuracy (Licensing Disclaimer)

**Costs and travel times in Fast Route are displayed as realistic *ranges*, not exact guaranteed quotes.**

Most private ride-hailing apps (**Rapido, Uber, Ola, BlaBlaCar**) and many public transport agencies (**Indian Railways / IRCTC live fares, state bus corporations like TGSRTC, MMTS live positions, and coastal ferry operators**) do **not** offer free public real-time fare or seat-availability APIs — official access requires paid commercial partnerships or enterprise licensing.

To stay transparent and avoid fabricated promises, Fast Route uses a **hybrid honest approach**:
* **Live API data** for road geometry, traffic-aware travel durations, highway tolls, GPS reverse geocoding, weather/fog/AQI, and commercial flight offers (flights are **only** shown when a live airline API returns real offers).
* **Open public datasets** (**DataMeet Indian Railways**, **OurAirports**, **OpenStreetMap Overpass**, **OpenFreeMap** vector tiles) for real station coordinates, train numbers, and scheduled timetables (MMTS options are **only** shown when backed by real DataMeet entries).
* **Transparent tariff & physics formulas** for ride-hailing apps, intra-city bus stage slabs, train fare bands, and coastal ferries — adjusted dynamically for **live traffic duration, distance, tolls, rain, fog visibility, terrain slope, peak rush hours, and late-night surge**.

Always confirm final ticket prices, seat availability, and live platform/pickup times inside the linked booking app (**IRCTC / ConfirmTkt, redBus, BlaBlaCar, Google Flights, Rapido, Namma Yatri, Uber, or Ola**).

---

## Key Features

* **Clean Empty Start & Live GPS `Near Me`:** Starts on a neutral map of India with empty `From` and `To` fields (no hardcoded demo route). Tapping **Near Me** uses your exact device GPS coordinates via **`GET /places/reverse`** (**Amazon Location `ReverseGeocode`** → Google Geocoding → OSM Nominatim) without overwriting your destination.
* **Live Winter Conditions Strip:** Displays real-time temperature, fog risk (`Clear`, `Haze`, `Mod Fog`, `Dense Fog`), visibility (`km`), and `AQI`, plus a winter advisory whenever fog or cold weather affects transfers.
* **Top-2 Ordering & Active-Only First-Vehicle Filters:** Always places **#1 Quickest** and **#2 Cheapest** (when distinct) at the top. Filter chips (`All`, `Bus`, `Train`, `Metro`, `MMTS`, `Flight`, `Ship`, `Bike`, `Auto`, `Cab / Car`, `Walk`) match the **first non-walk vehicle** from your origin and appear **only when matching routes exist**.
* **Hop-by-Hop Pop-Out Modal & 3D Preview:** Tap any route to inspect **`Boards:` / `Drops:`** timing ranges, tap a hop to zoom the map, view turn-by-turn steps, preview 3D route navigation (`Three.js` + `MapLibre`), and jump directly to booking apps.
* **English Vector Map + 8-Language UI Switcher:** Uses **OpenFreeMap** vector tiles with clean English/Latin labels (`name:en`), plus a compact globe pill in the header (`EN` / `English`) that opens a pop-out modal translating menus, buttons, and filters into **English, Telugu (తెలుగు), Hindi (हिन्दी), Tamil (தமிழ்), Kannada (ಕನ್ನಡ), Malayalam (മലയാളം), Marathi (मराठी), and Bengali (বাংলা)**.
* **Mobile-First Responsive Design:** Works cleanly on both desktop and `390×844` mobile viewports with single-row map pills, hidden-scrollbar filter chips, compact map attribution, and unclipped `Drop` fare badges.

---

## AWS Architecture (`ap-south-1`)

| AWS Service | Role in Fast Route | Status |
|---|---|---|
| **Amazon Location Service** (`geo-places`, `geo-routes`) | Live place search (`SearchText`), GPS reverse geocoding (`ReverseGeocode`), and traffic-aware road routing with INR tolls (`CalculateRoutes`) | Live & verified |
| **Amazon DynamoDB** (`FastRouteState`) | TTL cache for places, routes, weather/AQI, and live flights, plus persisted switch decisions | Live & verified (`ACTIVE`) |
| **Amazon S3** (`CorridorDataBucket`) | Stores corridor graph (`corridor_graph.json`) and cached open-data rail/airport indexes | Live & verified |
| **Amazon CloudWatch** (`FastRoute/Optimizer`) | Emits `OptimizeLatencyMs`, `RoutesEvaluated`, and `FastestEtaMinutes` | Live & verified |
| **Amazon SNS** + **EventBridge** | Automated corridor disruption alerts (`backend/src/monitor_handler.py`) | Topic active |
| **AWS Lambda** + **HTTP API** + **CloudFront** | Full serverless IaC defined in [`template.yaml`](template.yaml) (Python 3.13 + Mangum) | Ready to deploy |
| **Amazon Bedrock** (`amazon.nova-micro-v1:0`) | Optional concise route-tip integration (UI renders automatically once model access is authorized) | Pending account authorization (`NOT_AUTHORIZED` on current Free Tier project) |

---

## Quick Start (Step-by-Step Setup)

### Prerequisites

* **Python 3.13+** (backend)
* **Node.js 20+** and **npm** (frontend)
* **Git**
* *(Optional for AWS features)* **AWS CLI v2.32+** signed in with `aws login --profile fastroute`
* *(Optional for full live APIs)* Free-tier API keys for Google Maps, TomTom, and SerpApi/SearchApi/Aviationstack

### 1. Clone the Repository

```bash
git clone https://github.com/sschandra2006/fastroute.git
cd fastroute
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` in the **repository root** and fill in the keys you have:

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

```bash
# macOS / Linux
cp .env.example .env
```

Key variables (all optional keys degrade gracefully; never commit `.env`!):

| Variable | Purpose | Required? |
|---|---|---|
| `AWS_REGION` | AWS Region (e.g. `ap-south-1`) | For AWS features |
| `AWS_PROFILE` | Local CLI profile name (e.g. `fastroute`) | For local AWS |
| `AWS_USE_LOCATION` | `true` to enable Amazon Location Places & Routes | Recommended |
| `ROUTING_PROVIDER_PRIORITY` | `aws` (default) or `google` | Optional |
| `FASTROUTE_S3_BUCKET` | S3 bucket storing `corridor_graph.json` | Optional |
| `FASTROUTE_DDB_TABLE` | DynamoDB TTL cache table (`FastRouteState`) | Optional |
| `FASTROUTE_SNS_TOPIC_ARN` | SNS topic ARN for disruption alerts | Optional |
| `CLOUDWATCH_NAMESPACE` | CloudWatch namespace (`FastRoute/Optimizer`) | Optional |
| `BEDROCK_MODEL_ID` | Bedrock model ID (`amazon.nova-micro-v1:0`) | Optional |
| `GOOGLE_MAPS_API_KEY` | Google Routes (`TRAFFIC_AWARE` + `TRANSIT`), Places, Weather, AQI, Elevation | Optional |
| `TOMTOM_API_KEY` | Live traffic segment fallback | Optional |
| `SERPAPI_KEY` / `SEARCHAPI_KEY` / `AVIATIONSTACK_KEY` | Live commercial flight offers (flights are hidden if unset) | Optional |

*(If using AWS locally, sign in once with `aws login --profile fastroute`.)*

### 3. Set Up & Run the Backend (FastAPI on port `8000`)

**Windows PowerShell:**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir src --env-file ..\.env --host 127.0.0.1 --port 8000
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn main:app --app-dir src --env-file ../.env --host 127.0.0.1 --port 8000
```

Health check: open `http://127.0.0.1:8000/health` (or interactive API docs at `http://127.0.0.1:8000/docs`).

*(If you have no `.env` file yet, omit `--env-file ..\.env`.)*

### 4. Set Up & Run the Frontend (React + Vite on port `5173`)

Open a **second terminal**:

```bash
cd frontend
npm install
npm run dev
```

Open **`http://localhost:5173`** in your browser! *(Vite automatically proxies `/api/*` to `http://127.0.0.1:8000`.)*

---

## How to Use Fast Route

1. **Pick your starting point:** Tap **Near Me** to use your live GPS (resolved via reverse geocoding), type any city/stop in **From**, or click **Pin From** on the map.
2. **Pick your destination:** Type any place in **To** (or click **Pin To** on the map).
3. **Optional departure planning:** Tap **Now** (top header) to select a future date/time (`AM`/`PM`) so rush-hour/night surge and scheduled rail/flight timings adjust automatically.
4. **Optional language switch:** Tap **English** / **EN** (globe icon) to translate the UI across 8 languages.
5. **Compare & filter:**
   * Check the **live weather/fog/AQI strip** at the top of the list.
   * **#1 Quickest** and **#2 Cheapest** are always pinned at the top.
   * Use the **first-vehicle filter chips** to narrow by the first vehicle you board from your origin.
6. **Inspect & book:** Tap any route card to open the pop-out modal showing **`Boards:` / `Drops:`** timing ranges, tap any hop to zoom the map, tap **Start Navigation** for the 3D route preview, or click a booking link (**IRCTC / ConfirmTkt, redBus, BlaBlaCar, Google Flights, Rapido, Namma Yatri, Uber, Ola**).

---

## Data Sources & Pricing Formulas

| Mode / Signal | Live API / Open Dataset Used | Estimate / Formula When Unlicensed |
|---|---|---|
| **Road geometry, traffic & tolls** | Amazon Location `geo-routes`, Google Routes `TRAFFIC_AWARE`, TomTom, OSRM | Range buffers account for traffic & weather variance |
| **Place search & GPS `Near Me`** | Amazon Location `geo-places`, Google Places/Geocoding, Photon, Nominatim | Raw `(lat, lon)` coordinate label if all APIs are offline |
| **Weather, fog risk, visibility & AQI** | Google Weather / Air Quality / Elevation, Open-Meteo | Visibility/rain/wind adjust `P(catch)` & travel time multipliers |
| **Flights** | SerpApi Google Flights, SearchApi, Aviationstack | Omitted if no live API returns offers (zero fabricated flights) |
| **Trains & MMTS** | DataMeet Indian Railways open dataset + verified `#17033`/`#17034` override | Distance-based fare bands (`VB/RAJ/SHT/DRNT`: ₹1.30–2.15/km; `PASS/MEMU/DEMU`: ₹0.22–0.45/km; `Exp`: ₹0.45–1.45/km); MMTS omitted without real DataMeet match |
| **City/Intercity Buses & Metro** | Google Transit API, OSM Overpass, curated hub pools | Intra-city stage slabs (`ordinary` ₹15–50, `metro_express` ₹15–60, `deluxe` ₹15–70) & Mahalakshmi rules |
| **Bike / Auto / Cab** | Live traffic duration & INR tolls from road APIs | `base_fare + per_km * dist + per_min * dur` × rain/fog/terrain/rush-hour (`1.12×`)/night (`1.22×`) surge (`0.90×–1.15×` band) |
| **Coastal Ferry / Ship** | Static navigable port pairs | Estimated speed (`34 km/h`) & fare band (`₹4.5–7.2/km`) — no free live Indian ferry API |
| **Carpool (BlaBlaCar)** | Live road distance & traffic duration | Shared-seat formula + direct redirect to `blablacar.in/search` |

---

## Running Tests & Verification

**Backend:**
```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check src tests
.\.venv\Scripts\python.exe -m mypy src
.\.venv\Scripts\python.exe -m pytest -v
```

**Frontend & E2E (keep both servers running for Playwright):**
```bash
cd frontend
npm test
npm run build
npx playwright test
```

Latest verified status:
* **Backend:** `ruff` clean · `mypy` clean (`21 source files`) · **`135/135` pytest passing** (including live AWS tests in `ap-south-1`).
* **Frontend:** **`17/17` Vitest** · `tsc -b && vite build` clean · **`6/6` Playwright E2E** (desktop + `390×844` mobile).

---

## Deploying to AWS (Serverless)

```powershell
sam build --use-container
sam deploy --guided
```

Upload `backend/src/data/corridor_graph.json` to the created `CorridorDataBucket` S3 bucket, then deploy `frontend/` (`npm run build`) to AWS Amplify Hosting with `VITE_API_BASE_URL` set to the `ApiUrl` output from SAM.

---

## Troubleshooting

* **`LoginRefreshRequired` / AWS credentials expired:** Run `aws login --profile fastroute` (short-term browser sessions expire after 12 hours).
* **No flights appear for a route:** Flights are intentionally hidden unless at least one live airline key (`SERPAPI_KEY`, `SEARCHAPI_KEY`, or `AVIATIONSTACK_KEY`) returns real offers for that airport pair.
* **`three` module not found:** Run `npm install` inside `frontend/`.
* **Port already in use (`8000` or `5173`):** Stop the previous Uvicorn/Vite process or pass a different port.
* **First rail search feels slower:** On cold start, the backend downloads/hydrates open-data rail and airport indexes into `backend/src/data/.cache/` (subsequent searches are instant).

---

## Repository Structure

```text
fastroute/
├── template.yaml           # AWS SAM IaC (CloudFront + Lambda + HTTP API + S3 + DynamoDB + SNS + Location)
├── .env.example            # Template of environment variables (copy to .env)
├── backend/
│   ├── src/
│   │   ├── main.py         # FastAPI app + Mangum Lambda handler (/optimize, /places/search, /places/reverse, /ridecheap)
│   │   ├── monitor_handler.py # EventBridge corridor monitor + SNS alerts
│   │   ├── data/           # AWS Location, AWS services, Google Routes/Weather/AQI/Elevation, Flights, DataMeet Rail/Airports
│   │   └── engine/         # Cost slabs, RideCheap tariffs, P(catch)/MEAT reliability, multimodal & Pareto router
│   └── tests/              # pytest unit, accuracy, bias & live AWS integration tests
└── frontend/
    ├── src/                # React + Vite + Tailwind + MapLibre GL + Three.js + i18n (8 languages)
    └── e2e/                # Playwright end-to-end tests (desktop + 390px mobile)
```

---

## Attributions & Security Notes

* **Open Data & Maps:** DataMeet Indian Railways, OurAirports CSV, OpenStreetMap Overpass & OpenFreeMap vector tiles, Open-Meteo API, Google Routes/Weather/AQI/Elevation, and TomTom Traffic API.
* **Frameworks:** FastAPI, Mangum, Pydantic, React, Vite, Tailwind CSS, MapLibre GL JS, Three.js, Lucide React.
* **RideCheap Disclaimer:** `"Traffic-Adjusted Tariff Estimate"` indicates formula-based estimates using live traffic durations; `"ONDC Hook Ready"` indicates adapter-ready formatting for ONDC mobility providers.
* **Security:** Never commit `.env` or API keys to a public repository.


## License

MIT License — see [LICENSE](LICENSE).
