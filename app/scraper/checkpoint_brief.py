"""Border checkpoint summary for user-facing brief messages.

JSON payloads are fetched from kogda.by border data endpoints (summary + analytics).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from app.scraper.headers import USER_AGENT

BRIEF_UNAVAILABLE = "Сейчас нет свежей сводки по этому пункту."

# Our DB slugs -> remote checkpoint slugs on kogda.by
OUR_SLUG_TO_REMOTE: dict[str, str] = {
    "benekainys": "benyakoni",
    "berestovitsa": "berestovitsa",
    "brest": "brest",
    "bruzgi": "bruzgi",
    "grigorov": "grigorovshchina",
    "stone_log": "kamenny_log",
    "kozlovichi": "kozlovichi",
    "urbana": "urbany",
    "kotlovka": "kotlovka",
}

_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json",
}
_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
_MINSK = ZoneInfo("Europe/Minsk")
_DATA_BASE = "https://kogda.by/border/data"


@dataclass(frozen=True)
class CheckpointBrief:
    waiting: int
    reg_h24: int
    reg_h1: int
    called_h24: int
    called_h1: int
    wait_min: int | None
    wait_p10_ms: int | None
    wait_p90_ms: int | None
    flow_called_last_hour: int
    flow_wait_avg_last_hour: int | None
    flow_annulled_last_hour: int


def _int_field(payload: dict, key: str, default: int = 0) -> int:
    value = payload.get(key, default)
    if value is None:
        return default
    return int(value)


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_checkpoint_brief(summary: object, analytics: object) -> CheckpointBrief | None:
    if not isinstance(summary, dict):
        return None
    try:
        waiting = _int_field(summary, "waiting")
        reg_h24 = _int_field(summary, "regH24")
        reg_h1 = _int_field(summary, "regH1")
        called_h24 = _int_field(summary, "calledH24")
        called_h1 = _int_field(summary, "calledH1")
    except (TypeError, ValueError):
        return None

    wait_min: int | None = None
    wait_p10_ms: int | None = None
    wait_p90_ms: int | None = None
    wait_now = summary.get("waitNow")
    if isinstance(wait_now, dict):
        wait_min = _optional_int(wait_now.get("waitMin"))
        wait_p10_ms = _optional_int(wait_now.get("p10"))
        wait_p90_ms = _optional_int(wait_now.get("p90"))

    flow_called = 0
    flow_wait_avg: int | None = None
    flow_annulled = 0
    if isinstance(analytics, dict):
        data = analytics.get("data")
        if isinstance(data, list) and data:
            last = data[-1]
            if isinstance(last, dict):
                try:
                    flow_called = _int_field(last, "called")
                    flow_annulled = _int_field(last, "annulled")
                    flow_wait_avg = _optional_int(last.get("waitAvg"))
                except (TypeError, ValueError):
                    pass

    return CheckpointBrief(
        waiting=waiting,
        reg_h24=reg_h24,
        reg_h1=reg_h1,
        called_h24=called_h24,
        called_h1=called_h1,
        wait_min=wait_min,
        wait_p10_ms=wait_p10_ms,
        wait_p90_ms=wait_p90_ms,
        flow_called_last_hour=flow_called,
        flow_wait_avg_last_hour=flow_wait_avg,
        flow_annulled_last_hour=flow_annulled,
    )


def _minsk_hm(unix_ms: int) -> str:
    moment = datetime.fromtimestamp(unix_ms / 1000, tz=_MINSK)
    return moment.strftime("%H:%M")


def format_checkpoint_brief(brief: CheckpointBrief) -> str:
    lines: list[str] = [
        f"В очереди ожидают: {brief.waiting} легковых.",
    ]

    wait_parts: list[str] = []
    if brief.wait_min is not None:
        wait_parts.append(f"около {brief.wait_min} мин")
    if brief.wait_p10_ms is not None and brief.wait_p90_ms is not None:
        corridor = f"{_minsk_hm(brief.wait_p10_ms)}–{_minsk_hm(brief.wait_p90_ms)}"
        wait_parts.append(f"окно вызова {corridor} (время Минска)")
    if wait_parts:
        lines.append("Прогноз ожидания: " + "; ".join(wait_parts) + ".")

    lines.append(
        f"За 24 часа: регистраций {brief.reg_h24}, вызовов {brief.called_h24}."
    )
    lines.append(
        f"За последний час: регистраций {brief.reg_h1}, вызовов {brief.called_h1}."
    )

    avg_part = (
        f"{brief.flow_wait_avg_last_hour} мин"
        if brief.flow_wait_avg_last_hour is not None
        else "нет данных"
    )
    lines.append(
        "Поток за последний час: "
        f"вызвано {brief.flow_called_last_hour}, "
        f"среднее ожидание {avg_part}, "
        f"отмен {brief.flow_annulled_last_hour}."
    )

    return "\n".join(lines)


async def fetch_checkpoint_brief(our_slug: str) -> CheckpointBrief | None:
    remote_slug = OUR_SLUG_TO_REMOTE.get(our_slug)
    if remote_slug is None:
        return None

    summary_url = f"{_DATA_BASE}/{remote_slug}/summary?vehicle=car"
    analytics_url = (
        f"{_DATA_BASE}/{remote_slug}/analytics?vehicle=car&interval=60&period=24"
    )

    try:
        async with httpx.AsyncClient(
            headers=_HEADERS, timeout=_TIMEOUT, follow_redirects=True
        ) as client:
            summary_response, analytics_response = await client.get(summary_url), await client.get(
                analytics_url
            )
            summary_response.raise_for_status()
            analytics_response.raise_for_status()
            summary_payload = summary_response.json()
            analytics_payload = analytics_response.json()
    except (httpx.HTTPError, ValueError, TypeError):
        return None

    return parse_checkpoint_brief(summary_payload, analytics_payload)
