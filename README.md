# Fast Route (`fastroute`) + RideCheap

A nationwide multi-modal Indian transit & corridor optimizer (**Bus, Metro, MMTS, Rail, Flight, Ferry/Ship, Walk & RideCheap**) with live road traffic, weather, elevation/terrain, air quality, and real-time hop-by-hop guidance.

## Key Capabilities

* **Multi-modal path discovery:** Compares multiple road alternatives, up to 3 trains (`Express` vs `Vande Bharat/Rajdhani`), composite `Metro + Train`, live `TRANSIT` legs, up to 3 flights, coastal ferries, pedestrian transfers (`walk` `< 1.2 km`), `Own Car (Fuel + Tolls)`, `Car / Cab Drive`, and `Direct RideCheap`.
* **Live AWS & Google Stack:** Uses **Amazon Location Service** (`geo-routes` + `geo-places`), **Amazon Bedrock**, **Amazon S3**, **Amazon DynamoDB**, **Amazon SNS**, plus **Google Routes** (`TRAFFIC_AWARE`, `TRANSIT`, `tolls`, turn-by-turn steps), **Google Weather / Elevation / Air Quality**, **Open-Meteo**, and **DataMeet Rail**.
* **Sunk-cost & Mahalakshmi aware:** Supports free-bus waivers (`₹0`), time-of-day surge multipliers (rush hour & late night), highway tolls, and non-dominated Pareto pruning.
* **Pin-drop & live navigation:** Map `Pin From` / `Pin To`, GPS-biased place search, departure-time planning, mode filter chips (`All`, `Train`, `Bus`, `Flight`, `Metro`, `Drive / Ride`), turn-by-turn hop instructions, and live `watchPosition` navigation.

## Repository Structure

```text
fastroute/
├── template.yaml           # AWS SAM IaC (CloudFront + Lambda + HTTP API + S3 + DynamoDB + SNS + Location)
├── backend/
│   ├── requirements.txt    # Runtime Lambda dependencies (FastAPI, Mangum, Pydantic, httpx, boto3)
│   ├── requirements-dev.txt
│   ├── pyproject.toml
│   ├── src/
│   │   ├── main.py         # FastAPI app + Mangum Lambda handler (/optimize, /places/search, /stops/nearest)
│   │   ├── monitor_handler.py # EventBridge corridor monitor + SNS alerts
│   │   ├── data/           # AWS Location, Google Routes/Weather/AQI/Elevation, Aviationstack, Rail/Metro hubs
│   │   └── engine/         # Cost, RideCheap surge, reliability (P(catch)/MEAT), multimodal & Pareto router
│   └── tests/              # pytest unit, accuracy, bias & live .env integration tests
└── frontend/               # React + Vite + Tailwind CSS + MapLibre GL app + Playwright E2E tests
```

## Local Development

### Backend (FastAPI)

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir src --env-file ..\.env --reload --port 8000
```

*(Omit `--env-file ..\.env` if you have not created a root `.env` file yet.)*

Run checks:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\ruff.exe check src tests
.\.venv\Scripts\mypy.exe src
```

### Frontend (React + Vite)

```powershell
cd frontend
npm run dev
```

Run tests & build:

```powershell
cd frontend
npm test
npm run build
```

## AWS Serverless Deployment

Deploy with AWS SAM CLI (on Windows, use `--use-container` so native Python 3.13 wheels match AWS Lambda):

```powershell
sam build --use-container
sam deploy --guided
```

Upload `backend/src/data/corridor_graph.json` to the provisioned `CorridorDataBucket` S3 bucket and point `frontend/` (`VITE_API_BASE_URL`) at the deployed `ApiUrl` output on AWS Amplify Hosting.

## Attributions & Disclaimers

* **Datasets & APIs:** HMRL Open Data (GTFS), TGSRTC Open Data / `India_GTFS` community mirrors (with published regional trunk timetable assumptions labeled), OpenStreetMap tiles, TomTom Routing/Traffic API, and Open-Meteo Forecast API.
* **Open-Source Frameworks:** FastAPI (MIT), Mangum (MIT), Pydantic (MIT), React (MIT), Vite (MIT), Tailwind CSS (MIT), MapLibre GL JS (BSD-3-Clause), Lucide React (ISC).
* **RideCheap Disclaimer:** Fares shown as `"Traffic-Adjusted Tariff Estimate"` use regional tariff formulas and live traffic durations; `"ONDC Hook Ready"` indicates adapter-ready formatting for ONDC mobility providers.
* **AI Coding Tools:** Built with AI-assisted engineering workflows following the Fast Route phase-by-phase implementation plan.
