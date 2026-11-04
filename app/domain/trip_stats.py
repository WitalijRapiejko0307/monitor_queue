"""Trip passage statistics (pure functions, no database)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Protocol


class TripPassageRecord(Protocol):
    zone_at: datetime | None
    called_at: datetime | None
    exited_at: datetime | None
    status: str


def passage_minutes(trip: TripPassageRecord) -> int | None:
    """Minutes from call to exit, when both timestamps exist and exit is not before call."""
    if trip.called_at is None or trip.exited_at is None:
        return None
    if trip.exited_at < trip.called_at:
        return None
    return int((trip.exited_at - trip.called_at).total_seconds() // 60)


def percentile_nearest_int(values: list[int], p: float) -> int:
    """Linear interpolation percentile, rounded to nearest int (p in 0..100)."""
    if not values:
        raise ValueError("values must not be empty")
    if p <= 0:
        return min(values)
    if p >= 100:
        return max(values)
    sorted_v = sorted(values)
    n = len(sorted_v)
    if n == 1:
        return sorted_v[0]
    k = (n - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, n - 1)
    if f == c:
        return sorted_v[f]
    interpolated = sorted_v[f] + (sorted_v[c] - sorted_v[f]) * (k - f)
    return int(round(interpolated))


def qualifying_passage_minutes(
    trips: list[TripPassageRecord],
    *,
    now: datetime,
    window: timedelta = timedelta(hours=24),
) -> list[int]:
    """Passage minutes for completed trips with all stamps and exit within the window."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    cutoff = now - window
    minutes: list[int] = []
    for trip in trips:
        if trip.status != "completed":
            continue
        if trip.zone_at is None or trip.called_at is None or trip.exited_at is None:
            continue
        exited = trip.exited_at
        if exited.tzinfo is None:
            exited = exited.replace(tzinfo=timezone.utc)
        if exited < cutoff:
            continue
        pm = passage_minutes(trip)
        if pm is not None:
            minutes.append(pm)
    return minutes


def format_passage_stats_line(
    trips: list[TripPassageRecord],
    *,
    now: datetime,
    window: timedelta = timedelta(hours=24),
) -> str | None:
    """Public «usually N–M minutes» line when more than 50 qualifying trips."""
    minutes = qualifying_passage_minutes(trips, now=now, window=window)
    if len(minutes) <= 50:
        return None
    low = percentile_nearest_int(minutes, 10)
    high = percentile_nearest_int(minutes, 90)
    return f"По этому пункту за сутки прохождение обычно {low}–{high} минут."
