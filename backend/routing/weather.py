import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.core.cache import cache

from .tomtom import UpstreamError, get_json

URL = "https://api.open-meteo.com/v1/forecast"
BATCH = 100  # shortcut: URL length caps coords per request, switch to POST/commercial API if more needed


def _batch(coords, start, hours):
    end = start + timedelta(hours=hours - 1)
    data = get_json("Open-Meteo", URL, {
        "latitude": ",".join(f"{c[0]:.4f}" for c in coords),
        "longitude": ",".join(f"{c[1]:.4f}" for c in coords),
        "hourly": "wind_speed_10m,rain,snowfall",
        "wind_speed_unit": "mph", "precipitation_unit": "inch", "timezone": "GMT",
        "start_hour": start.strftime("%Y-%m-%dT%H:00"), "end_hour": end.strftime("%Y-%m-%dT%H:00"),
    })
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or len(data) != len(coords):
        raise UpstreamError("Open-Meteo returned an unexpected payload")

    def col(h, name):
        vals = [0.0 if v is None else float(v) for v in h[name]]
        return (vals + [0.0] * hours)[:hours]

    try:
        out = [{"wind": col(d["hourly"], "wind_speed_10m"), "rain": col(d["hourly"], "rain"),
                "snow": col(d["hourly"], "snowfall")} for d in data]
    except (KeyError, TypeError) as e:
        raise UpstreamError("Open-Meteo returned an unexpected payload") from e
    return out


def _key(c, start, hours):
    return "wx:" + hashlib.sha1(repr((round(c[0], 4), round(c[1], 4), start.isoformat(), hours)).encode()).hexdigest()


def fetch_hourly(coords, start, hours):
    start = start.replace(minute=0, second=0, microsecond=0)
    keys = [_key(c, start, hours) for c in coords]
    have = cache.get_many(keys)
    miss = list(dict.fromkeys(k for k in keys if k not in have))
    first = {k: c for k, c in zip(reversed(keys), reversed(coords))}
    if miss:
        batches = [miss[i:i + BATCH] for i in range(0, len(miss), BATCH)]
        with ThreadPoolExecutor(max_workers=4) as ex:
            res = list(ex.map(lambda b: _batch([first[k] for k in b], start, hours), batches))
        fresh = dict(zip(miss, (r for rs in res for r in rs)))
        cache.set_many(fresh, 1800)
        have.update(fresh)
    return [have[k] for k in keys]


def value_at(series, start, when):
    base = start.replace(minute=0, second=0, microsecond=0)
    i = round((when - base).total_seconds() / 3600)
    i = min(max(i, 0), len(series["wind"]) - 1)
    return series["wind"][i], series["rain"][i], series["snow"][i]
