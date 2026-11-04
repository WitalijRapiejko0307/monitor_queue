"""Unit tests for fetch-outage failure detection."""

from __future__ import annotations

from app.db.models import Direction, QueueValue, VehicleType
from app.domain.outage_rule import is_fetch_check_failure


def _value(raw: str = "1", numeric: int | None = 1) -> QueueValue:
    return QueueValue(
        id=1,
        snapshot_id=1,
        crossing_point_id=1,
        direction=Direction.EXIT_BY,
        vehicle_type=VehicleType.CAR,
        raw_value=raw,
        numeric_value=numeric,
    )


def test_parse_not_ok_is_failure():
    assert is_fetch_check_failure(parse_ok=False, matching_value=None) is True


def test_missing_value_is_failure():
    assert is_fetch_check_failure(parse_ok=True, matching_value=None) is True


def test_numeric_value_is_success():
    assert is_fetch_check_failure(parse_ok=True, matching_value=_value("10", 10)) is False


def test_non_numeric_raw_is_success():
    assert is_fetch_check_failure(parse_ok=True, matching_value=_value("-", None)) is False
