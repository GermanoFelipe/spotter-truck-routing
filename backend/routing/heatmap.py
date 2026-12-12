from bisect import bisect_right
from math import ceil, cos, radians, sqrt

from .geo import haversine_miles
from .risk import classify, rain_level, snow_level, wind_level

# (lower edges of levels 1-4, level fn); level 4 is a hard cap
_VARS = [([25, 35, 45, 55], wind_level), ([0.10, 0.25, 0.50, 1.00], rain_level), ([0.5, 1.0, 2.0, 3.0], snow_level)]


def _score(value, edges, level_fn):
    lvl = level_fn(value)
    if lvl >= 4:
        return 4.0
    lo = edges[lvl - 1] if lvl else 0
    return lvl + (value - lo) / (edges[lvl] - lo)


def risk_score(wind, rain, snow, load_lb):
    s = max(_score(v, e, f) for v, (e, f) in zip((wind, rain, snow), _VARS))
    return round(max(s, classify(wind, rain, snow, load_lb)[0]), 2)


def _subsample(points, gap=5):
    out, last = [points[0]], points[0]
    for p in points[1:]:
        if haversine_miles(last, p) >= gap:
            out.append(p)
            last = p
    return out


def corridor_cells(routes_points, max_cells=300, radius_miles=30):
    pts = [p for r in routes_points for p in _subsample(r)]
    lats, lons = [p[0] for p in pts], [p[1] for p in pts]
    lat0, lat1, lon0, lon1 = min(lats) - 0.3, max(lats) + 0.3, min(lons) - 0.3, max(lons) + 0.3
    step = max(round(sqrt((lat1 - lat0) * (lon1 - lon0) / 900), 2), 0.1)
    shrink = cos(radians((lat0 + lat1) / 2))  # widen lon step so cells are square on the ground
    while True:
        cells, lon_step = [], step / shrink
        for i in range(ceil((lat1 - lat0) / step) + 1):
            for j in range(ceil((lon1 - lon0) / lon_step) + 1):
                c = (round(lat0 + i * step, 2), round(lon0 + j * lon_step, 2))
                if any(haversine_miles(c, p) <= radius_miles for p in pts):
                    cells.append(c)
        if len(cells) <= max_cells:
            return cells
        step *= 1.25
