import json
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from math import ceil

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .geo import sample_checkpoints, thin
from .heatmap import corridor_cells, risk_score
from .risk import LEVEL_NAMES, classify, rank_routes, summarize
from .tomtom import UpstreamError, geocode, truck_routes
from .weather import fetch_hourly, value_at

HEATMAP_HOURS = 49


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(body):
    if not isinstance(body, dict):
        raise ValueError("Request body must be a JSON object")
    names = {}
    for k in ("origin", "destination"):
        v = body.get(k)
        if not isinstance(v, str) or not v.strip():
            raise ValueError(f"'{k}' is required")
        names[k] = v.strip()
    load = body.get("load_lb")
    if isinstance(load, bool) or not isinstance(load, (int, float)) or not 0 < load <= 100000:
        raise ValueError("'load_lb' must be a number between 0 and 100000")
    interval = body.get("interval_miles")
    if interval not in (10, 25, 50) or isinstance(interval, bool):
        raise ValueError("'interval_miles' must be 10, 25 or 50")
    try:
        dep = datetime.fromisoformat(str(body.get("departure")).replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("'departure' must be an ISO 8601 timestamp")
    dep = (dep if dep.tzinfo else dep.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
    now = datetime.now(timezone.utc)
    if not now - timedelta(minutes=15) <= dep <= now + timedelta(days=7):
        raise ValueError("'departure' must be within the next 7 days")
    return names["origin"], names["destination"], dep, load, interval


@csrf_exempt
@require_POST
def routes(request):
    try:
        try:
            body = json.loads(request.body)
        except ValueError:
            raise ValueError("Request body must be valid JSON")
        origin_q, dest_q, dep, load, interval = _parse(body)
        with ThreadPoolExecutor(max_workers=2) as ex:
            fo, fd = ex.submit(geocode, origin_q), ex.submit(geocode, dest_q)
            origin, dest = fo.result(), fd.result()
        if abs(origin["lat"] - dest["lat"]) < 0.01 and abs(origin["lon"] - dest["lon"]) < 0.01:
            raise ValueError("Origin and destination are the same place")
        found = truck_routes(origin, dest, dep, load)
        for i, r in enumerate(found):
            r["id"] = i
            r["checkpoints"] = sample_checkpoints(r["points"], r["times_s"], interval)

        flat = [c for r in found for c in r["checkpoints"]]
        hours = ceil(max(r["duration_s"] for r in found) / 3600) + 2
        # Snap to 0.1deg (~forecast grid) so Open-Meteo bills one call per unique cell, not per checkpoint
        keys = [(round(c["lat"], 1), round(c["lon"], 1)) for c in flat]
        uniq = list(dict.fromkeys(keys))
        cells = corridor_cells([r["points"] for r in found], max_cells=150)
        with ThreadPoolExecutor(max_workers=2) as ex:
            fu, fg = ex.submit(fetch_hourly, uniq, dep, hours), ex.submit(fetch_hourly, cells, dep, HEATMAP_HOURS)
            by_key, grid = dict(zip(uniq, fu.result())), fg.result()
        it = iter([by_key[k] for k in keys])
        out = []
        for r in found:
            cps = []
            for c in r["checkpoints"]:
                eta = dep + timedelta(seconds=c["eta_offset_s"])
                wind, rain, snow = value_at(next(it), dep, eta)
                level, reason = classify(wind, rain, snow, load)
                cps.append({
                    "lat": round(c["lat"], 5), "lon": round(c["lon"], 5), "mile": c["mile"], "eta": _iso(eta),
                    "segment_miles": round(c["segment_miles"], 1),
                    "wind_mph": round(wind, 1), "rain_in": round(rain, 2), "snow_in": round(snow, 2),
                    "level": level, "level_name": LEVEL_NAMES[level], "reason": reason,
                })
            out.append({
                "id": r["id"], "distance_miles": round(r["distance_m"] / 1609.344, 1),
                "duration_s": round(r["duration_s"]), "arrival": _iso(dep + timedelta(seconds=r["duration_s"])),
                "geometry": [[round(lon, 5), round(lat, 5)] for lat, lon in thin(r["points"])],
                "summary": summarize(cps), "checkpoints": cps,
            })

        base = dep.replace(minute=0, second=0)
        notes = [f"TomTom returned {len(found)} route" + ("" if len(found) == 1 else "s") + "."] if len(found) < 3 else []
        return JsonResponse({
            "origin": origin, "destination": dest, "departure": _iso(dep),
            "routes": rank_routes(out), "notes": notes,
            "heatmap": {
                "hours": [_iso(base + timedelta(hours=h)) for h in range(HEATMAP_HOURS)],
                "cells": [{"lat": lat, "lon": lon,
                           "s": [risk_score(w, r, s, load) for w, r, s in zip(g["wind"], g["rain"], g["snow"])]}
                          for (lat, lon), g in zip(cells, grid)],
            },
        })
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)
    except UpstreamError as e:
        return JsonResponse({"error": str(e)}, status=502)
