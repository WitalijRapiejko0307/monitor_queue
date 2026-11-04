"""Pure rules for plate-watch fetch health and lookup deduplication."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from app.scraper.plate_lookup import PlateLookup, PlateLookupStatus


def is_plate_fetch_ok(lookup: PlateLookup) -> bool:
    return lookup.status == "found"


def is_plate_fetch_failure(status: PlateLookupStatus) -> bool:
    return status in ("not_found", "error")


class _PlateKeyed(Protocol):
    id: int
    plate: str


def group_watch_ids_by_plate(watches: Sequence[_PlateKeyed]) -> dict[str, list[int]]:
    """Map plate string to watch ids sharing one lookup per tick."""
    grouped: dict[str, list[int]] = {}
    for watch in watches:
        grouped.setdefault(watch.plate, []).append(watch.id)
    return grouped
