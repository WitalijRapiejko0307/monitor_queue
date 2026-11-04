"""Acknowledge outage reminders without stopping threshold watching."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EventType, Subscription, User
from app.logging.events import log_event

router = Router(name="outage")


@router.callback_query(F.data.startswith("outage_ack:"))
async def on_outage_acknowledged(callback: CallbackQuery, session: AsyncSession) -> None:
    subscription_id = int(callback.data.split(":", 1)[1])
    subscription = await session.get(Subscription, subscription_id)
    user_result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = user_result.scalar_one_or_none()
    if subscription is None or user is None or subscription.user_id != user.id:
        await callback.answer("Это наблюдение вам не принадлежит.", show_alert=True)
        return

    subscription.consecutive_failures = 0
    subscription.outage_alert_active = False
    await log_event(
        session,
        EventType.NOTIFICATION_ACKNOWLEDGED,
        subscription_id=subscription.id,
        telegram_id=user.telegram_id,
        payload={"outage": True},
        commit=False,
    )
    await session.commit()
    if callback.message is not None:
        await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("Принято. Напоминания о сбое данных остановлены.")
