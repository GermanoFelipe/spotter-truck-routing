# Weather-Aware Truck Routing — Design

## Intent
Spotter AI take-home (Full Stack Developer). A React + Django app that helps a truck driver pick the safest route given weather, load weight and travel time. Graded 40% logic, 40% UI/map/heatmap smoothness, 15% code quality, 5% docs. "Prioritize correctness and clarity over extra features." Budget ≤16 h.

## Goals
- User enters origin, destination, departure date/time, load weight (lb), checkpoint interval (10/25/50 mi).
- 3 truck route options from a routing API.
- Weather at each checkpoint at the truck's ETA there; risk per the spec tables + load rules.
- Recommend best route: fewest Severe miles → fewest High miles → lowest avg risk → shortest time.
- Map with all routes, checkpoints (risk color, ETA, values), route summaries.
- Risk heatmap along the corridor with a 0–48 h slider that moves without network calls.

## Non-goals
Accounts, saved trips, multi-stop routing, live re-routing, mobile app, i18n.

## Approaches considered (routing)
| Option | Verdict |
|---|---|
| OpenRouteService `driving-hgv` | Rejected: hosted API only gives alternative routes for trips ≤100 km. |
| OSRM public demo | Rejected: car profile only, alternatives not guaranteed, 1 req/s, no commercial use. |
| **TomTom Routing v1 (chosen)** | `travelMode=truck` + `vehicleWeight` (kg), `maxAlternatives` up to 5 with no distance cap, `extendedRouteRepresentation=travelTime` gives cumulative time per polyline point (exact ETAs), fuzzy-search geocoding, free tier without credit card (20K routes / 2.5K searches per month). |

Weather: Open-Meteo forecast API (no key, hourly, `wind_speed_unit=mph`, `precipitation_unit=inch` → rain and snowfall in inches, many coordinates per call).
Map: MapLibre GL JS with OpenFreeMap tiles (no key).

## Decisions
- **Wind** = hourly `wind_speed_10m` (sustained). **Rain** = hourly `rain` (in, preceding hour ≈ in/hr). **Snow** = hourly `snowfall` (in, preceding hour ≈ in/hr). Forecast hour = nearest hour to the ETA (UTC).
- **Overlapping edges** resolve upward: wind thresholds 25/35/45/55 (≥55 No Travel). Rain: 0.10→Moderate, 0.25→High, 0.50→Severe, 1.00→Severe, >1.00→No Travel. Snow: 0.5→Moderate, 1.0→High, 2.0→Severe, 3.0→Severe, >3.0→No Travel.
- **Checkpoint level** = max(wind, rain, snow); load rules can only raise it: wind ≥55 → No Travel; wind ≥45 and load >30,000 lb → No Travel; wind ≥35 and load >40,000 lb → at least Severe. A `reason` (wind/rain/snow/load) is returned for display.
- **Mileage ownership**: each checkpoint owns the miles from half-way back to the previous checkpoint to half-way to the next one (start and end get half segments), so segment miles sum to the route length.
- **Average risk** = mileage-weighted mean of levels 0–4.
- **Ranking key** = (has No Travel miles, severe miles, high miles, avg risk, duration). No Travel ranks below everything; spec order otherwise. First = recommended.
- **Truck weight for routing** = load + 35,000 lb (typical empty tractor-trailer), converted to kg. Risk rules use load weight as the spec says.
- **Departure** must be between now − 15 min and now + 7 days (forecast horizon). All times UTC in the API; the browser formats in local time.
- **Heatmap**: backend builds a grid over the routes' bounding box, keeps cells within ~30 mi of any route, fetches 49 hourly values from departure, sends a continuous risk score 0–4 per cell per hour. Frontend renders a MapLibre heatmap layer and the slider only changes which hour property the layer weighs (`setPaintProperty`), so no refetch or data upload.
- **Deploy**: Django on Render (gunicorn), React on Vercel with a rewrite `/api/* → Render`, so no CORS. Secrets only in env vars (`TOMTOM_API_KEY`).
- No database. Django locmem cache for geocoding and weather (shortcut: per-process cache; Redis if scaled).

## Left to the builder
Component styling within the design direction (calm, data-dense, light map), exact grid step, error copy.
