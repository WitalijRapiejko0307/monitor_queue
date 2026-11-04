"""Unit tests for plate-watch fetch rules and lookup grouping."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.plate_watch_rule import (
    group_watch_ids_by_plate,
    is_plate_fetch_failure,
    is_plate_fetch_ok,
)
from app.scraper.plate_lookup import PlateLookup


def test_not_found_is_failure():
    assert is_plate_fetch_failure("not_found") is True
    assert is_plate_fetch_ok(PlateLookup(status="not_found")) is False


def test_error_is_failure():
    assert is_plate_fetch_failure("error") is True
    assert is_plate_fetch_ok(PlateLookup(status="error")) is False


def test_found_is_success():
    assert is_plate_fetch_failure("found") is False
    assert is_plate_fetch_ok(PlateLookup(status="found", position=5)) is True


@dataclass
class _Watch:
    id: int
    plate: str


def test_group_watch_ids_by_plate_shares_plate():
    watches = [_Watch(1, "1234AB1"), _Watch(2, "1234AB1"), _Watch(3, "0410MP3")]
    grouped = group_watch_ids_by_plate(watches)
    assert grouped["1234AB1"] == [1, 2]
    assert grouped["0410MP3"] == [3]
