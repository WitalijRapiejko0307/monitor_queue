"""Free plate-queue watch: /plate command and acknowledge callbacks."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import CrossingPoint, EventType, PlateWatch, SubscriptionStatus, User
from app.domain.plate import PLATE_INPUT_HINT, normalize_plate
from app.logging.events import log_event
from app.scraper.checkpoint_brief import (
    BRIEF_UNAVAILABLE,
    fetch_checkpoint_brief,
    format_checkpoint_brief,
)
from app.scraper.plate_lookup import fetch_plate_lookup

router = Router(name="plate_watch")
logger = logging.getLogger(__name__)

_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


async def _get_or_create_user(session: AsyncSession, telegram_id: int) -> User:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(telegram_id=telegram_id)
        session.add(user)
        await session.flush()
        await session.commit()
    return user


def _points_keyboard(points: list[CrossingPoint]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=p.name, callback_data=f"plate_point:{p.id}")] for p in points
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _cancel_previous_plate_watches(
    session: AsyncSession, user_id: int
) -> bool:
    result = await session.execute(
        select(PlateWatch).where(
            PlateWatch.user_id == user_id,
            PlateWatch.status.in_(
                (SubscriptionStatus.ACTIVE, SubscriptionStatus.ALERTING)
            ),
        )
    )
    previous = list(result.scalars().all())
    if not previous:
        return False
    for watch in previous:
        watch.status = SubscriptionStatus.CANCELLED
    await session.flush()
    return True


@router.message(Command("plate"))
async def cmd_plate(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    user = await _get_or_create_user(session, message.from_user.id)
    replaced = await _cancel_previous_plate_watches(session, user.id)
    await session.commit()

    result = await session.execute(
        select(CrossingPoint).where(CrossingPoint.is_active_for_sale == True)  # noqa: E712
    )
    points = list(result.scalars().all())
    if not points:
        await message.answer("Список пунктов пропуска пока не настроен. Загляните позже.")
        return

    intro = "Выберите пункт пропуска (направление — выезд из РБ):"
    if replaced:
        intro = (
            "Предыдущее наблюдение по номеру заменено новым.\n\n" + intro
        )
    await state.set_state("plate_choosing_point")
    await message.answer(intro, reply_markup=_points_keyboard(points))


@router.callback_query(F.data.startswith("plate_point:"))
async def on_plate_point_chosen(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    if await state.get_state() != "plate_choosing_point":
        await callback.answer("Сначала отправьте /plate.", show_alert=True)
        return
    point_id = int(callback.data.split(":", 1)[1])
    point = await session.get(CrossingPoint, point_id)
    if point is None:
        await callback.answer("Пункт не найден, попробуйте снова.", show_alert=True)
        return
    await state.update_data(point_id=point.id, point_name=point.name)
    await state.set_state("plate_entering_plate")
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
    await callback.message.edit_text(
        f"Пункт: {point.name}\n\n{PLATE_INPUT_HINT}"
    )


@router.message(F.text, F.state("plate_entering_plate"))
async def on_plate_entered(message: Message, state: FSMContext) -> None:
    plate = normalize_plate(message.text or "")
    if plate is None:
        await message.answer(PLATE_INPUT_HINT)
        return

    lookup = await fetch_plate_lookup(plate)
    if lookup.status == "not_found":
        await message.answer(
            "По этому номеру сейчас нет активной регистрации в очереди. "
            "Номер появляется в системе через 1–2 минуты после регистрации. "
            "Попробуйте снова чуть позже."
        )
        return
    if lookup.status == "error":
        await message.answer(
            "Сейчас не удалось проверить номер. Попробуйте ещё раз через минуту."
        )
        return

    if lookup.called and lookup.position is None:
        place_text = "Сейчас: уже вызван."
    elif lookup.position is not None:
        place_text = f"Сейчас: место в очереди № {lookup.position}."
    else:
        place_text = "Сейчас: номер в очереди."

    await state.update_data(plate=plate)
    await state.set_state("plate_choosing_threshold")
    await message.answer(
        f"{place_text}\n\n"
        "С какого места в очереди писать? Когда ваше место станет этим или ближе к вызову, "
        "пришлю сообщение.\n"
        "Отправьте целое число от 1."
    )


@router.message(F.text.regexp(r"^\d{1,4}$"), F.state("plate_choosing_threshold"))
async def on_plate_threshold_entered(message: Message, state: FSMContext) -> None:
    threshold = int(message.text.strip())
    if threshold < 1:
        await message.answer("Нужно число от 1.")
        return
    await state.update_data(threshold=threshold)
    await state.set_state("plate_choosing_departure_time")
    await message.answer(
        "Во сколько планируете выезжать? Напишите время в формате ЧЧ:ММ (например, 05:00).\n"
        "Если это время уже прошло сегодня — буду считать, что это завтра утром."
    )


@router.message(F.text.regexp(_TIME_RE.pattern), F.state("plate_choosing_departure_time"))
async def on_plate_departure_time_entered(
    message: Message, state: FSMContext, session: AsyncSession
) -> None:
    match = _TIME_RE.match(message.text.strip())
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        await message.answer("Похоже, время указано неверно. Формат ЧЧ:ММ, например 05:00.")
        return

    now = datetime.now(ZoneInfo(settings.timezone))
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)

    data = await state.get_data()
    user = await _get_or_create_user(session, message.from_user.id)

    watch = PlateWatch(
        user_id=user.id,
        crossing_point_id=data["point_id"],
        plate=data["plate"],
        threshold=data["threshold"],
        window_start=now,
        window_end=candidate,
        status=SubscriptionStatus.ACTIVE,
    )
    session.add(watch)
    await session.flush()
    await session.commit()
    await state.clear()

    interval = settings.fetch_interval_minutes
    await message.answer(
        f"Наблюдение за номером {watch.plate} запущено.\n"
        f"Проверка каждые {interval} минут. Напишу, когда место в очереди "
        f"станет {watch.threshold} или ближе к вызову.\n"
        f"Слежу до {watch.window_end.strftime('%d.%m %H:%M')}."
    )


@router.callback_query(F.data.startswith("plate_ack:"))
async def on_plate_alert_accepted(callback: CallbackQuery, session: AsyncSession) -> None:
    watch_id = int(callback.data.split(":", 1)[1])
    watch = await session.get(PlateWatch, watch_id)
    user = await _get_or_create_user(session, callback.from_user.id)
    if watch is None or watch.user_id != user.id:
        await callback.answer("Это наблюдение вам не принадлежит.", show_alert=True)
        return
    if watch.status != SubscriptionStatus.ALERTING:
        await callback.answer("Напоминания уже остановлены.")
        return

    watch.status = SubscriptionStatus.FULFILLED
    await log_event(
        session,
        EventType.NOTIFICATION_ACKNOWLEDGED,
        telegram_id=user.telegram_id,
        payload={"plate_watch_id": watch.id},
        commit=False,
    )
    await session.commit()
    if callback.message is not None:
        await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("Принято. Напоминания остановлены.")


@router.callback_query(F.data.startswith("plate_outage_ack:"))
async def on_plate_outage_acknowledged(callback: CallbackQuery, session: AsyncSession) -> None:
    watch_id = int(callback.data.split(":", 1)[1])
    watch = await session.get(PlateWatch, watch_id)
    user = await _get_or_create_user(session, callback.from_user.id)
    if watch is None or watch.user_id != user.id:
        await callback.answer("Это наблюдение вам не принадлежит.", show_alert=True)
        return

    watch.consecutive_failures = 0
    watch.outage_alert_active = False
    await log_event(
        session,
        EventType.NOTIFICATION_ACKNOWLEDGED,
        telegram_id=user.telegram_id,
        payload={"plate_watch_id": watch.id, "outage": True},
        commit=False,
    )
    await session.commit()
    if callback.message is not None:
        await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("Принято. Напоминания о сбое данных остановлены.")
