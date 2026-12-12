import pytest

from routing.risk import classify, rain_level, rank_routes, snow_level, summarize, wind_level


@pytest.mark.parametrize("v,exp", [(0, 0), (24.9, 0), (25, 1), (34.9, 1), (35, 2), (44.9, 2), (45, 3), (54.9, 3), (55, 4)])
def test_wind(v, exp):
    assert wind_level(v) == exp


@pytest.mark.parametrize("v,exp", [(0.09, 0), (0.10, 1), (0.24, 1), (0.25, 2), (0.49, 2), (0.50, 3), (1.00, 3), (1.01, 4)])
def test_rain(v, exp):
    assert rain_level(v) == exp


@pytest.mark.parametrize("v,exp", [(0.49, 0), (0.5, 1), (1.0, 2), (1.99, 2), (2.0, 3), (3.0, 3), (3.01, 4)])
def test_snow(v, exp):
    assert snow_level(v) == exp


@pytest.mark.parametrize("args,exp", [
    ((10, 0.3, 0, 0), (2, "rain")),
    ((40, 0, 0, 40000), (2, "wind")),
    ((40, 0, 0, 40001), (3, "load")),
    ((45, 0, 0, 30000), (3, "wind")),
    ((45, 0, 0, 30001), (4, "load")),
    ((55, 0, 0, 0), (4, "wind")),
    ((36, 0, 2.5, 50000), (3, "snow")),
])
def test_classify(args, exp):
    assert classify(*args) == exp


def test_summarize():
    s = summarize([{"level": 3, "segment_miles": 10}, {"level": 2, "segment_miles": 20}, {"level": 0, "segment_miles": 30}])
    assert s == {"no_travel_miles": 0, "severe_miles": 10, "high_miles": 20, "avg_risk": round(70 / 60, 2)}
    assert summarize([])["avg_risk"] == 0


def _r(name, nt, sev, high, avg, dur):
    return {"name": name, "summary": {"no_travel_miles": nt, "severe_miles": sev, "high_miles": high, "avg_risk": avg}, "duration_s": dur}


def test_rank_routes():
    nt = _r("nt", 1, 0, 0, 0, 1)
    sev = _r("sev", 0, 5, 0, 1, 1)
    slow = _r("slow", 0, 0, 50, 1, 2)
    fast = _r("fast", 0, 0, 50, 1, 1)
    out = rank_routes([nt, sev, slow, fast])
    assert [r["name"] for r in out] == ["fast", "slow", "sev", "nt"]
    assert [r["rank"] for r in out] == [1, 2, 3, 4]
    assert [r["recommended"] for r in out] == [True, False, False, False]
