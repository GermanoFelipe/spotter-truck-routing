import json
from datetime import datetime, timedelta, timezone

import pytest

from routing import views
from routing.tomtom import UpstreamError


def _route(dy):
    pts = [(32.0 + dy, -97.0 + i * 0.1) for i in range(30)]
    return {"points": pts, "times_s": [i * 100.0 for i in range(30)], "distance_m": 250000,
            "duration_s": 2900 + dy * 1000}


def _fetch(coords, start, hours):
    return [{"wind": [10.0] * hours, "rain": [0.0] * hours, "snow": [0.0] * hours} for _ in coords]


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(views, "geocode", lambda q: {"lat": 32.0, "lon": -97.0 if q == "A" else -94.0, "label": q})
    monkeypatch.setattr(views, "truck_routes", lambda *a: [_route(0), _route(0.2)])
    monkeypatch.setattr(views, "fetch_hourly", _fetch)


def post(client, **over):
    body = {"origin": "A", "destination": "B", "load_lb": 42000, "interval_miles": 25,
            "departure": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat().replace("+00:00", "Z"), **over}
    return client.post("/api/routes", json.dumps(body), content_type="application/json")


def test_ok(client, fake):
    r = post(client)
    d = r.json()
    assert r.status_code == 200 and len(d["routes"]) == 2
    assert sum(x["recommended"] for x in d["routes"]) == 1
    assert "2 routes" in d["notes"][0]
    assert len(d["heatmap"]["hours"]) == 49 and d["heatmap"]["cells"]
    assert all(len(c["s"]) == 49 for c in d["heatmap"]["cells"])
    cp = d["routes"][0]["checkpoints"][0]
    assert cp["eta"].endswith("Z") and cp["level_name"] == "Low"


def test_checkpoint_weather_deduplicated(client, fake, monkeypatch):
    calls = []

    def spy(coords, start, hours):
        calls.append(list(coords))
        return _fetch(coords, start, hours)

    monkeypatch.setattr(views, "fetch_hourly", spy)
    # both routes run along ~the same lats (dy 0 vs 0.04) so rounded keys collide
    monkeypatch.setattr(views, "truck_routes", lambda *a: [_route(0), _route(0.04)])
    d = post(client).json()
    n = sum(len(r["checkpoints"]) for r in d["routes"])
    assert len(calls[0]) < n and len(set(calls[0])) == len(calls[0])
    assert all(c["wind_mph"] == 10.0 for r in d["routes"] for c in r["checkpoints"])


@pytest.mark.parametrize("over", [
    {"departure": "2020-01-01T00:00:00Z"},
    {"departure": (datetime.now(timezone.utc) + timedelta(days=8)).isoformat()},
    {"departure": "nope"},
    {"load_lb": "abc"}, {"load_lb": -5}, {"interval_miles": 15}, {"origin": ""},
    {"destination": "A"},
])
def test_400(client, fake, over):
    r = post(client, **over)
    assert r.status_code == 400 and r.json()["error"]


def test_geocode_value_error(client, fake, monkeypatch):
    def nf(q):
        raise ValueError(f"Location not found: {q}")

    monkeypatch.setattr(views, "geocode", nf)
    assert post(client).status_code == 400


def test_upstream_502(client, fake, monkeypatch):
    def boom(*a):
        raise UpstreamError("TomTom request failed")

    monkeypatch.setattr(views, "truck_routes", boom)
    assert post(client).status_code == 502


def test_get_405_and_health(client):
    assert client.get("/api/routes").status_code == 405
    assert client.get("/api/health").json() == {"ok": True}
