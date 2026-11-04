"""Unit tests for app.domain.fetch_health."""

from __future__ import annotations

from app.domain.fetch_health import (
    FetchHealth,
    acknowledge_outage,
    record_fetch,
    should_remind_outage,
)


def test_two_failures_do_not_alert():
    health = FetchHealth()
    health = record_fetch(health, ok=False)
    health = record_fetch(health, ok=False)
    assert health.consecutive_failures == 2
    assert health.outage_alert_active is False
    assert should_remind_outage(health) is False


def test_third_failure_alerts():
    health = FetchHealth()
    for _ in range(2):
        health = record_fetch(health, ok=False)
    health = record_fetch(health, ok=False)
    assert health.consecutive_failures == 3
    assert health.outage_alert_active is True
    assert should_remind_outage(health) is True


def test_further_failures_stay_alerting():
    health = FetchHealth()
    for _ in range(3):
        health = record_fetch(health, ok=False)
    health = record_fetch(health, ok=False)
    assert health.consecutive_failures == 4
    assert health.outage_alert_active is True


def test_success_while_alerting_does_not_clear_alert():
    health = FetchHealth()
    for _ in range(3):
        health = record_fetch(health, ok=False)
    assert health.outage_alert_active is True
    health = record_fetch(health, ok=True)
    assert health.consecutive_failures == 0
    assert health.outage_alert_active is True
    assert should_remind_outage(health) is True


def test_acknowledge_clears_failures_and_alert():
    health = FetchHealth()
    for _ in range(3):
        health = record_fetch(health, ok=False)
    health = acknowledge_outage(health)
    assert health.consecutive_failures == 0
    assert health.outage_alert_active is False
    assert should_remind_outage(health) is False


def test_success_when_not_alerting_keeps_failures_at_zero():
    health = FetchHealth()
    health = record_fetch(health, ok=True)
    assert health.consecutive_failures == 0
    assert health.outage_alert_active is False
