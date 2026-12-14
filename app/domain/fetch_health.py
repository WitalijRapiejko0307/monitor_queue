"""Pure state for consecutive fetch failures and the outage reminder.

A successful check clears both the failure counter and the reminder.
The reminder stays on only while checks keep failing, until the user
acknowledges it or a later check succeeds.
"""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class FetchHealth:
    consecutive_failures: int = 0
    outage_alert_active: bool = False


def record_fetch(health: FetchHealth, ok: bool) -> FetchHealth:
    if ok:
        return replace(health, consecutive_failures=0, outage_alert_active=False)
    new_failures = health.consecutive_failures + 1
    return replace(
        health,
        consecutive_failures=new_failures,
        outage_alert_active=health.outage_alert_active or new_failures >= 3,
    )


def acknowledge_outage(health: FetchHealth) -> FetchHealth:
    return FetchHealth(consecutive_failures=0, outage_alert_active=False)


def should_remind_outage(health: FetchHealth) -> bool:
    return health.outage_alert_active
