"""Scheduled maintenance for open border trips."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CheckpointContour, CrossingPoint, Trip, TripPoint, TripStatus, User
from app.domain.geofence import consecutive_inside, point_in_polygon
from app.domain.trip_points import delete_trip_points
from app.domain.trip_stats import format_passage_stats_line
from app.scraper.plate_lookup import PlateLookup, fetch_plate_lookup

logger = logging.getLogger(__name__)

CallPromptSender = Callable[[int, Trip], Awaitable[None]]
TripGpsCompletedSender = Callable[[int, Trip, CrossingPoint, str | None], Awaitable[None]]
LocationNudgeSender = Callable[[int], Awaitable[None]]

_STALE_AFTER = timedelta(hours=18)
_STALE_LOCATION = timedelta(minutes=15)
_NUDGE_COOLDOWN = timedelta(hours=1)
_CONSECUTIVE_POINTS = 3

GPS_EXIT_EXTRA = (
    "Выезд отмечен. Трансляцию геопозиции можно остановить — "
    "за пределами перехода она не используется."
)
LOCATION_NUDGE_TEXT = (
    "Трансляция геопозиции не обновляется. Если она ещё нужна, "
    "включите её в чате снова. Метки по кнопкам работают и без неё."
)


def _polygon_pairs(raw: list | None) -> list[tuple[float, float]] | None:
    if not raw:
        return None
    pairs: list[tuple[float, float]] = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            return None
        pairs.append((float(item[0]), float(item[1])))
    return pairs


async def _load_contours(
    session: AsyncSession, crossing_point_id: int, direction
) -> tuple[list[tuple[float, float]] | None, list[tuple[float, float]] | None]:
    result = await session.execute(
        select(CheckpointContour).where(
            CheckpointContour.crossing_point_id == crossing_point_id,
            CheckpointContour.direction == direction,
        )
    )
    zone_poly: list[tuple[float, float]] | None = None
    exit_poly: list[tuple[float, float]] | None = None
    for contour in result.scalars():
        pairs = _polygon_pairs(contour.polygon)
        if contour.kind == "zone":
            zone_poly = pairs
        elif contour.kind == "exit":
            exit_poly = pairs
    return zone_poly, exit_poly


async def _last_trip_points(
    session: AsyncSession, trip_id: int, limit: int = _CONSECUTIVE_POINTS
) -> list[TripPoint]:
    result = await session.execute(
        select(TripPoint)
        .where(TripPoint.trip_id == trip_id)
        .order_by(TripPoint.recorded_at.desc())
        .limit(limit)
    )
    points = list(result.scalars())
    points.reverse()
    return points


async def _apply_geofence_stamps(session: AsyncSession, trip: Trip, now: datetime) -> bool:
    """Return True if trip was completed via GPS exit."""
    zone_poly, exit_poly = await _load_contours(
        session, trip.crossing_point_id, trip.direction
    )
    points = await _last_trip_points(session, trip.id)
    if len(points) < _CONSECUTIVE_POINTS:
        return False

    if zone_poly is not None and trip.zone_at is None:
        zone_flags = [
            point_in_polygon(p.latitude, p.longitude, zone_poly) for p in points
        ]
        if consecutive_inside(zone_flags, _CONSECUTIVE_POINTS):
            trip.zone_at = points[-1].recorded_at
            trip.updated_at = now

    if exit_poly is not None and trip.call_confirmed and trip.exited_at is None:
        exit_flags = [
            point_in_polygon(p.latitude, p.longitude, exit_poly) for p in points
        ]
        if consecutive_inside(exit_flags, _CONSECUTIVE_POINTS):
            trip.exited_at = points[-1].recorded_at
            trip.status = TripStatus.COMPLETED
            trip.updated_at = now
            await delete_trip_points(session, trip.id)
            return True
    return False


async def _maybe_nudge_stale_location(
    session: AsyncSession,
    trip: Trip,
    now: datetime,
    send_nudge: LocationNudgeSender,
) -> None:
    result = await session.execute(
        select(TripPoint)
        .where(TripPoint.trip_id == trip.id)
        .order_by(TripPoint.recorded_at.desc())
        .limit(1)
    )
    latest = result.scalar_one_or_none()
    if latest is None:
        return
    recorded = latest.recorded_at
    if recorded.tzinfo is None:
        recorded = recorded.replace(tzinfo=timezone.utc)
    if now - recorded < _STALE_LOCATION:
        return
    last_nudge = trip.last_location_nudge_at
    if last_nudge is not None:
        if last_nudge.tzinfo is None:
            last_nudge = last_nudge.replace(tzinfo=timezone.utc)
        if now - last_nudge < _NUDGE_COOLDOWN:
            return
    user = await session.get(User, trip.user_id)
    if user is None:
        return
    await send_nudge(user.telegram_id)
    trip.last_location_nudge_at = now
    await session.flush()


async def process_open_trips(
    session: AsyncSession,
    send_call_prompt: CallPromptSender,
    *,
    send_gps_completed: TripGpsCompletedSender | None = None,
    send_location_nudge: LocationNudgeSender | None = None,
) -> None:
    now = datetime.now(timezone.utc)

    result = await session.execute(select(Trip).where(Trip.status == TripStatus.OPEN))
    open_trips = list(result.scalars().all())
    if not open_trips:
        return

    stale_cutoff = now - _STALE_AFTER
    for trip in open_trips:
        created = trip.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if trip.exited_at is None and created < stale_cutoff:
            trip.status = TripStatus.ABANDONED
            trip.updated_at = now
            await delete_trip_points(session, trip.id)

    open_trips = [t for t in open_trips if t.status == TripStatus.OPEN]

    for trip in open_trips:
        completed = await _apply_geofence_stamps(session, trip, now)
        if completed and send_gps_completed is not None:
            point = await session.get(CrossingPoint, trip.crossing_point_id)
            user = await session.get(User, trip.user_id)
            if point is not None and user is not None:
                stats_result = await session.execute(
                    select(Trip).where(
                        Trip.crossing_point_id == trip.crossing_point_id,
                        Trip.status == TripStatus.COMPLETED,
                    )
                )
                stats_line = format_passage_stats_line(
                    list(stats_result.scalars().all()), now=now
                )
                await send_gps_completed(user.telegram_id, trip, point, stats_line)

    if send_location_nudge is not None:
        for trip in open_trips:
            if trip.status != TripStatus.OPEN:
                continue
            await _maybe_nudge_stale_location(session, trip, now, send_location_nudge)

    pending_prompt = [t for t in open_trips if not t.call_confirmed and not t.call_prompted]
    if pending_prompt:
        lookup_by_plate: dict[str, PlateLookup] = {}
        plates = {t.plate for t in pending_prompt}
        for plate in plates:
            lookup_by_plate[plate] = await fetch_plate_lookup(plate)

        for trip in pending_prompt:
            if trip.status != TripStatus.OPEN:
                continue
            lookup = lookup_by_plate[trip.plate]
            if lookup.status != "found" or not lookup.called:
                continue
            user = await session.get(User, trip.user_id)
            if user is None:
                continue
            await send_call_prompt(user.telegram_id, trip)
            trip.call_prompted = True
            await session.flush()

    await session.commit()
