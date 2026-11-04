from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from app.scraper.checkpoint_brief import format_checkpoint_brief, parse_checkpoint_brief

SUMMARY_FULL = {
    "waiting": 12,
    "calledH24": 500,
    "regH24": 114,
    "regH1": 3,
    "calledH1": 7,
    "waitNow": {
        "p10": 1_700_000_000_000,
        "p50": 1_700_000_600_000,
        "p90": 1_700_001_200_000,
        "waitMin": 23,
        "waiting": 12,
    },
}

ANALYTICS_FULL = {
    "data": [
        {
            "ts": 1_700_000_000_000,
            "called": 0,
            "waitAvg": None,
            "annulled": 0,
        },
        {
            "ts": 1_700_003_600_000,
            "called": 18,
            "waitAvg": 325,
            "annulled": 4,
        },
    ]
}


def test_parse_full_payload_and_format_numbers():
    brief = parse_checkpoint_brief(SUMMARY_FULL, ANALYTICS_FULL)
    assert brief is not None
    assert brief.waiting == 12
    assert brief.reg_h24 == 114
    assert brief.called_h24 == 500
    assert brief.reg_h1 == 3
    assert brief.called_h1 == 7
    assert brief.wait_min == 23
    assert brief.flow_called_last_hour == 18
    assert brief.flow_wait_avg_last_hour == 325
    assert brief.flow_annulled_last_hour == 4

    text = format_checkpoint_brief(brief)
    assert "12" in text
    assert "114" in text
    assert "500" in text
    assert "3" in text
    assert "7" in text
    assert "23" in text
    assert "18" in text
    assert "325" in text
    assert "4" in text

    p10 = datetime.fromtimestamp(1_700_000_000_000 / 1000, tz=ZoneInfo("Europe/Minsk")).strftime(
        "%H:%M"
    )
    p90 = datetime.fromtimestamp(1_700_001_200_000 / 1000, tz=ZoneInfo("Europe/Minsk")).strftime(
        "%H:%M"
    )
    assert f"{p10}–{p90}" in text


def test_missing_wait_now_still_returns_brief():
    summary = {
        "waiting": 5,
        "calledH24": 10,
        "regH24": 8,
        "regH1": 1,
        "calledH1": 2,
    }
    brief = parse_checkpoint_brief(summary, {"data": []})
    assert brief is not None
    assert brief.waiting == 5
    assert brief.wait_min is None
    assert brief.wait_p10_ms is None
    assert brief.flow_called_last_hour == 0

    text = format_checkpoint_brief(brief)
    assert "5" in text
    assert "Прогноз ожидания" not in text


def test_garbage_summary_returns_none():
    assert parse_checkpoint_brief(None, ANALYTICS_FULL) is None
    assert parse_checkpoint_brief([], ANALYTICS_FULL) is None
    assert parse_checkpoint_brief({"waiting": "many"}, ANALYTICS_FULL) is None
