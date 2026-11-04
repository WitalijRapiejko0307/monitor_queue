"""Point-in-polygon checks for trip geofencing."""

from __future__ import annotations


def point_in_polygon(lat: float, lon: float, polygon: list[tuple[float, float]]) -> bool:
    if len(polygon) < 3:
        return False

    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        lat_i, lon_i = polygon[i]
        lat_j, lon_j = polygon[j]
        if (lon_i > lon) != (lon_j > lon):
            lat_at_x = (lat_j - lat_i) * (lon - lon_i) / (lon_j - lon_i) + lat_i
            if lat < lat_at_x:
                inside = not inside
        j = i
    return inside


def consecutive_inside(flags: list[bool], need: int = 3) -> bool:
    if len(flags) < need:
        return False
    return all(flags[-need:])
