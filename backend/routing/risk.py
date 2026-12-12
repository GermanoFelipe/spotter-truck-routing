from bisect import bisect_right

LEVEL_NAMES = ["Low", "Moderate", "High", "Severe", "No Travel"]
WIND = [25, 35, 45, 55]  # mph, edges resolve upward


def wind_level(mph):
    return bisect_right(WIND, mph)


def _precip(value, edges, no_travel):
    # No Travel is strictly above its cap; lower edges resolve upward.
    return 4 if value > no_travel else bisect_right(edges, value)


def rain_level(in_hr):
    return _precip(in_hr, [0.10, 0.25, 0.50], 1.00)


def snow_level(in_hr):
    return _precip(in_hr, [0.5, 1.0, 2.0], 3.0)


def classify(wind_mph, rain_in, snow_in, load_lb):
    levels = [("wind", wind_level(wind_mph)), ("rain", rain_level(rain_in)), ("snow", snow_level(snow_in))]
    reason, level = max(levels, key=lambda x: x[1])  # max returns the first on ties
    load_level = 0
    if wind_mph >= 45 and load_lb > 30000:
        load_level = 4
    elif wind_mph >= 35 and load_lb > 40000:
        load_level = 3
    if load_level > level:
        return load_level, "load"
    return level, reason


def summarize(checkpoints):
    total = sum(c["segment_miles"] for c in checkpoints)
    miles = lambda lvl: round(sum(c["segment_miles"] for c in checkpoints if c["level"] == lvl), 1)
    weighted = sum(c["level"] * c["segment_miles"] for c in checkpoints)
    return {
        "no_travel_miles": miles(4),
        "severe_miles": miles(3),
        "high_miles": miles(2),
        "avg_risk": round(weighted / total, 2) if total else 0,
    }


def rank_routes(routes):
    def key(r):
        s = r["summary"]
        return (s["no_travel_miles"] > 0, s["severe_miles"], s["high_miles"], s["avg_risk"], r["duration_s"])

    out = sorted(routes, key=key)
    return [{**r, "rank": i + 1, "recommended": i == 0} for i, r in enumerate(out)]
