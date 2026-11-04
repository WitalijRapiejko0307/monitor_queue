"""Sending the "queue has formed" notification to the user."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.db.models import PlateWatch, QueueSnapshot, Subscription
from app.domain.rules import EvaluationResult
from app.scraper.plate_lookup import PlateLookup

logger = logging.getLogger(__name__)


def _ack_keyboard(subscription: Subscription) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Принято", callback_data=f"ack:{subscription.id}")]
        ]
    )


def _outage_ack_keyboard(subscription: Subscription) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Принято",
                    callback_data=f"outage_ack:{subscription.id}",
                )
            ]
        ]
    )


def build_outage_text(subscription: Subscription) -> str:
    direction_text = "выезд из РБ" if subscription.direction.value == "exit_by" else "въезд в РБ"
    vehicle_text = {"car": "легковой", "truck": "грузовой", "bus": "автобус"}[
        subscription.vehicle_type.value
    ]
    return (
        "Свежие данные по зоне ожидания не приходят уже три проверки подряд.\n"
        "Напоминания будут повторяться, пока не нажмёте «Принято».\n"
        "Само наблюдение порога продолжается.\n\n"
        f"Направление: {direction_text}, тип: {vehicle_text}."
    )


def build_notification_text(
    subscription: Subscription,
    result: EvaluationResult,
    snapshot: QueueSnapshot,
    *,
    reminder: bool = False,
) -> str:
    direction_text = "выезд из РБ" if subscription.direction.value == "exit_by" else "въезд в РБ"
    vehicle_text = {"car": "легковой", "truck": "грузовой", "bus": "автобус"}[
        subscription.vehicle_type.value
    ]
    count = result.numeric_value if result.numeric_value is not None else "нет свежих данных"
    if result.reason == "window_expired":
        return (
            f"Время выезда наступило, напоминания остановлены.\n"
            f"Направление: {direction_text}, тип: {vehicle_text}."
        )
    title = "Напоминание: очередь уже собралась, «Принято» ещё не нажато." if reminder else "🚦 Очередь собралась!"
    electronic_note = (
        "\n\nЧисло из зоны ожидания электронной очереди. "
        "Чтобы занять место, зарегистрируйтесь у оператора зоны.\n"
        "Нажмите «Принято», чтобы остановить напоминания."
    )
    return (
        f"{title}\n\n"
        f"Направление: {direction_text}\n"
        f"Тип транспорта: {vehicle_text}\n"
        f"Машин в очереди: {count} (порог был {subscription.threshold})\n"
        f"Время проверки: {snapshot.source_time_raw or 'неизвестно'}"
        f"{electronic_note}"
    )


def build_window_expired_text(subscription: Subscription) -> str:
    direction_text = "выезд из РБ" if subscription.direction.value == "exit_by" else "въезд в РБ"
    vehicle_text = {"car": "легковой", "truck": "грузовой", "bus": "автобус"}[
        subscription.vehicle_type.value
    ]
    return (
        f"По данным зоны ожидания очередь не собралась до указанного времени выезда.\n"
        f"Направление: {direction_text}, тип: {vehicle_text}, порог: {subscription.threshold}.\n"
        f"Наблюдение завершено, услуга оказана."
    )


async def send_queue_notification(
    bot: Bot,
    telegram_id: int,
    subscription: Subscription,
    result: EvaluationResult,
    snapshot: QueueSnapshot,
) -> tuple[bool, str | None]:
    reminder = subscription.status.value == "alerting" and result.reason != "window_expired"
    text = build_notification_text(subscription, result, snapshot, reminder=reminder)
    markup = None if result.reason == "window_expired" else _ack_keyboard(subscription)
    try:
        await bot.send_message(chat_id=telegram_id, text=text, reply_markup=markup)
        return True, None
    except TelegramAPIError as exc:
        logger.exception("Failed to send notification to %s", telegram_id)
        return False, str(exc)


async def send_window_expired_notice(bot: Bot, telegram_id: int, subscription: Subscription) -> None:
    try:
        await bot.send_message(chat_id=telegram_id, text=build_window_expired_text(subscription))
    except TelegramAPIError:
        logger.exception("Failed to send window-expired notice to %s", telegram_id)


async def send_outage_notification(
    bot: Bot,
    telegram_id: int,
    subscription: Subscription,
) -> tuple[bool, str | None]:
    text = build_outage_text(subscription)
    markup = _outage_ack_keyboard(subscription)
    try:
        await bot.send_message(chat_id=telegram_id, text=text, reply_markup=markup)
        return True, None
    except TelegramAPIError as exc:
        logger.exception("Failed to send outage notification to %s", telegram_id)
        return False, str(exc)


def _plate_ack_keyboard(watch: PlateWatch) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Принято", callback_data=f"plate_ack:{watch.id}")]
        ]
    )


def _plate_outage_ack_keyboard(watch: PlateWatch) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Принято",
                    callback_data=f"plate_outage_ack:{watch.id}",
                )
            ]
        ]
    )


def build_plate_alert_text(watch: PlateWatch, lookup: PlateLookup, *, reminder: bool) -> str:
    if lookup.called and lookup.position is None:
        place_line = "Вас вызвали"
    elif lookup.position is not None:
        place_line = f"Ваше место в очереди: {lookup.position}"
    else:
        place_line = "Ваше место в очереди: —"
    prefix = (
        "Напоминание: «Принято» ещё не нажато.\n\n" if reminder else ""
    )
    return (
        f"{prefix}{place_line}\n"
        f"Номер: {watch.plate}, порог: {watch.threshold}.\n"
        "Нажмите «Принято», чтобы остановить напоминания."
    )


def build_plate_outage_text(watch: PlateWatch) -> str:
    return (
        "Свежие данные по номеру не приходят уже три проверки подряд.\n"
        "Напоминания будут повторяться, пока не нажмёте «Принято».\n"
        "Само наблюдение места в очереди продолжается.\n\n"
        f"Номер: {watch.plate}."
    )


def build_plate_watch_ended_text(watch: PlateWatch) -> str:
    return (
        f"Время наблюдения за номером {watch.plate} истекло.\n"
        "Напоминания остановлены."
    )


async def send_plate_queue_notification(
    bot: Bot,
    telegram_id: int,
    watch: PlateWatch,
    lookup: PlateLookup,
) -> tuple[bool, str | None]:
    reminder = watch.status.value == "alerting"
    text = build_plate_alert_text(watch, lookup, reminder=reminder)
    markup = _plate_ack_keyboard(watch)
    try:
        await bot.send_message(chat_id=telegram_id, text=text, reply_markup=markup)
        return True, None
    except TelegramAPIError as exc:
        logger.exception("Failed to send plate notification to %s", telegram_id)
        return False, str(exc)


async def send_plate_outage_notification(
    bot: Bot,
    telegram_id: int,
    watch: PlateWatch,
) -> tuple[bool, str | None]:
    text = build_plate_outage_text(watch)
    markup = _plate_outage_ack_keyboard(watch)
    try:
        await bot.send_message(chat_id=telegram_id, text=text, reply_markup=markup)
        return True, None
    except TelegramAPIError as exc:
        logger.exception("Failed to send plate outage notification to %s", telegram_id)
        return False, str(exc)


async def send_plate_watch_expired_notice(
    bot: Bot, telegram_id: int, watch: PlateWatch
) -> None:
    try:
        await bot.send_message(
            chat_id=telegram_id, text=build_plate_watch_ended_text(watch)
        )
    except TelegramAPIError:
        logger.exception("Failed to send plate watch expired notice to %s", telegram_id)
