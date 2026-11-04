"""Whether a snapshot check counts as a fetch failure for outage tracking."""

from __future__ import annotations

from app.db.models import QueueValue


def is_fetch_check_failure(*, parse_ok: bool, matching_value: QueueValue | None) -> bool:
    if not parse_ok:
        return True
    return matching_value is None
