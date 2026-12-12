import hashlib
import os
from urllib.parse import quote

import requests
from django.core.cache import cache

BASE = "https://api.tomtom.com"


class UpstreamError(Exception):
    pass


def get_json(service, url, params):
    try:
        r = requests.get(url, params=params, timeout=20)
        r.raise_for_status()
        return r.json()
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else None
        msg = f"{service} rate limit reached, try again in a minute" if status == 429 else f"{service} request failed (HTTP {status})"
        raise UpstreamError(msg) from e
    except (requests.RequestException, ValueError) as e:
        raise UpstreamError(f"{service} request failed: {e.__class__.__name__}") from e


def _key():
    key = os.environ.get("TOMTOM_API_KEY")
    if not key:
        raise UpstreamError("TOMTOM_API_KEY is not set")
    return key


def geocode(query):
    ck = "geo:" + hashlib.sha1(query.strip().lower().encode()).hexdigest()
    if (hit := cache.get(ck)) is not None:
        return hit
    data = get_json("TomTom", f"{BASE}/search/2/search/{quote(query, safe='')}.json", {"key": _key(), "limit": 1})
    results = data.get("results") or []
    if not results:
        raise ValueError(f"Location not found: {query}")
    try:
        pos = results[0]["position"]
        out = {"lat": pos["lat"], "lon": pos["lon"], "label": results[0]["address"]["freeformAddress"]}
    except (KeyError, TypeError) as e:
        raise UpstreamError("TomTom returned an unexpected geocoding payload") from e
    cache.set(ck, out, 86400)
    return out


def _times(n, progress, duration):
    anchors = {0: 0.0, **{p["pointIndex"]: p["travelTimeInSeconds"] for p in progress}}
    anchors.setdefault(n - 1, duration)
    idx = sorted(anchors)
    out, j = [], 0
    for i in range(n):
        while j < len(idx) - 2 and idx[j + 1] < i:
            j += 1
        a, b = idx[j], idx[min(j + 1, len(idx) - 1)]
        f = min(max((i - a) / (b - a), 0), 1) if b > a else 1
        out.append(anchors[a] + (anchors[b] - anchors[a]) * f)
    return out


def truck_routes(origin, dest, depart, load_lb):
    # TomTom truck routing is the slowest step (~4 s); reruns (e.g. a new interval) reuse it.
    ck = "route:" + hashlib.sha1(repr((origin["lat"], origin["lon"], dest["lat"], dest["lon"], depart.isoformat(), load_lb)).encode()).hexdigest()
    if (hit := cache.get(ck)) is not None:
        return hit
    params = [
        ("key", _key()), ("travelMode", "truck"), ("vehicleCommercial", "true"),
        ("vehicleWeight", round((load_lb + 35000) * 0.45359237)),
        ("maxAlternatives", 2),
        ("departAt", depart.strftime("%Y-%m-%dT%H:%M:%SZ")),
        ("routeRepresentation", "polyline"),
        ("extendedRouteRepresentation", "distance"), ("extendedRouteRepresentation", "travelTime"),
    ]
    loc = f"{origin['lat']},{origin['lon']}:{dest['lat']},{dest['lon']}"
    data = get_json("TomTom", f"{BASE}/routing/1/calculateRoute/{loc}/json", params)
    try:
        out = []
        for r in data["routes"]:
            points = [(p["latitude"], p["longitude"]) for leg in r["legs"] for p in leg["points"]]
            dur = r["summary"]["travelTimeInSeconds"]
            out.append({
                "points": points,
                "times_s": _times(len(points), r.get("progress", []), dur),
                "distance_m": r["summary"]["lengthInMeters"],
                "duration_s": dur,
            })
    except (KeyError, TypeError) as e:
        raise UpstreamError("TomTom returned an unexpected routing payload") from e
    if not out:
        raise ValueError("No route found between those locations")
    cache.set(ck, out, 600)
    return out
