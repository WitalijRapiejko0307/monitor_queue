"""Unit tests for app.domain.trip_stats."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.domain.trip_stats import (
    format_passage_stats_line,
    passage_minutes,
    percentile_nearest_int,
    qualifying_passage_minutes,
)


@dataclass
class _Trip:
    zone_at: datetime | None
    called_at: datetime | None
    exited_at: datetime | None
    status: str = "completed"


def test_passage_minutes_happy_path():
    called = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    exited = datetime(2026, 1, 1, 10, 25, tzinfo=timezone.utc)
    trip = _Trip(zone_at=called, called_at=called, exited_at=exited)
    assert passage_minutes(trip) == 25


def test_passage_minutes_missing_or_invalid():
    called = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    assert passage_minutes(_Trip(None, called, None)) is None
    early_exit = datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc)
    assert passage_minutes(_Trip(None, called, early_exit)) is None


def test_percentile_nearest_int_fixed_list():
    values = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    assert percentile_nearest_int(values, 10) == 19
    assert percentile_nearest_int(values, 90) == 91


def test_phrase_only_when_more_than_fifty():
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    base = now - timedelta(hours=1)
    fifty = [
        _Trip(
            zone_at=base,
            called_at=base,
            exited_at=base + timedelta(minutes=30),
            status="completed",
        )
        for _ in range(50)
    ]
    assert format_passage_stats_line(fifty, now=now) is None

    fifty_one = fifty + [
        _Trip(
            zone_at=base,
            called_at=base,
            exited_at=base + timedelta(minutes=40),
            status="completed",
        )
    ]
    line = format_passage_stats_line(fifty_one, now=now)
    assert line is not None
    assert line.startswith("По этому пункту за сутки прохождение обычно")


def test_abandoned_and_missing_exit_do_not_count():
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    base = now - timedelta(hours=2)
    trips = [
        _Trip(base, base, None, status="abandoned"),
        _Trip(base, base, None, status="completed"),
        _Trip(
            base,
            base,
            base + timedelta(minutes=10),
            status="abandoned",
        ),
    ]
    assert qualifying_passage_minutes(trips, now=now) == []
