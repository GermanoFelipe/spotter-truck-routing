import pytest

from routing.geo import haversine_miles, sample_checkpoints


def test_haversine():
    assert haversine_miles((0, 0), (0, 1)) == pytest.approx(69.09, abs=0.1)


def test_equator_line():
    n = 11
    step = 10 / haversine_miles((0, 0), (0, 1))  # 10 mi per point
    pts = [(0, i * step) for i in range(n)]
    times = [i * 600 for i in range(n)]
    cps = sample_checkpoints(pts, times, 25)
    assert [c["mile"] for c in cps] == pytest.approx([0, 25, 50, 75, 100], abs=0.1)
    assert cps[2]["eta_offset_s"] == pytest.approx(3000, abs=20)
    segs = [c["segment_miles"] for c in cps]
    assert segs[1:4] == pytest.approx([25] * 3, abs=0.1)
    assert segs[0] == pytest.approx(12.5, abs=0.1) and segs[-1] == pytest.approx(12.5, abs=0.1)


def test_exact_multiple_no_duplicate():
    pts = [(0, 0), (0, 1)]
    total = haversine_miles(*pts)
    cps = sample_checkpoints(pts, [0, 100], total / 2)
    assert len(cps) == 3


def test_short_route():
    pts = [(0, 0), (0, 7 / 69.093)]
    cps = sample_checkpoints(pts, [0, 500], 10)
    assert len(cps) == 2
    assert [c["segment_miles"] for c in cps] == pytest.approx([3.5, 3.5], abs=0.05)


def test_segments_sum_irregular():
    pts = [(30, -100), (30.4, -99.3), (30.1, -98.1), (31, -97.5)]
    total = sum(haversine_miles(a, b) for a, b in zip(pts, pts[1:]))
    cps = sample_checkpoints(pts, [0, 1000, 3000, 4000], 37)
    assert sum(c["segment_miles"] for c in cps) == pytest.approx(total, abs=0.01)


def test_thin():
    from routing.geo import thin
    pts = [(0, i * 0.001) for i in range(1000)]  # ~0.069 mi apart
    t = thin(pts)
    assert t[0] == pts[0] and t[-1] == pts[-1] and 2 < len(t) < 400
    assert thin(pts[:2]) == pts[:2]
