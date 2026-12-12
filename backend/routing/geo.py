from math import asin, cos, radians, sin, sqrt

EARTH_RADIUS_MI = 3958.8


def haversine_miles(a, b):
    la1, lo1, la2, lo2 = map(radians, (*a, *b))
    h = sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2
    return 2 * EARTH_RADIUS_MI * asin(sqrt(h))


def thin(points, min_miles=0.2):
    if len(points) < 3:
        return list(points)
    out = [points[0]]
    for p in points[1:-1]:
        if haversine_miles(out[-1], p) >= min_miles:
            out.append(p)
    return out + [points[-1]]


def sample_checkpoints(points, times_s, interval_miles):
    cum = [0.0]
    for a, b in zip(points, points[1:]):
        cum.append(cum[-1] + haversine_miles(a, b))
    total = cum[-1]

    targets, k = [], 0
    while k * interval_miles < total - 1e-6:
        targets.append(k * interval_miles)
        k += 1
    targets.append(total)  # final point; also covers routes shorter than one interval

    out, i = [], 0
    for d in targets:
        while i < len(points) - 2 and cum[i + 1] < d:
            i += 1
        seg = cum[i + 1] - cum[i] if len(points) > 1 else 0
        f = (d - cum[i]) / seg if seg else 0
        f = min(max(f, 0), 1)
        (la1, lo1), (la2, lo2) = points[i], points[min(i + 1, len(points) - 1)]
        out.append({
            "lat": la1 + (la2 - la1) * f,
            "lon": lo1 + (lo2 - lo1) * f,
            "mile": round(d, 1),
            "eta_offset_s": times_s[i] + (times_s[min(i + 1, len(points) - 1)] - times_s[i]) * f,
        })
    for j, c in enumerate(out):
        before = (targets[j] - targets[j - 1]) / 2 if j else 0
        after = (targets[j + 1] - targets[j]) / 2 if j < len(out) - 1 else 0
        c["segment_miles"] = before + after
    return out
