# Fast Route — Final Environment Variables, Enabled APIs & High-Accuracy Prediction Report

> **Scope:** Read-only audit of the current codebase (`f:\routefast`). No code files were modified.

---

## 1. Summary: How Many APIs & Credentials You Need

For **maximum prediction accuracy with the code already implemented today**, you need:

1. **Google Cloud Console (1 API Key -> Enable 5 Google Maps Platform Libraries)**
   - **Places API (New)** — global & all-India free-text place search
   - **Routes API** — live traffic-aware driving durations (`TRAFFIC_AWARE`), `TRANSIT` multimodal steps/fares, and highway `TOLLS`
   - **Weather API** — live temperature, humidity, wind, fog visibility, precipitation (`qpf`), and weather condition
   - **Air Quality API** — live `us_aqi` / regional AQI for open 2-wheeler vs. enclosed Metro/Cab scoring
   - **Elevation API** — Earth DEM elevation profile (`origin -> midpoint -> destination`) for ghat/climb grade penalties
2. **Amazon Web Services (AWS Account + IAM Credentials locally / SAM Role in cloud)**
   - **Amazon Location Service v2** (`geo-places:SearchText`, `geo-routes:CalculateRoutes` with live `DepartureTime`, free-flow traffic baseline, `ShortestRoute`, and `Tolls` in `INR`)
   - **Amazon Bedrock** (`bedrock-runtime` `converse()` AI travel tip)
   - **Amazon S3** (open-data lake: `rail_stations.json`, `rail_trains.json`, `airports_in.json`, `corridor_graph.json`)
   - **Amazon DynamoDB** (`FastRouteState` shared TTL cache + monitor decisions)
   - **Amazon CloudWatch** (`PutMetricData` latency/ETA telemetry + Lambda error alarm)
   - **Amazon SNS + EventBridge** (20-minute corridor check + switch alerts in `monitor_handler.py`)
3. **TomTom Developer Portal (1 API Key)** — live traffic fallback routing when Google/AWS are unavailable.
4. **Live Flight Alternatives (Amadeus Self-Service was shut down July 17, 2026)** — real scheduled commercial flights & live INR ticket prices via **SerpApi (`SERPAPI_KEY`)**, **SearchApi (`SEARCHAPI_KEY`)**, or schedule-only fallback via **Aviationstack (`AVIATIONSTACK_KEY`)** (all offer free cardless developer tiers).

> **Zero-key free fallback feeds** are also active automatically when any paid key is blank: **Open-Meteo Weather**, **Open-Meteo Air Quality (`us_aqi`)**, **Open-Meteo Elevation (Copernicus 30m DEM)**, **OSRM**, **Photon**, **OpenStreetMap Nominatim**, **Overpass API**, **DataMeet Railways**, and **OurAirports**.

---

## 2. Complete Reference of Current Environment Variables

All backend environment variables are parsed in [config.py](file:///f:/routefast/backend/src/config.py) (listed in [.env.example](file:///f:/routefast/.env.example) and provisioned for cloud deployment in [template.yaml](file:///f:/routefast/template.yaml)). The single frontend build variable is read in [api.ts](file:///f:/routefast/frontend/src/lib/api.ts).

### 2.1 Google Maps Platform (1 Key -> 5 APIs)

| Variable | Default | Used In | Where to Find & Enable |
| :--- | :--- | :--- | :--- |
| `GOOGLE_MAPS_API_KEY` | `""` | [google_maps.py](file:///f:/routefast/backend/src/data/google_maps.py), [traffic.py](file:///f:/routefast/backend/src/data/traffic.py), [weather.py](file:///f:/routefast/backend/src/data/weather.py) | **Google Cloud Console** (`console.cloud.google.com`) -> Select/Create Project -> **Billing** (link billing account) -> **APIs & Services -> Library** -> enable all **5** libraries below -> **Credentials -> Create credentials -> API key** -> restrict key to those 5 APIs. |

**Exact 5 Google Libraries & Endpoints Called by the Codebase:**
1. **Places API (New)** -> `POST https://places.googleapis.com/v1/places:searchText`
2. **Routes API** -> `POST https://routes.googleapis.com/directions/v2:computeRoutes` (`DRIVE` with `TRAFFIC_AWARE` + `TOLLS`, and `TRANSIT`)
3. **Weather API** -> `GET https://weather.googleapis.com/v1/currentConditions:lookup`
4. **Air Quality API** -> `POST https://airquality.googleapis.com/v1/currentConditions:lookup`
5. **Elevation API** -> `GET https://maps.googleapis.com/maps/api/elevation/json`

---

### 2.2 Amazon AWS Credentials & Region

| Variable | Default | Used In | Where to Find & Enable |
| :--- | :--- | :--- | :--- |
| `AWS_REGION` | `ap-south-1` | [config.py](file:///f:/routefast/backend/src/config.py), [aws_location.py](file:///f:/routefast/backend/src/data/aws_location.py), [aws_services.py](file:///f:/routefast/backend/src/data/aws_services.py) | Choose your AWS deployment region (`ap-south-1` Mumbai for lowest Indian latency; check Bedrock model access in your chosen region). |
| `AWS_ACCESS_KEY_ID` | *(from boto3 env/profile)* | `boto3` SDK (local Windows dev) | **AWS Console -> IAM -> Users -> `<your-user>` -> Security credentials -> Create access key** (or `aws sso login` / `AWS_PROFILE`). **Do not** hardcode inside Lambda `.env` — [template.yaml](file:///f:/routefast/template.yaml) uses IAM execution roles automatically. |
| `AWS_SECRET_ACCESS_KEY` | *(from boto3 env/profile)* | `boto3` SDK (local Windows dev) | Shown once when creating the IAM access key above. |
| `AWS_SESSION_TOKEN` | *(optional)* | `boto3` SDK (temporary STS/SSO only) | Generated automatically by `aws sts` / IAM Identity Center if using temporary sessions. |

---

### 2.3 Amazon AWS Service Variables

| Variable | Default | Used In | Where to Find & Enable |
| :--- | :--- | :--- | :--- |
| `AWS_USE_LOCATION` | `false` (`true` in [template.yaml](file:///f:/routefast/template.yaml)) | [google_maps.py](file:///f:/routefast/backend/src/data/google_maps.py), [traffic.py](file:///f:/routefast/backend/src/data/traffic.py), [aws_location.py](file:///f:/routefast/backend/src/data/aws_location.py) | Set to `true`. Ensure IAM user/role has `geo-places:SearchText` and `geo-routes:CalculateRoutes`. (Amazon Location v2 does **not** require legacy Place Index / Route Calculator resource names.) |
| `ROUTING_PROVIDER_PRIORITY` | `auto` (`aws` in [template.yaml](file:///f:/routefast/template.yaml)) | [google_maps.py](file:///f:/routefast/backend/src/data/google_maps.py), [traffic.py](file:///f:/routefast/backend/src/data/traffic.py) | Set `aws` to prioritize Amazon Location (`geo-places` / `geo-routes`) first while still using Google for Weather, Elevation, Air Quality, and `TRANSIT`; set `google` or `auto` to try Google first when `GOOGLE_MAPS_API_KEY` is present. |
| `BEDROCK_MODEL_ID` | `""` (`amazon.nova-micro-v1:0` in [template.yaml](file:///f:/routefast/template.yaml)) | [aws_services.py](file:///f:/routefast/backend/src/data/aws_services.py), [main.py](file:///f:/routefast/backend/src/main.py) | **AWS Console -> Amazon Bedrock -> Model access** (request/enable access) **-> Foundation models / Model catalog** -> copy model ID (e.g., `amazon.nova-micro-v1:0`). Requires `bedrock:InvokeModel` IAM permission. |
| `FASTROUTE_S3_BUCKET` | `""` | [aws_services.py](file:///f:/routefast/backend/src/data/aws_services.py), [live_hubs.py](file:///f:/routefast/backend/src/data/live_hubs.py) | **AWS Console -> S3 -> Create bucket** (copy exact bucket name), or deploy [template.yaml](file:///f:/routefast/template.yaml) which provisions `CorridorDataBucket`. |
| `FASTROUTE_S3_OPEN_DATA_PREFIX` | `open_data` | [live_hubs.py](file:///f:/routefast/backend/src/data/live_hubs.py) | S3 folder prefix storing `rail_stations.json`, `rail_trains.json`, and `airports_in.json`. |
| `FASTROUTE_CORRIDOR_S3_KEY` | `corridor_graph.json` | [gtfs_loader.py](file:///f:/routefast/backend/src/data/gtfs_loader.py) | S3 object key inside `FASTROUTE_S3_BUCKET` for dynamic corridor stop/edge overrides. |
| `FASTROUTE_DDB_TABLE` | `""` locally (`FastRouteState` on Lambda) | [aws_services.py](file:///f:/routefast/backend/src/data/aws_services.py), [main.py](file:///f:/routefast/backend/src/main.py), [monitor_handler.py](file:///f:/routefast/backend/src/monitor_handler.py) | **AWS Console -> DynamoDB -> Create table**: Name `FastRouteState`, Partition key `pk` (`String`), Billing `On-demand`, then enable **TTL** on attribute `expires_at`. Keep blank `""` locally if no DynamoDB table exists yet. |
| `CLOUDWATCH_NAMESPACE` | `""` (`FastRoute/Optimizer` in [template.yaml](file:///f:/routefast/template.yaml)) | [aws_services.py](file:///f:/routefast/backend/src/data/aws_services.py), [main.py](file:///f:/routefast/backend/src/main.py) | Any custom namespace string, e.g., `FastRoute/Optimizer`. View metrics in **AWS Console -> CloudWatch -> All metrics -> Custom namespaces**. Requires `cloudwatch:PutMetricData`. |
| `FASTROUTE_SNS_TOPIC_ARN` | `""` | [monitor_handler.py](file:///f:/routefast/backend/src/monitor_handler.py) | **AWS Console -> Amazon SNS -> Topics -> Create topic** (`Standard`), subscribe your email/SMS, and copy `arn:aws:sns:<region>:<account-id>:<topic-name>`. |
| `AWS_LAMBDA_FUNCTION_NAME` | *(set automatically by AWS Lambda)* | [config.py](file:///f:/routefast/backend/src/config.py), [live_hubs.py](file:///f:/routefast/backend/src/data/live_hubs.py) | Do **not** set manually; AWS Lambda sets it automatically to switch local cache paths to `/tmp/fastroute_cache` and enable `FastRouteState` defaults. |

---

### 2.4 Live Traffic & Commercial Airline APIs

| Variable | Default | Used In | Where to Find & Enable |
| :--- | :--- | :--- | :--- |
| `TOMTOM_API_KEY` | `""` | [traffic.py](file:///f:/routefast/backend/src/data/traffic.py) | **TomTom Developer Portal** (`developer.tomtom.com`) -> Sign in -> **Dashboard -> Keys -> Create new key** (enable Routing API). |
| `SERPAPI_KEY` | `""` | [live_flights.py](file:///f:/routefast/backend/src/data/live_flights.py) | **SerpApi** (`serpapi.com`) -> Free account (no credit card) -> **Dashboard -> Your Private API Key** (queries live Google Flights `INR` fares). |
| `SEARCHAPI_KEY` | `""` | [live_flights.py](file:///f:/routefast/backend/src/data/live_flights.py) | **SearchApi** (`searchapi.io`) -> Free account -> **API Key** (Google Flights `INR` fallback). |
| `AVIATIONSTACK_KEY` | `""` | [live_flights.py](file:///f:/routefast/backend/src/data/live_flights.py) | **Aviationstack** (`aviationstack.com`) -> Free tier (`100 req/month`, no credit card) -> **API Access Key** (live airline flight numbers & schedules). |

---

### 2.5 Optimizer Tuning, Server & Frontend Variables

| Variable | Default | Used In | Recommended Setting |
| :--- | :--- | :--- | :--- |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | [config.py](file:///f:/routefast/backend/src/config.py), [main.py](file:///f:/routefast/backend/src/main.py) | Include your CloudFront/custom frontend domain in production. |
| `CACHE_TTL_SECONDS` | `300` (`600` in [.env.example](file:///f:/routefast/.env.example)) | [config.py](file:///f:/routefast/backend/src/config.py), caches | `300` (5 min) keeps traffic/weather fresher; `600` reduces API quota usage. |
| `HYSTERESIS_MIN_SAVINGS_MIN` | `15.0` | [policy.py](file:///f:/routefast/backend/src/engine/policy.py) | Minimum net minutes saved (`MEAT`) required before triggering a switch alert (`12.0`–`15.0`). |
| `HYSTERESIS_MIN_CATCH_PROB` | `0.80` | [policy.py](file:///f:/routefast/backend/src/engine/policy.py) | Minimum connection survival probability `P(catch)` required to recommend switching. |
| `HTTP_TIMEOUT_SECONDS` | `4.0` | HTTP clients (`weather`, `traffic`, `google_maps`) | `4.0`–`6.0` seconds for reliable live external calls without stalling UX. |
| `VITE_API_BASE_URL` | `/api` | [api.ts](file:///f:/routefast/frontend/src/lib/api.ts) | Frontend build-time var (`frontend/.env`). Leave unset when using Vite dev proxy or CloudFront `/api/*`; set to API Gateway URL if hosting the frontend separately. |

---

## 3. Recommended `.env` Preset for Highest Accuracy Today

> **Important Local Note:** [config.py](file:///f:/routefast/backend/src/config.py) reads `os.getenv(...)` directly (without `python-dotenv`), so when running locally you **must** pass `--env-file ..\.env` to `uvicorn` (or export variables in your shell):
> ```powershell
> Set-Location "f:\routefast\backend"
> .\.venv\Scripts\python.exe -m uvicorn main:app --app-dir src --env-file ..\.env --host 127.0.0.1 --port 8000
> ```

```dotenv
# Google Maps Platform (enable: Places API New, Routes API, Weather API, Air Quality API, Elevation API)
GOOGLE_MAPS_API_KEY=<your-google-key>

# Live Traffic & Flights
TOMTOM_API_KEY=<your-tomtom-key>
SERPAPI_KEY=<optional-serpapi-key>
SEARCHAPI_KEY=<optional-searchapi-key>
AVIATIONSTACK_KEY=<optional-aviationstack-key>

# Amazon AWS Services (use AWS_PROFILE=fastroute locally via `aws login`, or IAM roles on Lambda)
AWS_REGION=ap-south-1
AWS_PROFILE=fastroute
AWS_USE_LOCATION=true
ROUTING_PROVIDER_PRIORITY=aws
BEDROCK_MODEL_ID=amazon.nova-micro-v1:0
CLOUDWATCH_NAMESPACE=FastRoute/Optimizer
FASTROUTE_S3_BUCKET=<your-s3-bucket-name>
FASTROUTE_S3_OPEN_DATA_PREFIX=open_data
FASTROUTE_CORRIDOR_S3_KEY=corridor_graph.json
FASTROUTE_DDB_TABLE=FastRouteState
FASTROUTE_SNS_TOPIC_ARN=arn:aws:sns:ap-south-1:<account-id>:FastRouteSwitchAlerts

# Freshness & Hysteresis Tuning
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
CACHE_TTL_SECONDS=300
HYSTERESIS_MIN_SAVINGS_MIN=15.0
HYSTERESIS_MIN_CATCH_PROB=0.80
HTTP_TIMEOUT_SECONDS=5.0
```

**Why this combination maximizes accuracy:**
- `ROUTING_PROVIDER_PRIORITY=aws` + `AWS_USE_LOCATION=true` uses Amazon Location (`geo-places`, `geo-routes` with live `DepartureTime`, free-flow comparison, `ShortestRoute`, and `Tolls`) as primary road/place engine, **while** `GOOGLE_MAPS_API_KEY` simultaneously supplies **Google Weather API**, **Google Air Quality API**, **Google Elevation API**, and **Google Routes `TRANSIT`**, and `SERPAPI_KEY` / `SEARCHAPI_KEY` / `AVIATIONSTACK_KEY` supply live commercial flight offers cached in DynamoDB.

---

## 4. Proposed Additional Variables & Feeds for Next-Level Real-World Accuracy

*(Not yet implemented in code — suggested next additions for production-grade Indian multimodal prediction.)*

1. **Live Indian Railways Running Status & Seat Availability (`RAIL_API_KEY`, `RAIL_API_HOST`)**
   - *Gap today:* [live_hubs.py](file:///f:/routefast/backend/src/data/live_hubs.py) uses static open timetables (`rail_trains.json`), which cannot detect 1–3 hour live train delays or `WL`/`RAC` sold-out trains.
   - *Gain:* Live train delay minutes (`NTES` / IRCTC partner APIs / RapidAPI IndianRail) + live class fare/availability (`SL`/`3A`/`CC`) directly updates `meat_min` and train `catch_probability`.

2. **GTFS-Realtime City Transit Feeds (`GTFS_RT_TRIP_UPDATES_URL`, `GTFS_RT_VEHICLE_POSITIONS_URL`, `GTFS_RT_API_KEY`)**
   - *Gap today:* Bus/Metro wait headways (`wait_min`) use fixed averages (`4–10 min`) when Google `TRANSIT` lacks real-time agency feeds.
   - *Gain:* Replaces assumed headway wait times with live GPS bus/metro arrival ETAs from state transit agencies (e.g., Delhi OTD, Kochi Metro, Hyderabad/Chennai open GTFS-RT).

3. **ONDC / Live Ride-Hailing Fare Quotes (`ONDC_BAP_ID`, `ONDC_BAP_URI`, `ONDC_SIGNING_PRIVATE_KEY`)**
   - *Gap today:* [ridecheap.py](file:///f:/routefast/backend/src/engine/ridecheap.py) uses weather/traffic/toll-adjusted regional tariff slabs rather than live driver supply surges.
   - *Gain:* Live `search` / `on_search` quotes from ONDC mobility networks (e.g., Namma Yatri / Yaary / Metro ride partners) capture real driver scarcity and surge multipliers.

4. **Fuel Price & Dynamic Bus Tariff Sync (`FUEL_PRICE_INR_PER_L`, `TARIFF_S3_KEY`)**
   - *Gap today:* Highway car fuel cost (`₹10.5/km`) and TGSRTC/Interstate bus fare slabs are constants in Python.
   - *Gain:* Storing state-wise RTC fare slabs & daily diesel/petrol rates in S3 keeps inter-city cost comparisons accurate across inflation and state tariff revisions.

5. **Scheduled Departure Time & Historical ML Calibration (`HISTORICAL_DELAY_TABLE`, `AMADEUS_NON_STOP_ONLY`)**
   - *Gain:* Logging observed `OptimizeLatencyMs`, live traffic deltas, and EventBridge 20-minute corridor snapshots into DynamoDB/S3 allows learning peak-hour junction delay curves (e.g., 8:30–10:30 AM and 5:30–8:30 PM bottlenecks) instead of relying solely on instantaneous snapshots.
