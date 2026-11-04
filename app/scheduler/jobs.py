"""Scheduled job: read the waiting-zone API, then evaluate active subscriptions.

Runs every settings.fetch_interval_minutes (default 5).
"""

from __future__ import annotations

import logging

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import func, select

from app.bot.notifications import (
    send_outage_notification,
    send_plate_outage_notification,
    send_plate_queue_notification,
    send_plate_watch_expired_notice,
    send_queue_notification,
)
from app.bot.trip import (
    send_trip_call_prompt,
    send_trip_gps_completion,
    send_trip_location_nudge,
)
from app.config import settings
from app.db.models import PlateWatch, Subscription, SubscriptionStatus, Trip, TripStatus
from app.db.session import get_session
from app.domain.plate_watch_processor import process_plate_watches
from app.domain.trip_processor import process_open_trips
from app.domain.snapshot_service import fetch_and_store_snapshot
from app.domain.subscription_processor import process_subscriptions_for_snapshot

logger = logging.getLogger(__name__)


async def run_fetch_and_evaluate(bot: Bot) -> None:
    async with get_session() as session:
        active_subs_result = await session.execute(
            select(func.count(Subscription.id)).where(
                Subscription.status.in_((SubscriptionStatus.ACTIVE, SubscriptionStatus.ALERTING))
            )
        )
        active_subs_count = active_subs_result.scalar_one()

        active_plates_result = await session.execute(
            select(func.count(PlateWatch.id)).where(
                PlateWatch.status.in_((SubscriptionStatus.ACTIVE, SubscriptionStatus.ALERTING))
            )
        )
        active_plates_count = active_plates_result.scalar_one()

        open_trips_result = await session.execute(
            select(func.count(Trip.id)).where(Trip.status == TripStatus.OPEN)
        )
        open_trips_count = open_trips_result.scalar_one()

        if active_subs_count == 0 and active_plates_count == 0 and open_trips_count == 0:
            logger.info("Опрос пропущен: активных наблюдений нет")
            return

        if active_subs_count > 0:
            snapshot = await fetch_and_store_snapshot(session)
            logger.info(
                "Snapshot #%s fetched: parse_ok=%s source_time=%s",
                snapshot.id,
                snapshot.parse_ok,
                snapshot.source_time_raw,
            )

            async def _send(telegram_id: int, subscription, result, snapshot):
                return await send_queue_notification(
                    bot, telegram_id, subscription, result, snapshot
                )

            async def _send_outage(telegram_id: int, subscription):
                return await send_outage_notification(bot, telegram_id, subscription)

            await process_subscriptions_for_snapshot(
                session, snapshot, _send, send_outage_notification=_send_outage
            )

        if active_plates_count > 0:

            async def _send_plate(telegram_id: int, watch, lookup):
                return await send_plate_queue_notification(bot, telegram_id, watch, lookup)

            async def _send_plate_outage(telegram_id: int, watch):
                return await send_plate_outage_notification(bot, telegram_id, watch)

            async def _send_plate_expired(telegram_id: int, watch):
                await send_plate_watch_expired_notice(bot, telegram_id, watch)

            await process_plate_watches(
                session,
                _send_plate,
                _send_plate_outage,
                _send_plate_expired,
            )

        if open_trips_count > 0:

            async def _send_trip_call_prompt(telegram_id: int, trip: Trip) -> None:
                await send_trip_call_prompt(bot, telegram_id, trip)

            async def _send_gps_completed(
                telegram_id: int, trip: Trip, point, stats_line: str | None
            ) -> None:
                await send_trip_gps_completion(bot, telegram_id, trip, point, stats_line)

            async def _send_location_nudge(telegram_id: int) -> None:
                await send_trip_location_nudge(bot, telegram_id)

            await process_open_trips(
                session,
                _send_trip_call_prompt,
                send_gps_completed=_send_gps_completed,
                send_location_nudge=_send_location_nudge,
            )


def create_scheduler(bot: Bot) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=settings.timezone)
    scheduler.add_job(
        run_fetch_and_evaluate,
        trigger=CronTrigger(
            minute=f"*/{settings.fetch_interval_minutes}",
            timezone=settings.timezone,
        ),
        kwargs={"bot": bot},
        id="fetch_and_evaluate",
        max_instances=1,
        coalesce=True,
    )
    return scheduler
