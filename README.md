# Fast Route (`fastroute`) + RideCheap

A regional-to-urban mid-journey transit switch and fare-transparency optimizer for North Hyderabad (**Godavarikhani -> Shamirpet -> Alwal -> Suchitra / Secunderabad -> Gandimaisamma**).

## Problem & Solution

Regional commuters arriving on trunk buses often stay onboard through congested urban hubs like **Secunderabad / JBS**, losing 35–60 minutes in traffic or winter fog bottlenecks even after paying their sunk trunk fare (e.g., `₹430`). **Fast Route** evaluates mid-journey lateral switches at **Alwal** (direct **24S/273** `430 + 40`, split via **Suchitra** `430 + 20 + 40`, or **RideCheap** on-demand handoff) using:

* **Sunk-cost-aware TGSRTC economics** with **Mahalakshmi** `₹0` free-bus waiver support and marginal `₹/min saved`.
* **Stochastic `P(catch)` & MEAT** factoring in **Open-Meteo** winter visibility and **TomTom** corridor delays.
* **Anti-flapping hysteresis gate** (suppresses switches saving under 15 min or below 80% connection survival unless a budgeted RideCheap backup exists).
* **RideCheap comparator** sorting Bike-Taxi, ONDC-ready Auto, and Economy Cab estimates cheapest-first with pre-filled mobile deep-link URIs.

## Repository Structure

```text
fastroute/
├── template.yaml           # AWS SAM IaC (Lambda, HTTP API Gateway, S3, DynamoDB, EventBridge, SNS)
├── backend/
│   ├── requirements.txt    # Runtime Lambda dependencies (FastAPI, Mangum, Pydantic, httpx, boto3)
│   ├── requirements-dev.txt
│   ├── pyproject.toml
│   ├── src/
│   │   ├── main.py         # FastAPI app + Mangum Lambda handler
│   │   ├── monitor_handler.py # EventBridge corridor monitor + SNS alerts
│   │   ├── data/           # GTFS corridor graph, TomTom traffic client, Open-Meteo weather client
│   │   └── engine/         # Cost, RideCheap, reliability (P(catch)/MEAT), hysteresis policy, router
│   └── tests/              # pytest unit and FastAPI TestClient contract tests
└── frontend/               # React + Vite + Tailwind CSS + MapLibre GL dashboard
```

## Local Development

### Backend (FastAPI)

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir src --reload --port 8000
```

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
