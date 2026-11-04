"""Manual border trip: /trip command and stamp callbacks."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import CrossingPoint, Direction, Trip, TripStatus, User
from app.domain.trip_points import delete_trip_points
from app.domain.trip_processor import GPS_EXIT_EXTRA, LOCATION_NUDGE_TEXT
from app.domain.plate import PLATE_INPUT_HINT, normalize_plate
from app.domain.trip_stats import format_passage_stats_line
from app.scraper.checkpoint_brief import (
    BRIEF_UNAVAILABLE,
    fetch_checkpoint_brief,
    format_checkpoint_brief,
)
from app.scraper.plate_lookup import fetch_plate_lookup

router = Router(name="trip")
logger = logging.getLogger(__name__)

TRIP_LOCATION_HELP = (
    "Геопозиция необязательна. Она нужна только чтобы отметить въезд в зону "
    "этого перехода и выезд с него, пока поездка открыта. Включите в этом чате "
    "«Транслировать геопозицию» сами: бот не может запросить её кнопкой. "
    "Остановить можно в любой момент, кнопки меток при этом работают. "
    "Точки удаляются, когда поездка закрывается. В статистике остаются пункт, "
    "направление и три времени, не маршрут."
)
TRIP_LOCATION_FIRST_POINT = (
    "Смотрю только зону этого перехода. После выезда точки удалю."
)
TRIP_LOCATION_NO_OPEN = (
    "Геопозиция учитывается только во время открытой поездки. Команда /trip."
)


async def _get_or_create_user(session: AsyncSession, telegram_id: int) -> User:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(telegram_id=telegram_id)
        session.add(user)
        await session.flush()
        await session.commit()
    return user


def _direction_label(direction: Direction) -> str:
    return "выезд из РБ" if direction == Direction.EXIT_BY else "въезд в РБ"


def _direction_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Выезд из РБ", callback_data="trip_dir:exit_by")],
            [InlineKeyboardButton(text="Въезд в РБ", callback_data="trip_dir:entry_by")],
        ]
    )


def _points_keyboard(points: list[CrossingPoint]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=p.name, callback_data=f"trip_point:{p.id}")] for p in points
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _format_stamp(dt: datetime | None, tz: ZoneInfo) -> str:
    if dt is None:
        return "—"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz).strftime("%H:%M")


def build_trip_timeline_text(trip: Trip, tz: ZoneInfo) -> str:
    lines = [
        f"В зоне: {_format_stamp(trip.zone_at, tz)}",
        f"Вызов: {_format_stamp(trip.called_at, tz)}",
        f"Выезд: {_format_stamp(trip.exited_at, tz)}",
    ]
    if trip.zone_at and trip.called_at and trip.exited_at:
        if trip.zone_at <= trip.called_at:
            wait_min = int((trip.called_at - trip.zone_at).total_seconds() // 60)
            lines.append(f"ожидание вызова: {wait_min} мин")
        if trip.called_at <= trip.exited_at:
            passage_min = int((trip.exited_at - trip.called_at).total_seconds() // 60)
            lines.append(f"прохождение: {passage_min} мин")
        if trip.zone_at <= trip.exited_at:
            total_min = int((trip.exited_at - trip.zone_at).total_seconds() // 60)
            lines.append(f"вся поездка: {total_min} мин")
    return "\n".join(lines)


def build_trip_completion_text(
    trip: Trip, point_name: str, tz: ZoneInfo, stats_line: str | None = None
) -> str:
    text = build_trip_status_text(trip, point_name, tz)
    text += "\n\nПоездка завершена."
    if stats_line:
        text += f"\n{stats_line}"
    return text


def build_trip_status_text(trip: Trip, point_name: str, tz: ZoneInfo) -> str:
    header = (
        f"Пункт: {point_name}\n"
        f"Направление: {_direction_label(trip.direction)}\n"
        f"Номер: {trip.plate}\n\n"
    )
    return header + build_trip_timeline_text(trip, tz)


def build_trip_keyboard(trip: Trip) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if trip.zone_at is None:
        rows.append(
            [InlineKeyboardButton(text="Встал в зону", callback_data=f"trip_zone:{trip.id}")]
        )
    if not trip.call_confirmed:
        rows.append(
            [InlineKeyboardButton(text="Меня вызвали", callback_data=f"trip_called:{trip.id}")]
        )
    if trip.call_confirmed and trip.exited_at is None:
        rows.append(
            [InlineKeyboardButton(text="Выехал", callback_data=f"trip_exit:{trip.id}")]
        )
    rows.append(
        [InlineKeyboardButton(text="Закрыть поездку", callback_data=f"trip_abandon:{trip.id}")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _abandon_open_trips(session: AsyncSession, user_id: int) -> None:
    result = await session.execute(
        select(Trip).where(Trip.user_id == user_id, Trip.status == TripStatus.OPEN)
    )
    for trip in result.scalars():
        trip.status = TripStatus.ABANDONED
        await delete_trip_points(session, trip.id)
    await session.flush()


async def _send_call_suggestion(
    bot: Bot, chat_id: int, trip_id: int
) -> None:
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Да, вызвали", callback_data=f"trip_called_yes:{trip_id}"
                )
            ]
        ]
    )
    await bot.send_message(
        chat_id,
        "Похоже, вас уже вызвали. Подтвердите.",
        reply_markup=keyboard,
    )


async def send_trip_call_prompt(bot: Bot, telegram_id: int, trip: Trip) -> None:
    await _send_call_suggestion(bot, telegram_id, trip.id)


async def send_trip_gps_completion(
    bot: Bot,
    telegram_id: int,
    trip: Trip,
    point: CrossingPoint,
    stats_line: str | None,
) -> None:
    tz = ZoneInfo(settings.timezone)
    text = build_trip_completion_text(trip, point.name, tz, stats_line)
    text += f"\n{GPS_EXIT_EXTRA}"
    await bot.send_message(telegram_id, text)


async def send_trip_location_nudge(bot: Bot, telegram_id: int) -> None:
    await bot.send_message(telegram_id, LOCATION_NUDGE_TEXT)


async def _refresh_trip_message(
    callback: CallbackQuery, trip: Trip, point_name: str
) -> None:
    if callback.message is None:
        return
    tz = ZoneInfo(settings.timezone)
    text = build_trip_status_text(trip, point_name, tz)
    markup = build_trip_keyboard(trip) if trip.status == TripStatus.OPEN else None
    await callback.message.edit_text(text, reply_markup=markup)


async def _load_owned_trip(
    session: AsyncSession, telegram_id: int, trip_id: int
) -> tuple[User, Trip, CrossingPoint] | None:
    user = await _get_or_create_user(session, telegram_id)
    trip = await session.get(Trip, trip_id)
    if trip is None or trip.user_id != user.id:
        return None
    point = await session.get(CrossingPoint, trip.crossing_point_id)
    if point is None:
        return None
    return user, trip, point


@router.message(Command("trip"))
async def cmd_trip(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state("trip_choosing_direction")
    await message.answer(
        "Выберите направление:",
        reply_markup=_direction_keyboard(),
    )


@router.callback_query(F.data.startswith("trip_dir:"))
async def on_trip_direction_chosen(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    if await state.get_state() != "trip_choosing_direction":
        await callback.answer("Сначала отправьте /trip.", show_alert=True)
        return
    raw = callback.data.split(":", 1)[1]
    direction = Direction.EXIT_BY if raw == "exit_by" else Direction.ENTRY_BY
    await state.update_data(direction=direction.value)
    await callback.answer()

    result = await session.execute(
        select(CrossingPoint).where(CrossingPoint.is_active_for_sale == True)  # noqa: E712
    )
    points = list(result.scalars().all())
    if not points:
        await callback.message.answer("Список пунктов пропуска пока не настроен. Загляните позже.")
        await state.clear()
        return

    await state.set_state("trip_choosing_point")
    if callback.message is not None:
        await callback.message.edit_text(
            "Выберите пункт пропуска:",
            reply_markup=_points_keyboard(points),
        )


@router.callback_query(F.data.startswith("trip_point:"))
async def on_trip_point_chosen(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    if await state.get_state() != "trip_choosing_point":
        await callback.answer("Сначала отправьте /trip.", show_alert=True)
        return
    point_id = int(callback.data.split(":", 1)[1])
    point = await session.get(CrossingPoint, point_id)
    if point is None:
        await callback.answer("Пункт не найден, попробуйте снова.", show_alert=True)
        return
    await state.update_data(point_id=point.id, point_name=point.name)
    await state.set_state("trip_entering_plate")
    await callback.answer()
    brief = None
    try:
        brief = await fetch_checkpoint_brief(point.slug)
    except Exception:
        logger.exception("checkpoint brief fetch failed for slug=%s", point.slug)
    if brief is not None:
        await callback.message.answer(
            "Легковые, электронная очередь.\n" + format_checkpoint_brief(brief)
        )
    else:
        await callback.message.answer(BRIEF_UNAVAILABLE)
    await callback.message.edit_text(f"Пункт: {point.name}\n\n{PLATE_INPUT_HINT}")


@router.message(F.text, F.state("trip_entering_plate"))
async def on_trip_plate_entered(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot
) -> None:
    plate = normalize_plate(message.text or "")
    if plate is None:
        await message.answer(PLATE_INPUT_HINT)
        return

    data = await state.get_data()
    direction = (
        Direction.EXIT_BY
        if data.get("direction") == Direction.EXIT_BY.value
        else Direction.ENTRY_BY
    )
    user = await _get_or_create_user(session, message.from_user.id)
    await _abandon_open_trips(session, user.id)

    trip = Trip(
        user_id=user.id,
        crossing_point_id=data["point_id"],
        direction=direction,
        plate=plate,
        status=TripStatus.OPEN,
    )
    session.add(trip)
    await session.flush()
    await session.commit()
    await state.clear()

    tz = ZoneInfo(settings.timezone)
    point_name = data["point_name"]
    text = build_trip_status_text(trip, point_name, tz)
    text += f"\n\n{TRIP_LOCATION_HELP}"
    await message.answer(text, reply_markup=build_trip_keyboard(trip))

    lookup = await fetch_plate_lookup(plate)
    if lookup.status == "found" and lookup.called and not trip.call_confirmed:
        await _send_call_suggestion(bot, message.chat.id, trip.id)


async def _confirm_call(
    session: AsyncSession,
    callback: CallbackQuery,
    trip: Trip,
    point: CrossingPoint,
) -> None:
    now = datetime.now(timezone.utc)
    if trip.called_at is None:
        trip.called_at = now
    trip.call_confirmed = True
    trip.updated_at = now
    await session.commit()
    await callback.answer("Вызов отмечен.")
    await _refresh_trip_message(callback, trip, point.name)


@router.callback_query(F.data.startswith("trip_zone:"))
async def on_trip_zone(callback: CallbackQuery, session: AsyncSession) -> None:
    trip_id = int(callback.data.split(":", 1)[1])
    loaded = await _load_owned_trip(session, callback.from_user.id, trip_id)
    if loaded is None:
        await callback.answer("Поездка не найдена.", show_alert=True)
        return
    _user, trip, point = loaded
    if trip.status != TripStatus.OPEN:
        await callback.answer("Поездка уже закрыта.")
        return
    if trip.zone_at is not None:
        await callback.answer()
        return
    trip.zone_at = datetime.now(timezone.utc)
    trip.updated_at = trip.zone_at
    await session.commit()
    await callback.answer("В зоне.")
    await _refresh_trip_message(callback, trip, point.name)


@router.callback_query(F.data.startswith("trip_called:"))
async def on_trip_called(callback: CallbackQuery, session: AsyncSession) -> None:
    trip_id = int(callback.data.split(":", 1)[1])
    loaded = await _load_owned_trip(session, callback.from_user.id, trip_id)
    if loaded is None:
        await callback.answer("Поездка не найдена.", show_alert=True)
        return
    _user, trip, point = loaded
    if trip.status != TripStatus.OPEN or trip.call_confirmed:
        await callback.answer()
        return
    await _confirm_call(session, callback, trip, point)


@router.callback_query(F.data.startswith("trip_called_yes:"))
async def on_trip_called_yes(callback: CallbackQuery, session: AsyncSession) -> None:
    trip_id = int(callback.data.split(":", 1)[1])
    loaded = await _load_owned_trip(session, callback.from_user.id, trip_id)
    if loaded is None:
        await callback.answer("Поездка не найдена.", show_alert=True)
        return
    _user, trip, point = loaded
    if trip.status != TripStatus.OPEN or trip.call_confirmed:
        await callback.answer()
        return
    await _confirm_call(session, callback, trip, point)


@router.callback_query(F.data.startswith("trip_exit:"))
async def on_trip_exit(callback: CallbackQuery, session: AsyncSession) -> None:
    trip_id = int(callback.data.split(":", 1)[1])
    loaded = await _load_owned_trip(session, callback.from_user.id, trip_id)
    if loaded is None:
        await callback.answer("Поездка не найдена.", show_alert=True)
        return
    _user, trip, point = loaded
    if trip.status != TripStatus.OPEN or not trip.call_confirmed:
        await callback.answer("Сначала отметьте вызов.", show_alert=True)
        return
    if trip.exited_at is not None:
        await callback.answer()
        return

    now = datetime.now(timezone.utc)
    trip.exited_at = now
    trip.status = TripStatus.COMPLETED
    trip.updated_at = now
    await delete_trip_points(session, trip.id)
    await session.flush()

    stats_result = await session.execute(
        select(Trip).where(
            Trip.crossing_point_id == trip.crossing_point_id,
            Trip.status == TripStatus.COMPLETED,
        )
    )
    stats_trips = list(stats_result.scalars().all())
    stats_line = format_passage_stats_line(stats_trips, now=now)

    await session.commit()
    await callback.answer("Выезд отмечен.")

    tz = ZoneInfo(settings.timezone)
    text = build_trip_completion_text(trip, point.name, tz, stats_line)

    if callback.message is not None:
        await callback.message.edit_text(text, reply_markup=None)


@router.callback_query(F.data.startswith("trip_abandon:"))
async def on_trip_abandon(callback: CallbackQuery, session: AsyncSession) -> None:
    trip_id = int(callback.data.split(":", 1)[1])
    loaded = await _load_owned_trip(session, callback.from_user.id, trip_id)
    if loaded is None:
        await callback.answer("Поездка не найдена.", show_alert=True)
        return
    _user, trip, point = loaded
    if trip.status != TripStatus.OPEN:
        await callback.answer("Поездка уже закрыта.")
        return
    trip.status = TripStatus.ABANDONED
    trip.updated_at = datetime.now(timezone.utc)
    await delete_trip_points(session, trip.id)
    await session.commit()
    await callback.answer("Поездка закрыта.")
    if callback.message is not None:
        await callback.message.edit_text(
            f"Пункт: {point.name}\nПоездка закрыта без завершения.",
            reply_markup=None,
        )
