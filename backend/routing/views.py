import json
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from math import ceil, isfinite

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .geo import sample_checkpoints, thin
from .heatmap import corridor_cells, risk_score
from .risk import LEVEL_NAMES, classify, rank_routes, summarize
from .tomtom import UpstreamError, geocode, truck_routes
from .weather import value_at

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


def _body(request):
    try:
        return json.loads(request.body)
    except ValueError:
        raise ValueError("Request body must be valid JSON")


@csrf_exempt
@require_POST
def routes(request):
    try:
        origin_q, dest_q, dep, load, interval = _parse(_body(request))
        with ThreadPoolExecutor(max_workers=2) as ex:
            fo, fd = ex.submit(geocode, origin_q), ex.submit(geocode, dest_q)
            origin, dest = fo.result(), fd.result()
        if abs(origin["lat"] - dest["lat"]) < 0.01 and abs(origin["lon"] - dest["lon"]) < 0.01:
            raise ValueError("Origin and destination are the same place")
        found = truck_routes(origin, dest, dep, load)
        for i, r in enumerate(found):
            r["id"] = i
            r["checkpoints"] = sample_checkpoints(r["points"], r["times_s"], interval)

        # Snap to 0.1deg (~forecast grid): the browser fetches one weather point per unique cell
        uniq = {}
        out = []
        for r in found:
            cps = []
            for c in r["checkpoints"]:
                wx = uniq.setdefault((round(c["lat"], 1), round(c["lon"], 1)), len(uniq))
                cps.append({
                    "lat": round(c["lat"], 5), "lon": round(c["lon"], 5), "mile": c["mile"],
                    "eta": _iso(dep + timedelta(seconds=c["eta_offset_s"])),
                    "segment_miles": round(c["segment_miles"], 1), "wx": wx,
                })
            out.append({
                "id": r["id"], "distance_miles": round(r["distance_m"] / 1609.344, 1),
                "duration_s": round(r["duration_s"]), "arrival": _iso(dep + timedelta(seconds=r["duration_s"])),
                "geometry": [[round(lon, 5), round(lat, 5)] for lat, lon in thin(r["points"])],
                "checkpoints": cps,
            })

        base = dep.replace(minute=0, second=0)
        notes = [f"TomTom returned {len(found)} route" + ("" if len(found) == 1 else "s") + "."] if len(found) < 3 else []
        return JsonResponse({
            "origin": origin, "destination": dest, "departure": _iso(dep), "notes": notes, "load_lb": load,
            "routes": out,
            "weather_request": {
                "start": _iso(base), "checkpoint_hours": ceil(max(r["duration_s"] for r in found) / 3600) + 2,
                "checkpoint_points": [list(k) for k in uniq],
                "heat_hours": HEATMAP_HOURS,
                "heat_points": [list(c) for c in corridor_cells([r["points"] for r in found], max_cells=150)],
            },
        })
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)
    except UpstreamError as e:
        return JsonResponse({"error": str(e)}, status=502)


# --- phase 2: the browser sends back the weather it fetched; nothing in it is trusted ---
MAX_ROUTES, MAX_CHECKPOINTS, MAX_HOURS, MAX_HEAT_POINTS = 5, 2000, 400, 150
CAPS = {"wind": 300, "rain": 50, "snow": 50}


def _num(v, what, hi=None, lo=0):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) or v < lo or (hi is not None and v > hi):
        raise ValueError(f"'{what}' is not a valid number")
    return v


def _list(v, what, n=None, max_n=None):
    if not isinstance(v, list) or (n is not None and len(v) != n) or (max_n is not None and len(v) > max_n):
        raise ValueError(f"'{what}' is invalid")
    return v


def _obj(v, what):
    if not isinstance(v, dict):
        raise ValueError(f"'{what}' must be an object")
    return v


def _points(v, what, max_n):
    pts = _list(v, what, max_n=max_n)
    return [(_num(_list(p, what, 2)[0], what, 90, -90), _num(p[1], what, 180, -180)) for p in pts]


def _series(items, n, hours, what):
    _list(items, what, n)
    for s in items:
        _obj(s, what)
        for k, cap in CAPS.items():
            for x in _list(s.get(k), f"{what}.{k}", hours):
                _num(x, f"{what}.{k}", cap)
    return items


def _time(v, what):
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"'{what}' must be an ISO 8601 timestamp")
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def _hours(v, what):
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= MAX_HOURS:
        raise ValueError(f"'{what}' must be an integer between 1 and {MAX_HOURS}")
    return v


@csrf_exempt
@require_POST
def assess(request):
    try:
        body = _obj(_body(request), "body")
        load = _num(body.get("load_lb"), "load_lb", 100000)
        if not load:
            raise ValueError("'load_lb' must be a number between 0 and 100000")
        wr = _obj(body.get("weather_request"), "weather_request")
        start = _time(wr.get("start"), "start").replace(minute=0, second=0, microsecond=0)
        ch, hh = _hours(wr.get("checkpoint_hours"), "checkpoint_hours"), _hours(wr.get("heat_hours"), "heat_hours")
        cpts = _points(wr.get("checkpoint_points"), "checkpoint_points", MAX_CHECKPOINTS)
        hpts = _points(wr.get("heat_points"), "heat_points", MAX_HEAT_POINTS)
        cw = _series(body.get("checkpoint_weather"), len(cpts), ch, "checkpoint_weather")
        hw = _series(body.get("heat_weather"), len(hpts), hh, "heat_weather")
        rts = _list(body.get("routes"), "routes", max_n=MAX_ROUTES)
        if not rts or sum(len(_list(_obj(r, "route").get("checkpoints"), "checkpoints")) for r in rts) > MAX_CHECKPOINTS:
            raise ValueError("'routes' must hold 1-5 routes and at most 2000 checkpoints")

        out = []
        for r in rts:
            cps = []
            for c in r["checkpoints"]:
                _obj(c, "checkpoint")
                wx = c.get("wx")
                if isinstance(wx, bool) or not isinstance(wx, int) or not 0 <= wx < len(cpts):
                    raise ValueError("'wx' is out of range")
                eta = _time(c.get("eta"), "eta")
                wind, rain, snow = value_at(cw[wx], start, eta)
                level, reason = classify(wind, rain, snow, load)
                cps.append({
                    "lat": round(_num(c.get("lat"), "lat", 90, -90), 5), "lon": round(_num(c.get("lon"), "lon", 180, -180), 5),
                    "mile": _num(c.get("mile"), "mile"), "eta": _iso(eta), "segment_miles": round(_num(c.get("segment_miles"), "segment_miles"), 1),
                    "wx": wx, "wind_mph": round(wind, 1), "rain_in": round(rain, 2), "snow_in": round(snow, 2),
                    "level": level, "level_name": LEVEL_NAMES[level], "reason": reason,
                })
            rid = r.get("id")
            if isinstance(rid, bool) or not isinstance(rid, int):
                raise ValueError("route 'id' must be an integer")
            out.append({"id": rid, "duration_s": _num(r.get("duration_s"), "duration_s"),
                        "summary": summarize(cps), "checkpoints": cps})
        return JsonResponse({
            "routes": rank_routes(out),
            "heatmap": {
                "hours": [_iso(start + timedelta(hours=h)) for h in range(hh)],
                "cells": [{"lat": lat, "lon": lon,
                           "s": [risk_score(w, r, s, load) for w, r, s in zip(g["wind"], g["rain"], g["snow"])]}
                          for (lat, lon), g in zip(hpts, hw)],
            },
        })
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)
