# Weather-Aware Truck Routing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** React + Django app that returns 3 truck routes with weather risk per checkpoint at ETA, a recommendation, and a 0–48 h corridor risk heatmap.

**Architecture:** One Django endpoint `POST /api/routes` does geocoding + routing (TomTom), checkpoint sampling, weather (Open-Meteo, batched + cached), risk classification, ranking and the heatmap grid, and returns one JSON payload. The React (Vite) frontend renders it with MapLibre; the hour slider only switches a paint property.

**Tech Stack:** Python 3.10+, Django 5, requests, pytest + pytest-django, gunicorn; React 18 + Vite (JavaScript), maplibre-gl, OpenFreeMap tiles.

**Spec:** `docs/superpowers/specs/2026-12-12-weather-aware-truck-routing-design.md`

## Global Constraints
- Repo root: `C:\Users\germa\proyects\spotter-truck-routing` (`backend/`, `frontend/`). Never commit `.env`.
- Dependencies limited to: backend `django`, `requests`, `python-dotenv`, `gunicorn`, `pytest`, `pytest-django`; frontend `react`, `react-dom`, `maplibre-gl`, `vite`, `@vitejs/plugin-react`. No UI kit, no CORS package, no DB.
- Risk levels are ints: 0 Low, 1 Moderate, 2 High, 3 Severe, 4 No Travel. Names: `["Low", "Moderate", "High", "Severe", "No Travel"]`.
- Thresholds (edges resolve upward): wind 25/35/45/55 mph; rain ≥0.10 Mod, ≥0.25 High, ≥0.50 Severe, >1.00 No Travel; snow ≥0.5 Mod, ≥1.0 High, ≥2.0 Severe, >3.0 No Travel.
- Load rules: wind ≥55 → 4; wind ≥45 and load >30000 → 4; wind ≥35 and load >40000 → at least 3.
- All API timestamps ISO 8601 UTC with `Z`.
- Shortcuts get a `# shortcut: <limit>, <when to upgrade>` comment.

## Review Focus
1. Upstream returns fewer than 3 routes → show what came back, with a note; never crash. (Task 4 view test)
2. Origin/destination not found or same place → 400 with a clear message. (Task 4)
3. Departure in the past / beyond 7 days, non-numeric or negative load, interval not in {10,25,50} → 400. (Task 4)
4. Route shorter than one interval → still has start and end checkpoints whose segment miles sum to the route length. (Task 2)
5. Upstream timeout / 4xx-5xx from TomTom or Open-Meteo → 502 `{"error": ...}`, and the UI shows it without losing the form. (Tasks 3, 4, 5)

## API contract (shared by backend and frontend)
Request `POST /api/routes`:
```json
{"origin": "Dallas, TX", "destination": "Denver, CO", "departure": "2026-12-13T14:00:00Z", "load_lb": 42000, "interval_miles": 25}
```
Response 200:
```json
{
  "origin": {"lat": 32.77, "lon": -96.79, "label": "Dallas, TX"},
  "destination": {"lat": 39.74, "lon": -104.99, "label": "Denver, CO"},
  "departure": "2026-12-13T14:00:00Z",
  "routes": [{
    "id": 0, "rank": 1, "recommended": true,
    "distance_miles": 793.4, "duration_s": 46000, "arrival": "2026-12-14T02:46:40Z",
    "geometry": [[-96.79, 32.77], "... [lon, lat]"],
    "summary": {"no_travel_miles": 0, "severe_miles": 12.5, "high_miles": 25.0, "avg_risk": 0.41},
    "checkpoints": [{"lat": 32.77, "lon": -96.79, "mile": 0, "eta": "2026-12-13T14:00:00Z",
                     "segment_miles": 12.5, "wind_mph": 14.2, "rain_in": 0.0, "snow_in": 0.0,
                     "level": 0, "level_name": "Low", "reason": "wind"}]
  }],
  "notes": ["TomTom returned 2 routes."],
  "heatmap": {"hours": ["2026-12-13T14:00:00Z", "... 49 items"],
              "cells": [{"lat": 33.0, "lon": -97.0, "s": [0.3, "... 49 floats, 0–4, 2 decimals"]}]}
}
```
Errors: 400 `{"error": "..."}` for bad input / not found, 502 `{"error": "..."}` for upstream failures.

---

### Task 1: Backend scaffold + risk logic

**Files:**
- Create: `.gitignore` (Python, node, `.env`, `dist`), `backend/requirements.txt`, `backend/manage.py`, `backend/config/{__init__,settings,urls,wsgi}.py`, `backend/routing/{__init__,risk}.py`, `backend/pytest.ini`, `backend/.env.example` (`TOMTOM_API_KEY=`, `DJANGO_SECRET_KEY=`, `DJANGO_DEBUG=1`, `ALLOWED_HOSTS=localhost,127.0.0.1`)
- Test: `backend/routing/tests/test_risk.py`

**Interfaces — Produces (`routing/risk.py`):**
- `LEVEL_NAMES: list[str]`
- `wind_level(mph: float) -> int`, `rain_level(in_hr: float) -> int`, `snow_level(in_hr: float) -> int`
- `classify(wind_mph: float, rain_in: float, snow_in: float, load_lb: float) -> tuple[int, str]` — level and reason in `{"wind","rain","snow","load"}` (ties: first of wind, rain, snow; `"load"` only when a load rule raised the level).
- `summarize(checkpoints: list[dict]) -> dict` — reads `level`, `segment_miles`; returns `no_travel_miles`, `severe_miles`, `high_miles` (1 decimal), `avg_risk` (mileage-weighted, 2 decimals; 0 if no miles).
- `rank_routes(routes: list[dict]) -> list[dict]` — each route has `summary` and `duration_s`; returns new list sorted by `(no_travel_miles > 0, severe_miles, high_miles, avg_risk, duration_s)`, sets `rank` (1-based) and `recommended` (rank 1 only).

Settings: no `DATABASES` engine needed (`DATABASES = {}`), `CACHES` locmem, `SECRET_KEY`/`DEBUG`/`ALLOWED_HOSTS` from env via python-dotenv loading `backend/.env`, `INSTALLED_APPS = ["routing"]`, no middleware except `CommonMiddleware`.

- [ ] **Step 1: Write failing tests** — parametrized boundary tables:
  - wind: 0→0, 24.9→0, 25→1, 34.9→1, 35→2, 44.9→2, 45→3, 54.9→3, 55→4
  - rain: 0.09→0, 0.10→1, 0.24→1, 0.25→2, 0.49→2, 0.50→3, 1.00→3, 1.01→4
  - snow: 0.49→0, 0.5→1, 1.0→2, 1.99→2, 2.0→3, 3.0→3, 3.01→4
  - `classify(10, 0.3, 0, 0) == (2, "rain")`; `classify(40, 0, 0, 40000) == (2, "wind")`; `classify(40, 0, 0, 40001) == (3, "load")`; `classify(45, 0, 0, 30000) == (3, "wind")`; `classify(45, 0, 0, 30001) == (4, "load")`; `classify(55, 0, 0, 0) == (4, "wind")`; `classify(36, 0, 2.5, 50000) == (3, "snow")` (load rule doesn't lower or relabel an equal level)
  - `summarize` on `[{level:3,segment_miles:10},{level:2,segment_miles:20},{level:0,segment_miles:30}]` → severe 10, high 20, avg_risk round((30+40)/60,2)=1.17
  - `rank_routes`: route with 1 mi No Travel ranks last even with 0 severe; severe beats high; tie on all risk → shorter duration wins; exactly one `recommended`.
- [ ] **Step 2:** `cd backend && python -m venv .venv && .venv/Scripts/pip install -r requirements.txt && .venv/Scripts/pytest` → FAIL (import error)
- [ ] **Step 3:** Implement `risk.py` (use `bisect` over threshold lists; rain/snow No Travel is strictly `>`).
- [ ] **Step 4:** `.venv/Scripts/pytest -q` → all pass.
- [ ] **Step 5:** Commit `feat(backend): scaffold Django and risk classification`.

### Task 2: Checkpoint sampling along a route

**Files:** Create `backend/routing/geo.py`; Test `backend/routing/tests/test_geo.py`

**Interfaces — Produces (`routing/geo.py`):**
- `haversine_miles(a: tuple[float, float], b: tuple[float, float]) -> float` — points are `(lat, lon)`.
- `sample_checkpoints(points: list[tuple[float, float]], times_s: list[float], interval_miles: float) -> list[dict]` — `points` and `times_s` same length (cumulative seconds from departure). Returns dicts `{lat, lon, mile, eta_offset_s, segment_miles}` at mile 0, k·interval, …, and the final point (no duplicate if the last multiple equals the end). Position and time linearly interpolated inside the polyline segment. `segment_miles` = half the gap to the previous checkpoint + half the gap to the next (endpoints get one half); they sum to total length. `mile` rounded to 1 decimal.

- [ ] **Step 1: Failing tests:** straight line along the equator ~100 mi with times 0..6000 s, interval 25 → 5 checkpoints at miles 0,25,50,75,100 (±0.1), eta_offset of mile 50 ≈ 3000 s, segment miles 12.5/25/25/25/12.5; route of 7 mi with interval 10 → 2 checkpoints (start, end) with segment 3.5 each; sum of `segment_miles` == total length (abs 0.01) for an irregular 3-segment polyline; `haversine_miles((0,0),(0,1))` ≈ 69.09 (±0.1).
- [ ] **Step 2:** run → FAIL. **Step 3:** implement (single walk accumulating distance). **Step 4:** run → PASS.
- [ ] **Step 5:** Commit `feat(backend): sample checkpoints along route polyline`.

### Task 3: TomTom + Open-Meteo clients

**Files:** Create `backend/routing/tomtom.py`, `backend/routing/weather.py`; Test `backend/routing/tests/test_clients.py` (monkeypatch `requests.get`, no network).

**Interfaces — Produces:**
- `class UpstreamError(Exception)` in `routing/tomtom.py` (weather imports it). Raised on timeout, connection error, non-2xx; message names the service.
- `geocode(query: str) -> dict` → `{lat, lon, label}` via `GET https://api.tomtom.com/search/2/search/{quote(query)}.json?key=..&limit=1`; label = `address.freeformAddress`. No result → `ValueError(f"Location not found: {query}")`. Cached 1 day (`django.core.cache`, key `geo:` + lowercased query).
- `truck_routes(origin: dict, dest: dict, depart: datetime, load_lb: float) -> list[dict]` → each `{points: [(lat, lon)], times_s: [float], distance_m: float, duration_s: float}`. `GET https://api.tomtom.com/routing/1/calculateRoute/{lat},{lon}:{lat},{lon}/json` with `key`, `travelMode=truck`, `vehicleCommercial=true`, `vehicleWeight=round((load_lb + 35000) * 0.45359237)`, `maxAlternatives=2`, `departAt=<UTC ISO no microseconds>`, `routeRepresentation=polyline`, `extendedRouteRepresentation=travelTime` (send the param twice: `distance` and `travelTime`), `timeout=20`. Points from `routes[].legs[].points[]` (`latitude`,`longitude`); `times_s` built from `routes[].progress[]` entries `{pointIndex, travelTimeInSeconds}`, linearly interpolated by index for points between entries (first point 0). Distance/duration from `summary.lengthInMeters` / `summary.travelTimeInSeconds`. Key from `os.environ["TOMTOM_API_KEY"]`; missing → `UpstreamError("TOMTOM_API_KEY is not set")`.
- In `routing/weather.py`: `fetch_hourly(coords: list[tuple[float, float]], start: datetime, hours: int) -> list[dict]` → per coord `{"wind": [..], "rain": [..], "snow": [..]}` lists of length `hours`, index 0 = `start` floored to the hour (UTC). `GET https://api.open-meteo.com/v1/forecast` with comma-joined `latitude`/`longitude` (4 decimals), `hourly=wind_speed_10m,rain,snowfall`, `wind_speed_unit=mph`, `precipitation_unit=inch`, `timezone=GMT`, `start_hour`/`end_hour` (`YYYY-MM-DDTHH:00`), timeout 20. Batches of 100 coords (shortcut comment), batches fetched in parallel with `ThreadPoolExecutor(max_workers=4)`; single-location responses are an object, multi are a list — normalize. `None` values → 0.0. Each batch cached 30 min keyed by its coords+start+hours.
- `value_at(series: dict, start: datetime, when: datetime) -> tuple[float, float, float]` → (wind, rain, snow) at nearest hour index, clamped to range.

- [ ] **Step 1: Failing tests:** geocode parses a fake TomTom search payload and raises `ValueError` on empty `results`; `truck_routes` builds correct `vehicleWeight` (42000 lb → 34927) and `maxAlternatives=2` in the request params, and interpolates `times_s` from a progress array `[{pointIndex:0,travelTimeInSeconds:0},{pointIndex:4,travelTimeInSeconds:400}]` over 5 points → `[0,100,200,300,400]`; `fetch_hourly` with 150 coords makes 2 calls and handles both object and list responses; `requests.Timeout` → `UpstreamError`; `value_at` rounds 14:29 → index 0 and 14:31 → index 1 for start 14:00.
- [ ] **Step 2:** run → FAIL. **Step 3:** implement. **Step 4:** run → PASS (whole suite).
- [ ] **Step 5:** Commit `feat(backend): TomTom routing/geocoding and Open-Meteo clients`.

### Task 4: Heatmap grid + `/api/routes` view

**Files:** Create `backend/routing/heatmap.py`, `backend/routing/views.py`; Modify `backend/config/urls.py` (`path("api/routes", views.routes)`, plus `path("api/health", ...)` returning `{"ok": true}` for Render health checks); Test `backend/routing/tests/test_heatmap.py`, `backend/routing/tests/test_view.py`.

**Interfaces:**
- Consumes: Task 1 `classify`, `summarize`, `rank_routes`, `LEVEL_NAMES`; Task 2 `sample_checkpoints`, `haversine_miles`; Task 3 `geocode`, `truck_routes`, `fetch_hourly`, `value_at`, `UpstreamError`.
- Produces: `risk_score(wind: float, rain: float, snow: float, load_lb: float) -> float` in `heatmap.py` — continuous 0–4: for each variable, level + fraction of the way through its band (wind band 25-35 → 30 is 1.5; Low band starts at 0; No Travel = 4.0 cap), max of the three, then `max(score, level from classify)` so load rules apply; 2 decimals. `corridor_cells(routes_points: list[list[tuple]], max_cells: int = 300, radius_miles: float = 30) -> list[tuple[float, float]]` — grid over bbox padded 0.3°, step chosen so the full grid ≤ ~900 cells, keep cells within `radius_miles` of any route point (route points subsampled ~every 5 mi), then if more than `max_cells` take every n-th. `routes(request)` view.
- View flow: parse JSON → validate (strings non-empty; `load_lb` number 0 < x ≤ 100000; `interval_miles` in {10,25,50}; `departure` ISO parse incl. `Z`, within [now−15 min, now+7 days]) → geocode both (same coords within 0.01° → 400 "Origin and destination are the same place") → `truck_routes` → per route `sample_checkpoints` → one `fetch_hourly` call for all checkpoints (start = departure, hours = ceil(max duration/3600)+2) and one for heatmap cells (49 hours) → classify → summarize → rank → JSON per the contract. Geometry as `[lon, lat]` with 5 decimals. `notes` gets `"TomTom returned N route(s)."` when N < 3. `@csrf_exempt`, `@require_POST`. `ValueError` → 400, `UpstreamError` → 502.

- [ ] **Step 1: Failing tests:** `risk_score(30,0,0,0) == 1.5`, `risk_score(60,0,0,0) == 4.0`, `risk_score(40,0,0,40001) >= 3`; `corridor_cells` for a straight route returns cells all within radius and ≤ max_cells. View (monkeypatch `routing.views.geocode/truck_routes/fetch_hourly` with fakes; 2 fake routes): 200 with 2 routes, exactly one `recommended`, `notes` mentions 2 routes, heatmap hours length 49 and each cell `s` length 49; 400 cases: past departure, departure +8 days, `load_lb: "abc"`, `interval_miles: 15`, same origin/destination, geocode `ValueError`; 502 when `truck_routes` raises `UpstreamError`; GET → 405.
- [ ] **Step 2:** run → FAIL. **Step 3:** implement. **Step 4:** run → PASS.
- [ ] **Step 5:** Commit `feat(backend): routes endpoint with ranking and corridor heatmap`.

### Task 5: Frontend scaffold, form, route summaries

**Files:** Create `frontend/` via Vite React JS template trimmed to: `package.json`, `vite.config.js` (dev proxy `/api` → `http://127.0.0.1:8000`), `index.html`, `src/main.jsx`, `src/App.jsx`, `src/api.js`, `src/risk.js`, `src/components/TripForm.jsx`, `src/components/RouteList.jsx`, `src/styles.css`.

**Interfaces — Produces:**
- `api.js`: `fetchRoutes(payload) -> Promise<Response JSON>`; throws `Error(body.error || "Request failed (status)")`.
- `risk.js`: `RISK_COLORS = ["#2f9e44", "#f2c12e", "#f08c00", "#e03131", "#7b2cbf"]` (Low→No Travel), `RISK_NAMES`, `formatDuration(s)` → `"12 h 47 min"`, `formatTime(iso)` → local `"Sat 14:00"`.
- `App.jsx` state: `result`, `selectedRouteId`, `hour` (0–48), `loading`, `error`. Layout: left panel (form, then route cards), map fills the rest (Task 6 mounts `MapView` and `HourSlider` here; leave a placeholder `<div className="map" />`).
- `TripForm`: origin, destination, departure (`datetime-local`, default next full hour, converted with `new Date(v).toISOString()`), load (lb, default 40000), interval segmented control 10/25/50 (default 25). Submit disabled while loading; button shows a spinner/“Planning routes…”. Errors render inline above the button (role="alert"); form values persist.
- `RouteList`: a card per route in rank order: “Recommended” badge on rank 1, distance (mi), duration, arrival, severe/high/no-travel miles, avg risk, a thin stacked bar of miles per level using `RISK_COLORS`. Click selects the route (`selectedRouteId`); `notes` shown above the cards.

- [ ] **Step 1:** scaffold and `npm install` (deps per Global Constraints only).
- [ ] **Step 2:** implement the files above.
- [ ] **Step 3:** `npm run build` → succeeds with no errors.
- [ ] **Step 4:** Commit `feat(frontend): trip form and route summaries`.

### Task 6: Map, checkpoints, heatmap slider

**Files:** Create `frontend/src/components/MapView.jsx`, `frontend/src/components/HourSlider.jsx`, `frontend/src/components/Legend.jsx`; Modify `src/App.jsx`, `src/styles.css`.

**Interfaces:**
- Consumes: `result` (contract), `selectedRouteId`, `onSelectRoute(id)`, `hour`; `RISK_COLORS`, `formatTime`.
- `MapView({result, selectedRouteId, onSelectRoute, hour})`: raw `maplibre-gl` in a ref (create once; `import "maplibre-gl/dist/maplibre-gl.css"`), style `https://tiles.openfreemap.org/styles/positron`. Sources set/updated with `source.setData` when `result` changes (no layer re-creation): `routes` (LineStrings with `id`, `rank`), `checkpoints` (Points with route id, level, eta, values, reason), `heat` (Points with properties `h0`…`h48` from `cells[].s`). Layers, bottom→top: heatmap (`heatmap-weight` = `["/", ["get", "h"+hour], 4]`, color ramp transparent→`RISK_COLORS`, radius zoom-interpolated 20→60, opacity 0.6), unselected routes (grey, width 4), selected route (dark blue `#1c3d5a`, width 6, via filter), checkpoints circle (color by level via `match`, radius 5; non-selected routes' checkpoints opacity 0.35). On `hour` change only `map.setPaintProperty("heat", "heatmap-weight", ...)`. Click on a route line → `onSelectRoute`; click on a checkpoint → `maplibregl.Popup` with mile, ETA, wind/rain/snow, level name + reason. Cursor pointer on hover. `fitBounds` to all routes on new result (padding, `duration: 600`).
- `HourSlider({departure, value, onChange})`: `<input type="range" min=0 max=48 step=1>` with label `+{h} h · {formatTime(departure + h)}`; keyboard accessible; floats over the map bottom.
- `Legend`: 5 swatches + names, also explains the heatmap is a continuous risk score.
- Motion (emil-design-eng): buttons `:active { transform: scale(0.97) }` 160ms; route cards fade/translate in with 40ms stagger only when a new result arrives; panel transitions ≤250ms with `cubic-bezier(0.23,1,0.32,1)`; no animation on slider drag; respect `prefers-reduced-motion`.

- [ ] **Step 1:** implement components and wire them in `App.jsx`.
- [ ] **Step 2:** `npm run build` → succeeds.
- [ ] **Step 3:** run backend + `npm run dev` and with a fake payload (temporarily `?mock` not committed) or a real key: the slider moves the heatmap with no network requests in DevTools.
- [ ] **Step 4:** Commit `feat(frontend): map with routes, checkpoints and heatmap slider`.

### Task 7: Docs and deploy config

**Files:** Create `README.md`, `render.yaml` (web service, `rootDir: backend`, build `pip install -r requirements.txt`, start `gunicorn config.wsgi`, env `TOMTOM_API_KEY` sync:false, `DJANGO_SECRET_KEY` generateValue, `DJANGO_DEBUG=0`, `ALLOWED_HOSTS`, healthCheckPath `/api/health`), `frontend/vercel.json` (rewrite `/api/(.*)` → `https://<render-service>.onrender.com/api/$1`), `docs/loom-outline.md`.

- [ ] **Step 1:** README: what it does, screenshot placeholder, local setup (backend venv + `.env`, `npm run dev`), API choices and why (table from the spec), risk/edge decisions verbatim from the spec's Decisions, architecture (one request → one payload; slider is client-only), tests command, deploy steps, limitations and "what I'd do with more time" (Redis cache, route-segment coloring, gusts as separate factor, server-side forecast prefetch, e2e tests).
- [ ] **Step 2:** Loom outline: 5–8 min script (problem → demo → logic walk-through in `risk.py` → heatmap perf → trade-offs).
- [ ] **Step 3:** Commit `docs: README, deploy config, Loom outline`.
