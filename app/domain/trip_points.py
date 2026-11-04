"""Trip GPS point storage helpers."""

from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import TripPoint


async def delete_trip_points(session: AsyncSession, trip_id: int) -> None:
    await session.execute(delete(TripPoint).where(TripPoint.trip_id == trip_id))
    await session.flush()


async def count_trip_points(session: AsyncSession, trip_id: int) -> int:
    result = await session.execute(
        select(func.count(TripPoint.id)).where(TripPoint.trip_id == trip_id)
    )
    return int(result.scalar_one())
