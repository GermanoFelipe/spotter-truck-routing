# Loom outline (6-8 min)

| Time | Section | Say / show |
|---|---|---|
| 0:00-0:45 | Problem | Driver needs the safest route given weather, load, time. Three truck routes, weather at the truck's ETA at each checkpoint, one recommendation. |
| 0:45-2:00 | Demo | Enter Dallas to Denver, 42,000 lb, a departure in the next days, 25 mi checkpoints. Submit. |
| 2:00-2:45 | Routes and recommendation | Compare the route cards (time, miles at High/Severe, avg risk). Show the "why recommended" reason. |
| 2:45-3:15 | Checkpoint popup | Click a checkpoint: ETA, wind/rain/snow, level, reason (e.g. load rule). |
| 3:15-3:45 | Slider | Drag 0-48 h. Heatmap changes with no network (DevTools Network tab empty). Blurred circles colored by risk score, not density. |
| 3:45-5:15 | Logic in `risk.py` | Walk edges: `bisect_right` makes boundaries resolve upward; No Travel strictly above its cap; load rules only raise the level; `classify` tie goes to the first reason. `summarize` mileage-weighted; `rank_routes` key order. Mention mileage ownership in `geo.py`. |
| 5:15-6:15 | Architecture | One POST returns one payload; slider is client-only via `setPaintProperty` (49 changes ~60 ms); 0.1 degree dedup and 200-cell cap for Open-Meteo; 30 min locmem cache. |
| 6:15-7:00 | API trade-offs | Why not ORS (alternatives only up to 100 km), not OSRM (car only, no commercial use). TomTom: truck mode, vehicle weight, per-point travel time. Weight = load + 35,000 lb. |
| 7:00-7:30 | Tests | `python -m pytest`: risk edges, geo ownership, heatmap, view validation, API clients. |
| 7:30-8:00 | Next | Redis, route-segment coloring, gusts, server-side prefetch, e2e tests. |
