# `myimplementation.md` — Branch Implementation & AI Merge Guide

> **Purpose:** This file documents every change made on branch **`dev/local-setup`** so that an AI agent (or developer) merging `dev/local-setup` into **`main`** can preserve **both** this branch's hardening/fixes **and** any independent feature developed concurrently on `main`, with zero regressions or lost functionality.

---

## 1. Branch & Diff Metadata

- **Branch:** `dev/local-setup`
- **Base commit (branched from `main` / `origin/main`):** `3ff69af` (`optimizing the ui and the search engine`)
- **Total modified files:** **29 files** (`+729 / -250` lines)
- **Verification status on this branch:**
  - `backend`: `pytest -q` → **122 passed, 3 skipped, 0 failed** (3 skipped require live `.env` AWS/Google keys)
  - `backend`: `ruff check src tests` → **All checks passed**
  - `backend`: `mypy src` → **Success: no issues found in 21 source files**
  - `frontend`: `npx tsc --noEmit` → **Pass**
  - `frontend`: `npm test` (Vitest) → **3/3 passed**
  - `frontend`: `npm run build` → **Pass** (main chunk `index-*.js` reduced from `1,336.8 kB` → `255.5 kB`; `maplibre` split into its own lazy chunk)
  - Live probes: `GET /`, `GET /health`, and Vite proxy `GET /api/health` all return `200 OK`

---

## 2. Non-Negotiable Invariants to Preserve During Merge

When resolving any conflict against new feature code on `main`, **keep the teammate's new feature logic** AND **preserve these invariants from `dev/local-setup`**:

1. **CloudFront `/api/*` routing:** `/api` prefix MUST be stripped before reaching API Gateway (`ApiPrefixRewriteFunction`), `/api/*` MUST use `CachingDisabled` + `AllViewerExceptHostHeader`, and `404` MUST NOT be globally rewritten to `200 /index.html` (SPA fallback happens via `SpaRewriteFunction` only on extensionless paths).
2. **No wildcard CORS by default:** API Gateway uses `CorsOrigins` (`!Split [",", !Ref CorsOrigins]`), and `config.py` never widens empty `CORS_ORIGINS` to `"*"`.
3. **No plaintext API key transmission:** Aviationstack uses `https://`, never `http://`.
4. **Prompt-injection & input bounds on Bedrock:** `PlacePoint` / `departure_time` enforce `max_length`, user strings are control-char sanitized (`_clean_prompt_field`), and instructions stay in Bedrock's `system` role.
5. **No DOM XSS or unvalidated deep links:** MapLibre popups MUST use `.setDOMContent(...)` with `textContent` (never `.setHTML(...)` with interpolated strings). Ride-app links MUST pass through `sanitizeDeepLink(...)` with `rel="noopener noreferrer"`.
6. **No blocking sync I/O inside `async def` handlers:** DynamoDB cache reads/writes in `traffic.py` and dataset disk/JSON work in `live_hubs.py` stay wrapped in `asyncio.to_thread(...)`.
7. **No silent wrong-corridor fallbacks:** `POST /ridecheap` must never silently fall back to `ALWL -> GDM`; invalid non-custom stop IDs return HTTP 404.
8. **Request cancellation:** `searchPlaces`, `evaluateJourney`, and `fetchNearestStop` accept optional `signal?: AbortSignal`; callers abort stale in-flight requests on cleanup.
9. **Accessibility contracts:** Modals keep `role="dialog"`, `aria-modal="true"`, Escape close, and backdrop-click close. `PlaceInput` keeps ARIA combobox/listbox keyboard navigation. Map pins remain `<button>` elements with `aria-label`. Route filter chips use `role="group"` + `aria-pressed` (not incomplete `role="tablist"`).
10. **Secrets hygiene:** Never hardcode an AWS account ID in committed tests or rename/commit local `.env` files.

---

## 3. Contract & Behavioral Changes (Watch for Interactions with `main`)

If the other developer's feature on `main` calls or tests any of these, align their code as noted:

| Area | Change on `dev/local-setup` | Impact if `main` adds features |
| :--- | :--- | :--- |
| `backend/src/models.py` | `PlacePoint.id` max 64, `name` max 120, `address` max 256; `OptimizeRequest.departure_time` & `RideCheapRequest.departure_time` max 64 | Keep these `Field(max_length=...)` bounds when adding new fields to these models |
| `backend/src/main.py` | Added `GET /` returning `{"service": "fastroute", "status": "ok", "health": "/health"}` | Keep alongside any new endpoints |
| `backend/src/main.py` | `POST /ridecheap` returns HTTP `400` if `pickup_id == destination_id`, checks reverse edge `(dest, pickup)`, falls back to haversine road estimate (`straight_km * 1.25`), and parses/applies `departure_time` | Keep when extending `/ridecheap` |
| `backend/src/main.py` | `_to_stop_node(..., known_stop_ids=...)` assigns `fallback_id` (`CUSTOM_ORIGIN`/`CUSTOM_DEST`) for *any* ID not in `graph.stops` (prevents ID collision if two custom pins share a non-`"CUSTOM"` ID) | Pass `known_stop_ids` at any new call sites |
| `backend/src/main.py` | Non-custom stop IDs missing from `graph.stops` raise HTTP `404` instead of silently substituting `GDK`/`GDM` | Keep strict validation |
| `frontend/src/lib/api.ts` | `API_BASE` strips trailing slashes; `evaluateJourney`, `searchPlaces`, and `fetchNearestStop` accept optional `signal?: AbortSignal`; added `sanitizeDeepLink(raw)` and `readSafeErrorMessage(res, fallback)` | Existing callers without `signal` still compile; pass `signal` in new `useEffect` hooks |
| `frontend/src/components/RouteCards.tsx` | Filter chips changed from `role="tablist"`/`role="tab"` to `role="group"` + `aria-pressed`; `quickestRoute` computed via `.reduce` on `expected_duration_min` | Any new Playwright test on `main` using `getByRole("tab", ...)` for mode filters must use `getByRole("button", ...)` |
| `frontend/src/App.tsx` | `MapCanvas` is lazy-loaded via `React.lazy` + `Suspense`; root container uses `h-dvh` instead of `h-screen` | Keep `Suspense` wrapper if adding new props to `MapCanvas` |
| `frontend/vite.config.ts` | Added `build.rollupOptions.output.manualChunks` (`maplibre`, `react`) and `preview.proxy` | Merge any new plugins/proxies without removing `manualChunks` |
| `template.yaml` | Dynamic `FastRouteStateTable` name (no hardcoded `TableName`), stack-prefixed `TopicName`, CloudFront `ApiPrefixRewriteFunction` & `SpaRewriteFunction`, managed cache policies, API Gateway `DefaultRouteSettings` throttling | Attach any new Lambda/API routes cleanly; keep `CorsOrigins` and `S3ReadPolicy` |

---

## 4. File-by-File Implementation Map & Conflict Resolution Rules

### 4.1 Infrastructure & Documentation

| File | Conflict Risk | What Was Changed | Merge Rule if `main` Also Edited It |
| :--- | :---: | :--- | :--- |
| `template.yaml` | **High** | Removed hardcoded `TableName: FastRouteState`; changed `TopicName` to `${AWS::StackName}-SwitchAlerts`; added `DefaultRouteSettings` throttling (burst 20 / rate 10); replaced `AllowOrigins: ["*"]` with `!Split [",", !Ref CorsOrigins]`; switched both Lambdas from `S3CrudPolicy` to `S3ReadPolicy`; scoped Bedrock IAM to `${BedrockModelId}` and CloudWatch IAM to namespace `FastRoute/Optimizer`; added `ApiPrefixRewriteFunction` + `SpaRewriteFunction` (`cloudfront-js-2.0`); replaced legacy `ForwardedValues` with managed `CachingOptimized` (S3) and `CachingDisabled` + `AllViewerExceptHostHeader` (`/api/*`); removed global `CustomErrorResponses` 404→200 rewrite. | Keep **all** new resources/env vars/IAM permissions added on `main` (e.g., new Lambdas/tables/APIs), while keeping the CloudFront functions, managed cache policies, dynamic table/topic names, `CorsOrigins` split, throttling, and least-privilege policies. If a new Lambda genuinely needs S3 write access, grant `S3WritePolicy` or `S3CrudPolicy` *only* to that Lambda. |
| `README.md` | Low | Documented `--env-file ..\.env` for local `uvicorn` command (with note to omit when no `.env` exists). | Keep both `main`'s new docs and the `--env-file ..\.env` note. |

### 4.2 Backend (`backend/`)

| File | Conflict Risk | What Was Changed | Merge Rule if `main` Also Edited It |
| :--- | :---: | :--- | :--- |
| `backend/requirements-dev.txt` | Low | Added `python-dotenv>=1.0.0` (required by `tests/test_accuracy_bias_env.py`). | Union both dependency lists. |
| `backend/src/config.py` | Medium | Added `_parse_int` / `_parse_float` safe env parsers; replaced `origins or ("*",)` with `origins or default_origins`. | Keep any new settings fields added on `main`, and parse new numeric settings with `_parse_int`/`_parse_float`. |
| `backend/src/models.py` | Medium | Added `max_length` constraints on `PlacePoint` (`id=64`, `name=120`, `address=256`) and `departure_time` (`64`) on `OptimizeRequest` and `RideCheapRequest`. | Keep all new schemas/fields from `main` plus these `Field(max_length=...)` bounds. |
| `backend/src/main.py` | **High** | Added `logging`, `GET /` root route; reuses `aws_services._get_ddb_table` instead of creating unconfigured `boto3.resource` in `_persist_decision` and logs DDB errors; validates `pickup_id != destination_id` (400), reverse edges, haversine fallback, and `departure_time` in `POST /ridecheap`; updates `_to_stop_node` to accept `known_stop_ids`; validates non-custom stop IDs with 404 in `_evaluate_corridor`. | Keep all new endpoints/features from `main`, preserve `GET /`, `_get_ddb_table` reuse + logging, strict stop validation, and the `/ridecheap` fixes. |
| `backend/src/monitor_handler.py` | Medium | Added `logging`, `emit_cloudwatch_metrics(...)`, reused `_get_ddb_table` and `_get_aws_client("sns", ...)`, changed DDB `pk` to `monitor:{ts}:{uuid8}`. | Keep any new alert/monitor logic from `main`, preserving CloudWatch emission, client reuse, logging, and UUID-suffixed PKs. |
| `backend/src/data/aws_location.py` | Low | Normalized naive `depart_dt` to IST in `_effective_aws_departure_iso` (prevents `TypeError` comparing naive vs aware datetime). | Keep IST normalization. |
| `backend/src/data/aws_services.py` | Medium | Added `logging`, `contextlib.closing` on S3 streaming bodies, `_clean_prompt_field` control-char stripping, structured JSON user payload + Bedrock `system` instruction prompt; logs warnings on caught AWS exceptions. | Keep any new AWS helpers from `main`, preserve `contextlib.closing`, logging, and Bedrock prompt-injection hardening. |
| `backend/src/data/google_maps.py` | Low | Added `nanos / 1e9` to `transitFare` parsing (matching `tollInfo`); updated Nominatim `User-Agent` to include project URL. | Keep both `main`'s changes and `nanos` + `User-Agent`. |
| `backend/src/data/gtfs_loader.py` | Low | Added botocore `Config(connect_timeout=1.5, read_timeout=3.0, retries={"max_attempts": 1})`, `contextlib.closing` on S3 body, and `logging.warning`. | Keep timeout config, `closing`, and logging. |
| `backend/src/data/live_flights.py` | Low | Changed Aviationstack URL from `http://` to `https://`; changed default `dep_date` when `depart_dt is None` from tomorrow to today (IST); removed unused `timedelta` import. | Keep `https://` and same-day default. |
| `backend/src/data/live_hubs.py` | Medium | Wrapped disk `read_text`/`write_text`, `_build_indexes_sync`, and `_hydrate_from_disk` in `asyncio.to_thread`; only sets `_LOADED = True` when station & airport index files exist; checks Overpass `"remark"` on empty `elements`; caches empty Overpass results for 30s instead of full TTL / DDB. | Keep any new dataset sources from `main`, while preserving async offloading, conditional `_LOADED`, and negative-cache handling. |
| `backend/src/data/traffic.py` | Medium | Wrapped `_cache_get`/`_cache_put` in `asyncio.to_thread` inside `_fetch_tomtom_leg`; used 30s TTL when all corridor segments are `baseline_fallback`; added `asyncio.Semaphore(5)` around `fetch_batch_road_legs`. | Keep any new routing providers from `main`, preserving `asyncio.to_thread`, short fallback TTL, and concurrency semaphore. |
| `backend/src/data/weather.py` | Low | Handled `MILES` visibility unit explicitly; guarded Open-Meteo elevation list against `None` entries; used 30s TTL for `baseline_fallback` in `_WEATHER_CACHE`. | Keep all three guards alongside any weather enhancements from `main`. |
| `backend/src/engine/multimodal.py` | Medium | In `_rank_flights_for_time`: converted aware timestamps with `.astimezone(base_dt.tzinfo)`, marked any `delta_min < 0` as missed, extended feasible wait window to `1440.0` min; pluralized `"non-stop"` vs `"{n} stop"`; guarded `rc_quotes` in `build_city_hub_transfer_routes` with `if u_dist <= 45.0:` and passed `depart_dt=base_dt`. | Keep new modes/routes from `main` while preserving flight ranking, `"non-stop"`, and 45 km ridecheap cap. |
| `backend/src/engine/policy.py` | Low | Interpolated `settings.hysteresis_min_savings_min` and `settings.hysteresis_min_catch_prob` instead of hardcoded `"15 min"`/`"80%"`; removed hardcoded `"ALWL"`/`"Alwal"` fallback and `"avoids Secunderabad bottleneck"` text. | Keep dynamic settings interpolation and route-derived names. |
| `backend/src/engine/ridecheap.py` | Low | Normalized `depart_dt` to IST (`_IST = ZoneInfo("Asia/Kolkata")`) inside `_time_of_day_surge`. | Keep IST conversion. |
| `backend/tests/test_accuracy_bias_env.py` | Low | Removed hardcoded AWS Account ID `"174311805582"` (checks optional `AWS_ACCOUNT_ID` env var or 12-digit numeric ID); fixed duplicate section header `# 7.` → `# 8.`. | Keep any new tests from `main`; never re-introduce hardcoded AWS account IDs. |

### 4.3 Frontend (`frontend/`)

| File | Conflict Risk | What Was Changed | Merge Rule if `main` Also Edited It |
| :--- | :---: | :--- | :--- |
| `frontend/src/lib/api.ts` | Medium | Stripped trailing slashes from `API_BASE`; added `ALLOWED_DEEP_LINK_SCHEMES` + `sanitizeDeepLink()`; added `readSafeErrorMessage()` (never renders raw HTML/stack traces); added optional `signal?: AbortSignal` on all 3 fetch helpers; used `URLSearchParams` in `fetchNearestStop`; rounded inputs in `formatDurationRange`. | Keep all new API functions added on `main` (applying `readSafeErrorMessage` and optional `signal?: AbortSignal`), plus `sanitizeDeepLink`. |
| `frontend/src/App.tsx` | **High** | Lazy-loaded `MapCanvas` via `React.lazy` + `Suspense` with error fallback; added `AbortController` to route optimization `useEffect`; branched geolocation errors by `err.code`; wrapped `handleMapPickPin` in `useCallback`; changed `h-screen` → `h-dvh`; added `role="status"` / `role="alert"` and inline `"Updating routes…"` bar. | Keep new UI features/controls from `main`, while preserving lazy `MapCanvas`, `AbortController`, `useCallback`, `h-dvh`, and ARIA live regions. |
| `frontend/src/components/MapCanvas.tsx` | **High** | Added `stopLetter()` (Excel-style labels past Z); converted pin markers to `<button type="button" aria-label="...">`; skipped `onSelectHop` while `pinMode` is active; replaced popup `.setHTML(...)` with DOM nodes + `textContent` (`.setDOMContent`); supported `VITE_MAP_TILE_URL`; cleaned up `map.off("load", drawOverlay)` and refs on unmount/empty polyline; added `role="region" aria-label="Route map"` and `aria-pressed` on `Pin From`/`Pin To`; avoided trailing space on `"Arrive "`. | Keep new map layers/controls from `main`, while **strictly** keeping `.setDOMContent`, `<button>` pins, `map.off("load", ...)`, `VITE_MAP_TILE_URL`, and `aria-pressed`. |
| `frontend/src/components/PlaceInput.tsx` | Medium | Added `AbortController` + ignore `AbortError`; added explicit `searchError` UI (`role="alert"`); guarded `Enter` while `loading`; skipped literal `"Pinned ("` query for `CUSTOM` pins; closed dropdown and reverted text on container `onBlur` / outside click; implemented ARIA combobox/listbox/option + `ArrowUp`/`ArrowDown`/`Escape`; improved label/placeholder contrast (`text-slate-600`). | Keep new props/badges from `main` while preserving `AbortController`, keyboard nav, and ARIA combobox attributes. |
| `frontend/src/components/RideCheapModal.tsx` | Medium | Added Escape & backdrop-click close; added `role="dialog" aria-modal="true" aria-labelledby="ride-categories-title"`; wrapped links with `sanitizeDeepLink` + `rel="noopener noreferrer"`; updated close button `aria-label` to `"Close ride categories drawer"`. | Keep new ride categories/UI from `main`, preserving dialog ARIA, Escape/backdrop close, and `sanitizeDeepLink`. |
| `frontend/src/components/RouteDetailModal.tsx` | Medium | Added Escape & backdrop-click close; added `aria-expanded={isFocused}` on hop buttons; replaced hardcoded `"Bus ticket included"` with `"Free"` (walk) / `"Included"` (other zero-fare modes); guarded booking link with `sanitizeDeepLink` + `rel="noopener noreferrer"`. | Keep new hop details from `main`, preserving Escape/backdrop close, `aria-expanded`, and `sanitizeDeepLink`. |
| `frontend/src/components/DepartModal.tsx` | Low | Added Escape & backdrop-click close; widened `max-w-sm` → `max-w-md` (fixes cramped time input); added `role="alert"` on validation error; removed internal `"RideCheap"` text from user-facing subtitle. | Keep new departure options from `main`, preserving Escape/backdrop close, `max-w-md`, and `role="alert"`. |
| `frontend/src/components/RouteCards.tsx` | Medium | Only resets `modeFilter` to `"all"` when the active filter no longer has matching routes; computes `quickestRoute` by `expected_duration_min`; changed filter chips from `role="tablist"`/`role="tab"` to `role="group"` + `aria-pressed`; added `aria-pressed={isSelected}` on route cards. | Keep any new badges/filter chips from `main`, preserving `role="group"` + `aria-pressed` and duration-based `quickestRoute`. |
| `frontend/e2e/fastroute.spec.ts` | Low | Updated mode filter clicks from `getByRole("tab", ...)` to `getByRole("button", { name: ..., exact: true })`. | Keep synchronized with `RouteCards.tsx`. |
| `frontend/vite.config.ts` | Low | Added `build.rollupOptions.output.manualChunks` (`maplibre`, `react`) and `preview.proxy` mirroring `server.proxy`. | Keep both blocks when adding Vite config changes. |

---

## 5. Step-by-Step AI Merge Procedure

When merging `dev/local-setup` into `main` (after committing both branches cleanly):

1. **Fetch & inspect divergence:**
   ```powershell
   git status
   git checkout main
   git pull origin main
   git merge --no-ff --no-commit dev/local-setup
   ```
2. **Resolve any conflicted files** using Section 4 above — **never** blindly take `--ours` or `--theirs` on `template.yaml`, `backend/src/main.py`, `frontend/src/App.tsx`, or `frontend/src/components/MapCanvas.tsx`. Combine both branches' features while enforcing Section 2's invariants.
3. **Install updated dev dependency** (if fresh venv):
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
   ```
   *(Or use `uv pip install --python .\.venv\Scripts\python.exe -r requirements-dev.txt`.)*
4. **Run the full verification gate:**
   ```powershell
   # Backend
   cd c:\FastRoute\backend
   .\.venv\Scripts\ruff.exe check src tests
   .\.venv\Scripts\mypy.exe src
   .\.venv\Scripts\python.exe -m pytest -q

   # Frontend
   cd c:\FastRoute\frontend
   npx tsc --noEmit
   npm test
   npm run build
   ```
5. **Confirm API routing & secrets hygiene before finalizing the merge commit:**
   - Verify no `.env` or stray `env` file is staged (`git diff --cached --name-only`).
   - Probe `GET /`, `GET /health`, and `GET /api/health` (via Vite dev/preview proxy) if servers are running.
   - Run Playwright E2E (`npm run test:e2e`) once backend + frontend are running locally.

---

## 6. Deferred Items (Not Modified on `dev/local-setup`)

These remain intentionally untouched to keep this branch focused and avoid breaking upgrades:

- **Frontend `npm audit` advisories (3 critical in `tinypool`, 3 moderate in `@vitest/mocker` / `esbuild`):** Fix requires major upgrade of `vitest` (`v2 → v5`, breaking change). Decide separately on `main` after merge.
- **Architectural refactors:** Splitting large `engine/multimodal.py` (1,668 lines) and `engine/router.py` (1,454 lines), bounded LRU TTL cache helper, shared lifespan-managed `httpx.AsyncClient`, and wiring `evaluate_switch_policy` into `optimize_custom_places`.
- **Secrets Manager / Auth:** Moving third-party API keys from CloudFormation parameters into AWS Secrets Manager / SSM `SecureString` and adding authentication/WAF rate-limiting for `/journey/evaluate`.
- **Python version alignment:** `pyproject.toml` requires `>=3.12` while `ruff`/`mypy`/Lambda target `3.13` (local `.venv` is `3.12.16`).
- **Local `env` hygiene:** On this machine, an untracked file named `env` (without a leading dot) exists at repo root — rename it to `.env` before adding secrets so `.gitignore` protects it.
