"""Unit tests for app.domain.geofence."""

from __future__ import annotations

from app.domain.geofence import consecutive_inside, point_in_polygon


def test_square_polygon_contains_center_rejects_far_point():
    square = [(0.0, 0.0), (0.0, 2.0), (2.0, 2.0), (2.0, 0.0)]
    assert point_in_polygon(1.0, 1.0, square) is True
    assert point_in_polygon(10.0, 10.0, square) is False


def test_two_point_polygon_never_inside():
    segment = [(0.0, 0.0), (1.0, 1.0)]
    assert point_in_polygon(0.5, 0.5, segment) is False


def test_consecutive_inside_requires_three_trailing_trues():
    assert consecutive_inside([True, True, False]) is False
    assert consecutive_inside([False, True, True, True]) is True
    assert consecutive_inside([True, True]) is False
