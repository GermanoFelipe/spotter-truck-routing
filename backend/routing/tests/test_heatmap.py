from routing.geo import haversine_miles
from routing.heatmap import corridor_cells, risk_score


def test_risk_score():
    assert risk_score(30, 0, 0, 0) == 1.5
    assert risk_score(60, 0, 0, 0) == 4.0
    assert risk_score(40, 0, 0, 40001) >= 3
    assert risk_score(0, 0, 0, 1000) == 0


def test_corridor_cells_within_radius():
    route = [(32.0, -100.0 + i * 0.1) for i in range(100)]
    cells = corridor_cells([route], max_cells=300, radius_miles=30)
    assert 0 < len(cells) <= 300
    assert all(min(haversine_miles(c, p) for p in route) <= 30 for c in cells)


def test_corridor_cells_cap_keeps_span():
    route = [(30.0 + i * 0.05, -100.0 + i * 0.1) for i in range(100)]
    cells = corridor_cells([route], max_cells=40, radius_miles=30)
    assert 0 < len(cells) <= 40
    assert min(c[0] for c in cells) < 30.0 + 0.5 and max(c[0] for c in cells) > route[-1][0] - 0.5
