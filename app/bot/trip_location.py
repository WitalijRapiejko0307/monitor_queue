"""Telegram location messages for open trips."""

from __future__ import annotations

from datetime import timezone

from aiogram import F, Router
from aiogram.types import Message
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.trip import (
    TRIP_LOCATION_FIRST_POINT,
    TRIP_LOCATION_NO_OPEN,
    _get_or_create_user,
)
from app.db.models import Trip, TripPoint, TripStatus

router = Router(name="trip_location")


async def _record_location(message: Message, session: AsyncSession) -> None:
    if message.from_user is None or message.location is None:
        return

    user = await _get_or_create_user(session, message.from_user.id)
    result = await session.execute(
        select(Trip).where(Trip.user_id == user.id, Trip.status == TripStatus.OPEN)
    )
    open_trips = list(result.scalars())
    if not open_trips:
        await message.answer(TRIP_LOCATION_NO_OPEN)
        return
    if len(open_trips) != 1:
        return

    trip = open_trips[0]
    loc = message.location
    recorded = message.date
    if recorded.tzinfo is None:
        recorded = recorded.replace(tzinfo=timezone.utc)

    session.add(
        TripPoint(
            trip_id=trip.id,
            recorded_at=recorded,
            latitude=loc.latitude,
            longitude=loc.longitude,
        )
    )
    await session.flush()

    count_result = await session.execute(
        select(func.count(TripPoint.id)).where(TripPoint.trip_id == trip.id)
    )
    is_first = int(count_result.scalar_one()) == 1
    await session.commit()

    if is_first:
        await message.answer(TRIP_LOCATION_FIRST_POINT)


@router.message(F.location)
async def on_trip_location_message(message: Message, session: AsyncSession) -> None:
    await _record_location(message, session)


@router.edited_message(F.location)
async def on_trip_location_edited(message: Message, session: AsyncSession) -> None:
    await _record_location(message, session)
