# Weather-Aware Truck Routing

Spotter AI Full Stack Developer take-home. Enter an origin, destination, departure time and load weight. The app fetches up to three truck routes, checks the forecast at each checkpoint at the truck's ETA, scores the risk, and recommends the safest route. A risk heatmap along the corridor has a 0-48 h slider.

- Hosted app: `TODO: <vercel url>` (Render free instances sleep after inactivity; the first request can take ~30-50 s)
- Loom walkthrough: `TODO: <loom url>` (outline in [docs/loom-outline.md](docs/loom-outline.md))
- Author: Felipe Germano

![Screenshot](docs/screenshot.png) <!-- TODO: add docs/screenshot.png -->

## How this was built

Built with AI assistance (Claude) and reviewed by the author.

## Stack

React + Vite + MapLibre GL JS (OpenFreeMap tiles) on the front; Django (no database) on the back. External APIs: TomTom (routing, geocoding; server-side), Open-Meteo (weather; fetched by the browser).

## Local setup

Backend (Windows PowerShell; on macOS/Linux use `source .venv/bin/activate` and `cp`):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # then set TOMTOM_API_KEY in .env
python manage.py runserver
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Vite proxies `/api` to http://127.0.0.1:8000.

**TomTom key:** create a free account at https://my.tomtom.com, open "API & SDK Keys". No credit card. Free tier: 20K routing and 2.5K search requests per month.

**Tests:** `cd backend; python -m pytest`

## API choices

| Need | Choice | Why |
|---|---|---|
| Routing | TomTom Routing v1 | `travelMode=truck` + `vehicleWeight`; `maxAlternatives` up to 5 with no distance cap; `extendedRouteRepresentation=travelTime` gives cumulative time per polyline point (exact ETAs); free tier without a card |
| Routing (rejected) | OpenRouteService `driving-hgv` | Hosted API only returns alternative routes for trips of 100 km or less |
| Routing (rejected) | OSRM public demo | Car profile only, alternatives not guaranteed, 1 req/s, no commercial use |
| Geocoding | TomTom fuzzy search | Same key |
| Weather | Open-Meteo forecast | No key, hourly, mph and inches, many coordinates per call |
| Map | MapLibre GL JS + OpenFreeMap | No key |

## Risk and edge decisions

- **Inputs:** wind = hourly `wind_speed_10m` (sustained, mph). Rain = hourly `rain` (in over the preceding hour, about in/hr). Snow = hourly `snowfall` (same). Forecast hour = nearest hour to the ETA (UTC). Gusts are not used.
- **Overlapping edges resolve upward.** Wind thresholds 25/35/45/55 (55 or more is No Travel). Rain: 0.10 Moderate, 0.25 High, 0.50 Severe, 1.00 Severe, above 1.00 No Travel. Snow: 0.5 Moderate, 1.0 High, 2.0 Severe, 3.0 Severe, above 3.0 No Travel.
- **Checkpoint level** = max(wind, rain, snow). Load rules can only raise it: wind >= 55 is No Travel; wind >= 45 and load > 30,000 lb is No Travel; wind >= 35 and load > 40,000 lb is at least Severe. A `reason` (wind / rain / snow / load) is returned for display.
- **Mileage ownership:** each checkpoint owns the miles from half-way back to the previous checkpoint to half-way to the next one (start and end get half segments), so segment miles sum to the route length.
- **Average risk** = mileage-weighted mean of levels 0-4.
- **Ranking key** = (has No Travel miles, Severe miles, High miles, avg risk, duration). No Travel ranks below everything; otherwise the spec order. First is recommended.
- **Truck weight sent to TomTom** = load + 35,000 lb (assumed empty tractor-trailer), converted to kg. Risk rules use load weight only.
- **Departure** must be between now - 15 min and now + 7 days (forecast horizon). The API uses UTC; the browser formats in local time.

## Architecture

```
1. POST /api/routes  ->  geocode -> TomTom routes -> checkpoints (+ corridor grid)
                     <-  routes, checkpoints (with a `wx` index), weather_request (points + hours)
2. Browser           ->  Open-Meteo (batches of <=100 points, <=4 concurrent)
3. POST /api/assess  ->  routes + the fetched weather -> risk -> rank -> 49 hourly heatmap scores per cell
                     <-  ranked routes, checkpoint levels, summaries, heatmap
```

Why two phases: Render's free instances share outbound IPs, and Open-Meteo's free quota is per IP, so server-side weather calls were answered with HTTP 429. The browser fetches Open-Meteo with the user's own IP instead. Django still owns all the logic (ETAs, classification, ranking, heatmap scores); the browser only moves weather data. Because `/api/assess` receives client-supplied data, it trusts none of it: it checks load, route and checkpoint counts, `wx` indexes, weather list lengths, series length against the requested hours, that every number is finite and within a sane cap, and that ETAs parse; anything else is a 400.

The slider is client-only: it calls MapLibre `setPaintProperty` to switch which hour's score the layer reads. No network, no data upload (measured: 49 hour changes in about 60 ms).

Heatmap details:

- Backend builds a grid over the routes' bounding box, keeps cells within ~30 mi of any route (cells square on the ground; the grid coarsens evenly to stay at or under 150 cells), and sends a continuous risk score 0-4 per cell per hour.
- It is drawn as blurred circles colored by the per-cell score, not a density heatmap, because density would make overlapping cells look riskier than they are.
- Vite excludes `maplibre-gl` from dependency prebundling because its v6 worker is loaded relative to its own module.

Weather API usage and caching:

- Checkpoint weather points are deduplicated on a 0.1 degree grid (~7 mi) and the heatmap is capped at 150 cells, which keeps the browser's Open-Meteo calls few.
- Caching (Django in-process locmem): geocoding 24 h and TomTom routes 10 min. There is no server-side weather cache.
- Geocoding runs concurrently. Route geometry is thinned to one point per ~0.2 mi for the response (checkpoints use the full polyline): ~175 KB per search instead of ~550 KB.

## Deploy

1. **Render (backend):** New > Blueprint, point at this repo; `render.yaml` sets root `backend/`, `gunicorn config.wsgi`, health check `/api/health`. In the dashboard set `TOMTOM_API_KEY` (the Render hostname is allowed automatically via `RENDER_EXTERNAL_HOSTNAME`).
2. **Vercel (frontend):** import the repo, root directory `frontend/`, framework Vite. First edit the rewrite destination in `frontend/vercel.json` to your Render URL. Requests go to `/api/*` on the same origin, so no CORS config.

Secrets live only in environment variables.

## Limitations and next steps

- Locmem cache is per process; use Redis if scaled.
- Routes are not colored by segment risk; only checkpoints are.
- Gusts as a separate risk factor (wind uses sustained speed).
- End-to-end tests (current tests are backend unit/view tests).
- Departure limited to 7 days; weather at ETA uses the nearest forecast hour.
