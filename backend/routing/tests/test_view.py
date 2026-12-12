import json
from datetime import datetime, timedelta, timezone

import pytest

from routing import views
from routing.tomtom import UpstreamError


def _route(dy):
    pts = [(32.0 + dy, -97.0 + i * 0.1) for i in range(30)]
    return {"points": pts, "times_s": [i * 100.0 for i in range(30)], "distance_m": 250000,
            "duration_s": 2900 + dy * 1000}


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(views, "geocode", lambda q: {"lat": 32.0, "lon": -97.0 if q == "A" else -94.0, "label": q})
    monkeypatch.setattr(views, "truck_routes", lambda *a: [_route(0), _route(0.2)])


def post(client, **over):
    body = {"origin": "A", "destination": "B", "load_lb": 42000, "interval_miles": 25,
            "departure": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat().replace("+00:00", "Z"), **over}
    return client.post("/api/routes", json.dumps(body), content_type="application/json")


def _wx(n, hours, wind=10.0):
    return [{"wind": [wind] * hours, "rain": [0.0] * hours, "snow": [0.0] * hours} for _ in range(n)]


def test_phase1(client, fake, monkeypatch):
    # both routes run along ~the same lats (dy 0 vs 0.04) so rounded keys collide
    monkeypatch.setattr(views, "truck_routes", lambda *a: [_route(0), _route(0.04)])
    d = post(client).json()
    wr = d["weather_request"]
    n = sum(len(r["checkpoints"]) for r in d["routes"])
    pts = wr["checkpoint_points"]
    assert len(pts) < n and len({tuple(p) for p in pts}) == len(pts)
    assert all(0 <= c["wx"] < len(pts) for r in d["routes"] for c in r["checkpoints"])
    assert wr["heat_hours"] == 49 and wr["heat_points"] and wr["checkpoint_hours"] >= 3
    assert d["load_lb"] == 42000 and wr["start"].endswith(":00:00Z")
    assert all("rank" not in r and "summary" not in r and "geometry" in r for r in d["routes"])
    assert "heatmap" not in d and "level" not in d["routes"][0]["checkpoints"][0]


def test_phase1_notes(client, fake):
    assert "2 routes" in post(client).json()["notes"][0]


def _assess_body(client, fake, wind=10.0):
    p1 = post(client).json()
    wr = p1["weather_request"]
    cw = _wx(len(wr["checkpoint_points"]), wr["checkpoint_hours"], wind)
    return {"load_lb": p1["load_lb"], "weather_request": wr,
            "routes": [{k: r[k] for k in ("id", "duration_s", "checkpoints")} for r in p1["routes"]],
            "checkpoint_weather": cw, "heat_weather": _wx(len(wr["heat_points"]), wr["heat_hours"])}


def do_assess(client, body):
    return client.post("/api/assess", json.dumps(body), content_type="application/json")


def test_assess_ok(client, fake):
    body = _assess_body(client, fake)
    r = do_assess(client, body)
    d = r.json()
    assert r.status_code == 200 and len(d["routes"]) == 2
    assert [x["rank"] for x in d["routes"]] == [1, 2] and d["routes"][0]["recommended"]
    cp = d["routes"][0]["checkpoints"][0]
    assert cp["eta"].endswith("Z") and cp["level_name"] == "Low" and cp["wind_mph"] == 10.0
    hh = body["weather_request"]["heat_hours"]
    assert len(d["heatmap"]["hours"]) == hh
    assert len(d["heatmap"]["cells"]) == len(body["weather_request"]["heat_points"])
    assert all(len(c["s"]) == hh for c in d["heatmap"]["cells"])


def test_assess_no_travel_ranks_last(client, fake):
    body = _assess_body(client, fake)
    # route 0 gets a distinct checkpoint cell with 60 mph wind
    cps = body["routes"][0]["checkpoints"]
    cw = body["checkpoint_weather"]
    cw.append({"wind": [60.0] * len(cw[0]["wind"]), "rain": cw[0]["rain"], "snow": cw[0]["snow"]})
    body["weather_request"]["checkpoint_points"].append([0.0, 0.0])
    cps[0]["wx"] = len(cw) - 1
    d = do_assess(client, body).json()
    assert [r["id"] for r in d["routes"]] == [1, 0]
    assert d["routes"][1]["checkpoints"][0]["level_name"] == "No Travel"


BAD = {
    "cw_len": lambda b: b["checkpoint_weather"].pop(),
    "hw_len": lambda b: b["heat_weather"].pop(),
    "short_series": lambda b: b["checkpoint_weather"][0]["wind"].pop(),
    "short_heat": lambda b: b["heat_weather"][0]["rain"].pop(),
    "wx_high": lambda b: b["routes"][0]["checkpoints"][0].update(wx=999),
    "wx_neg": lambda b: b["routes"][0]["checkpoints"][0].update(wx=-1),
    "negative": lambda b: b["checkpoint_weather"][0]["wind"].__setitem__(0, -1),
    "nan": lambda b: b["checkpoint_weather"][0]["rain"].__setitem__(0, float("nan")),
    "huge_wind": lambda b: b["checkpoint_weather"][0]["wind"].__setitem__(0, 301),
    "huge_snow": lambda b: b["heat_weather"][0]["snow"].__setitem__(0, 1e9),
    "string": lambda b: b["checkpoint_weather"][0]["wind"].__setitem__(0, "10"),
    "too_many_routes": lambda b: b["routes"].extend(b["routes"] * 3),
    "bad_load": lambda b: b.update(load_lb=-1),
    "zero_load": lambda b: b.update(load_lb=0),
    "bad_eta": lambda b: b["routes"][0]["checkpoints"][0].update(eta="nope"),
    "hours_big": lambda b: b["weather_request"].update(checkpoint_hours=401),
    "no_routes": lambda b: b.update(routes=[]),
}


@pytest.mark.parametrize("name", BAD)
def test_assess_400(client, fake, name):
    body = _assess_body(client, fake)
    BAD[name](body)
    r = do_assess(client, json.loads(json.dumps(body)) if name != "nan" else body)
    assert r.status_code == 400 and r.json()["error"]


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
    assert client.get("/api/assess").status_code == 405
    assert client.get("/api/health").json() == {"ok": True}
