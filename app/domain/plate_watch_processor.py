"""Scheduled evaluation of active plate watches (one HTTP lookup per distinct plate)."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PlateWatch, SubscriptionStatus, User
from app.domain.fetch_health import FetchHealth, record_fetch, should_remind_outage
from app.domain.plate import plate_position_reached
from app.domain.plate_watch_rule import group_watch_ids_by_plate, is_plate_fetch_ok
from app.scraper.plate_lookup import PlateLookup, fetch_plate_lookup

logger = logging.getLogger(__name__)

PlateNotificationSender = Callable[..., Awaitable[tuple[bool, str | None]]]
PlateOutageNotificationSender = Callable[..., Awaitable[tuple[bool, str | None]]]
PlateExpiredSender = Callable[..., Awaitable[None]]


async def process_plate_watches(
    session: AsyncSession,
    send_notification: PlateNotificationSender,
    send_outage_notification: PlateOutageNotificationSender,
    send_expired: PlateExpiredSender,
) -> None:
    now = datetime.now(timezone.utc)

    result = await session.execute(
        select(PlateWatch).where(
            PlateWatch.status.in_((SubscriptionStatus.ACTIVE, SubscriptionStatus.ALERTING))
        )
    )
    watches = list(result.scalars().all())
    if not watches:
        return

    by_plate = group_watch_ids_by_plate(watches)
    lookup_by_plate: dict[str, PlateLookup] = {}
    for plate in by_plate:
        lookup_by_plate[plate] = await fetch_plate_lookup(plate)

    for watch in watches:
        if now > watch.window_end:
            user = await session.get(User, watch.user_id)
            if user is not None:
                await send_expired(user.telegram_id, watch)
            watch.status = SubscriptionStatus.EXPIRED
            await session.flush()
            continue

        lookup = lookup_by_plate[watch.plate]
        fetch_ok = is_plate_fetch_ok(lookup)
        health = FetchHealth(
            consecutive_failures=watch.consecutive_failures,
            outage_alert_active=watch.outage_alert_active,
        )
        updated_health = record_fetch(health, ok=fetch_ok)
        watch.consecutive_failures = updated_health.consecutive_failures
        watch.outage_alert_active = updated_health.outage_alert_active
        await session.flush()

        if should_remind_outage(updated_health):
            user = await session.get(User, watch.user_id)
            if user is not None:
                await send_outage_notification(user.telegram_id, watch)
            continue

        reached = plate_position_reached(
            lookup.position,
            lookup.called,
            watch.threshold,
        )
        should_notify = reached or watch.status == SubscriptionStatus.ALERTING
        if not should_notify:
            continue

        user = await session.get(User, watch.user_id)
        if user is None:
            continue

        sent_ok, _send_error = await send_notification(
            user.telegram_id,
            watch,
            lookup,
        )
        if sent_ok and watch.status == SubscriptionStatus.ACTIVE:
            watch.status = SubscriptionStatus.ALERTING
            await session.flush()

    await session.commit()
