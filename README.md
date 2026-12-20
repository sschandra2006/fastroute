# Fast Route (`fastroute`) + RideCheap

An **AWS-powered winter-ready multi-modal Indian transit optimizer** (**Bus, Metro, MMTS, Rail, Flight, Ferry/Ship, Walk, BlaBlaCar & RideCheap**) that helps commuters navigate **winter fog, low visibility, cold-weather connection risk, smog/AQI, and live traffic** across India — with honest timing ranges and per-leg booking links.

## Why Fast Route for Winter?

In Indian winters, morning and late-night **fog, haze, and smog** turn missed bus/rail transfers into long, cold waits. Fast Route combines **real-time visibility, temperature, fog risk, AQI, and road traffic** with a reliability-weighted **Minimum Expected Arrival Time (`MEAT`)** and **`P(catch)` survival model**, then surfaces concise route advice from **Amazon Bedrock** right inside the route list.

## Key Capabilities

* **Zero hardcoded demo start & live GPS `Near Me`:** Opens on a clean neutral map of India (`From` / `To` empty). Tapping **Near Me** resolves your exact device GPS via **`GET /places/reverse`** (**Amazon Location `ReverseGeocode`** → Google Geocoding → Nominatim) without overwriting your destination.
* **Live Winter Conditions & Amazon Bedrock AI Tip:** Displays real-time temperature, fog risk (`Clear` / `Haze` / `Mod Fog` / `Dense Fog`), visibility (`km`), AQI, and a concise **Amazon Bedrock** route tip right above the route cards.
* **Top-2 Ordering & Active-Only First-Vehicle Filters:** Always ranks **#1 Quickest**, **#2 Cheapest** (when distinct), then remaining routes. First-vehicle filter chips (`All`, `Bus`, `Train`, `Metro`, `MMTS`, `Flight`, `Ship`, `Bike`, `Auto`, `Cab / Car`, `Walk`) only appear when matching routes exist from your origin.
* **Honest Option A Data Policy:** Flights appear **only** when returned by a live airline API (`SerpApi` / `SearchApi` / `Aviationstack`); MMTS options appear **only** from real DataMeet schedules; Rapido/Uber/Ola, bus, train, and coastal ferry fares are transparently labeled tariff estimates.
* **English Vector Map + 8-Language Switcher:** Uses **OpenFreeMap** vector tiles forced to clean English/Latin map labels (`name:en`), paired with a header globe pill and pop-out modal translating the UI across **English, Telugu, Hindi, Tamil, Kannada, Malayalam, Marathi, and Bengali**.
* **Hop-by-Hop Pop-Out & Real Booking Handoffs:** Tap any route to inspect `Boards:` / `Drops:` timing ranges, zoom individual hops on the map, preview 3D navigation (`Three.js` + `MapLibre`), and jump directly to **IRCTC / ConfirmTkt, redBus, BlaBlaCar, Google Flights, Rapido, Namma Yatri, Uber, or Ola**.

## AWS Architecture

| AWS Service | Role in Fast Route |
|---|---|
| **Amazon Location Service** (`geo-places`, `geo-routes`) | Live place search, GPS reverse geocoding (`Near Me`), and traffic-aware road routing with tolls |
| **Amazon Bedrock** (`amazon.nova-micro-v1:0`) | Generates concise route tips surfaced directly inside the UI |
| **Amazon DynamoDB** (`FastRouteState`) | TTL cache for places, routes, weather/AQI, and live flights + persisted switch decisions |
| **Amazon S3** (`CorridorDataBucket`) | Stores corridor graph and cached open-data rail/airport indexes |
| **Amazon CloudWatch** (`FastRoute/Optimizer`) | Tracks `OptimizeLatencyMs`, `RoutesEvaluated`, and `FastestEtaMinutes` |
| **Amazon SNS** + **EventBridge** | Automated corridor disruption alerts (`monitor_handler.py`) |
| **AWS Lambda** + **HTTP API** + **CloudFront** | Defined in [`template.yaml`](template.yaml) (AWS SAM IaC, Python 3.13 + Mangum) |

## Demo Video

* **3-minute demo video:** *(Add your recorded video link here before submitting.)*

## Repository Structure

```text
fastroute/
├── template.yaml           # AWS SAM IaC (CloudFront + Lambda + HTTP API + S3 + DynamoDB + SNS + Location)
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

## Local Development

### Backend (FastAPI)

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir src --env-file ..\.env --reload --port 8000
```

Run checks:

```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check src tests
.\.venv\Scripts\python.exe -m mypy src
.\.venv\Scripts\python.exe -m pytest -v
```

### Frontend (React + Vite)

```powershell
cd frontend
npm install
npm run dev
```

Run tests & build:

```powershell
cd frontend
npm test
npm run build
npx playwright test
```

## AWS Serverless Deployment

```powershell
sam build --use-container
sam deploy --guided
```

Upload `backend/src/data/corridor_graph.json` to the provisioned `CorridorDataBucket` S3 bucket and point `frontend/` (`VITE_API_BASE_URL`) at the deployed `ApiUrl` output on AWS Amplify Hosting.

## Verification Status

* **Backend:** `ruff` clean · `mypy` clean (`21 source files`) · **`135/135` pytest passing** (including live AWS STS, S3, DynamoDB, SNS, and Amazon Location tests in `ap-south-1`).
* **Frontend:** **`17/17` Vitest** · `tsc -b && vite build` clean · **`6/6` Playwright E2E** (desktop + `390×844` mobile).

## Attributions & Disclaimers

* **Open Data & Maps:** DataMeet Indian Railways, OurAirports CSV, OpenStreetMap Overpass & OpenFreeMap vector tiles, Open-Meteo API, Google Routes/Weather/AQI/Elevation, and TomTom Traffic API.
* **RideCheap Disclaimer:** `"Traffic-Adjusted Tariff Estimate"` fares use regional tariff formulas with live traffic durations; `"ONDC Hook Ready"` indicates adapter-ready formatting for ONDC mobility providers.
* **Open-Source Frameworks:** FastAPI, Mangum, Pydantic, React, Vite, Tailwind CSS, MapLibre GL JS, Three.js, Lucide React.
