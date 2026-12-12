def value_at(series, start, when):
    base = start.replace(minute=0, second=0, microsecond=0)
    i = round((when - base).total_seconds() / 3600)
    i = min(max(i, 0), len(series["wind"]) - 1)
    return series["wind"][i], series["rain"][i], series["snow"][i]
