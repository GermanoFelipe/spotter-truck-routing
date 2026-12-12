from datetime import datetime, timezone

import pytest
import requests
from django.core.cache import cache

from routing import tomtom, weather
from routing.tomtom import UpstreamError


class Resp:
    def __init__(self, data, status=200):
        self.data, self.status = data, status
        self.status_code = status

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(str(self.status), response=self)

    def json(self):
        return self.data


@pytest.fixture(autouse=True)
def env(monkeypatch):
    cache.clear()
    monkeypatch.setenv("TOMTOM_API_KEY", "k")


def test_geocode_and_not_found(monkeypatch):
    monkeypatch.setattr(requests, "get", lambda *a, **k: Resp(
        {"results": [{"position": {"lat": 1.5, "lon": 2.5}, "address": {"freeformAddress": "Dallas, TX"}}]}))
    assert tomtom.geocode("Dallas") == {"lat": 1.5, "lon": 2.5, "label": "Dallas, TX"}
    monkeypatch.setattr(requests, "get", lambda *a, **k: Resp({"results": []}))
    with pytest.raises(ValueError, match="Location not found: Nowhere"):
        tomtom.geocode("Nowhere")


def test_truck_routes_params_and_interpolation(monkeypatch):
    seen = {}

    def fake(url, params=None, timeout=None):
        seen["params"] = dict(params)
        seen["n_ext"] = [p for p in params if p[0] == "extendedRouteRepresentation"] if isinstance(params, list) else None
        pts = [{"latitude": i, "longitude": -i} for i in range(5)]
        return Resp({"routes": [{"summary": {"lengthInMeters": 1000, "travelTimeInSeconds": 400},
                                 "legs": [{"points": pts}],
                                 "progress": [{"pointIndex": 0, "travelTimeInSeconds": 0},
                                              {"pointIndex": 4, "travelTimeInSeconds": 400}]}]})

    monkeypatch.setattr(requests, "get", fake)
    o = {"lat": 0, "lon": 0}
    r = tomtom.truck_routes(o, o, datetime(2026, 12, 13, 14, 0, 5, 9, tzinfo=timezone.utc), 42000)
    assert seen["params"]["vehicleWeight"] == 34927 and seen["params"]["maxAlternatives"] == 2
    assert seen["params"]["departAt"] == "2026-12-13T14:00:05Z"
    assert len(seen["n_ext"]) == 2
    assert r[0]["times_s"] == [0, 100, 200, 300, 400] and r[0]["distance_m"] == 1000


def test_fetch_hourly_batches_and_shapes(monkeypatch):
    calls = []

    def fake(url, params=None, timeout=None):
        n = len(params["latitude"].split(","))
        calls.append(n)
        one = {"hourly": {"wind_speed_10m": [5, None], "rain": [0, 0], "snowfall": [0, 1]}}
        return Resp(one if n == 1 else [one] * n)

    monkeypatch.setattr(requests, "get", fake)
    start = datetime(2026, 12, 13, 14, 20, tzinfo=timezone.utc)
    out = weather.fetch_hourly([(i / 100, 2.0) for i in range(150)], start, 2)
    assert sorted(calls) == [50, 100] and len(out) == 150
    assert out[0] == {"wind": [5.0, 0.0], "rain": [0.0, 0.0], "snow": [0.0, 1.0]}
    assert len(weather.fetch_hourly([(9.0, 9.0)], start, 2)) == 1  # object response


def test_timeout_and_http_error(monkeypatch):
    def boom(*a, **k):
        raise requests.Timeout()

    monkeypatch.setattr(requests, "get", boom)
    with pytest.raises(UpstreamError, match="TomTom"):
        tomtom.geocode("x")
    with pytest.raises(UpstreamError, match="Open-Meteo"):
        weather.fetch_hourly([(1.0, 1.0)], datetime(2026, 1, 1, tzinfo=timezone.utc), 2)
    monkeypatch.setattr(requests, "get", lambda *a, **k: Resp({}, 500))
    with pytest.raises(UpstreamError):
        tomtom.geocode("y")


def test_429_message(monkeypatch):
    monkeypatch.setattr(requests, "get", lambda *a, **k: Resp({}, 429))
    with pytest.raises(UpstreamError, match="Open-Meteo rate limit reached"):
        weather.fetch_hourly([(1.0, 1.0)], datetime(2026, 1, 1, tzinfo=timezone.utc), 2)
    monkeypatch.setattr(requests, "get", lambda *a, **k: Resp({}, 500))
    with pytest.raises(UpstreamError, match=r"TomTom request failed \(HTTP 500\)"):
        tomtom.geocode("z")


def test_value_at_rounds_to_nearest_hour():
    s = {"wind": [1, 2], "rain": [0, 0], "snow": [0, 0]}
    st = datetime(2026, 12, 13, 14, 0, tzinfo=timezone.utc)
    assert weather.value_at(s, st, st.replace(minute=29))[0] == 1
    assert weather.value_at(s, st, st.replace(minute=31))[0] == 2
    assert weather.value_at(s, st, st.replace(hour=20))[0] == 2


def test_fetch_hourly_per_location_cache(monkeypatch):
    calls = []

    def fake(url, params=None, timeout=None):
        lats = params["latitude"].split(",")
        calls.append(lats)
        return Resp([{"hourly": {"wind_speed_10m": [float(la)] * 2, "rain": [0, 0], "snowfall": [0, 0]}} for la in lats])

    monkeypatch.setattr(requests, "get", fake)
    start = datetime(2026, 12, 13, 14, 20, tzinfo=timezone.utc)
    weather.fetch_hourly([(1.0, 2.0), (3.0, 4.0)], start, 2)
    out = weather.fetch_hourly([(3.0, 4.0), (5.0, 6.0), (1.0, 2.0)], start, 2)
    assert calls[1] == ["5.0000"]
    assert [o["wind"][0] for o in out] == [3.0, 5.0, 1.0]
