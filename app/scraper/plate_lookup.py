"""Electronic-queue lookup for a single vehicle plate (HTML page scrape)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

import httpx

from app.scraper.headers import USER_AGENT

PlateLookupStatus = Literal["found", "not_found", "error"]

_NOT_FOUND_PHRASE = "не найдена в очередях"

# Server-rendered position on the vehicle page; live updates use the same id (border.js set('posVal', …)).
_POS_VAL_ID = "posVal"
_CH_TRACK_ID = "chTrack"

_POS_VAL_BLOCK_RE = re.compile(
    r'id=["\']posVal["\'][^>]*>([^<]+)<',
    re.IGNORECASE,
)
_POS_VAL_RE = re.compile(r"№\s*(\d+)", re.IGNORECASE)
# Fallback when markup shifts but the statbar label remains (see border.css «сводка страницы машины»).
_POS_LABEL_RE = re.compile(
    r"позици(?:я|и)[^0-9]{0,40}№\s*(\d+)",
    re.IGNORECASE | re.DOTALL,
)
_CALLED_MARKERS = (
    re.compile(r'\bid=["\']corCur2["\'][^>]*>\s*вызван', re.IGNORECASE),
    re.compile(r'\bclass="[^"]*\bs-called\b', re.IGNORECASE),
    re.compile(r'"called"\s*:\s*true', re.IGNORECASE),
)

_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml",
}
_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
_VEHICLE_URL = "https://kogda.by/border/vehicle"


@dataclass(frozen=True)
class PlateLookup:
    status: PlateLookupStatus
    position: int | None = None
    called: bool = False


def parse_plate_lookup(html: str) -> PlateLookup:
    lowered = html.casefold()
    if _NOT_FOUND_PHRASE.casefold() in lowered:
        return PlateLookup(status="not_found")

    if not _looks_like_vehicle_page(html):
        return PlateLookup(status="error")

    called = _parse_called(html)
    position = _parse_position(html)
    if position is None and not called:
        return PlateLookup(status="error")

    return PlateLookup(status="found", position=position, called=called)


def _looks_like_vehicle_page(html: str) -> bool:
    if f'id="{_POS_VAL_ID}"' in html or f"id='{_POS_VAL_ID}'" in html:
        return True
    if f'id="{_CH_TRACK_ID}"' in html or f"id='{_CH_TRACK_ID}'" in html:
        return True
    return "statbar v2" in html


def _parse_position(html: str) -> int | None:
    block = _POS_VAL_BLOCK_RE.search(html)
    if block is not None:
        match = _POS_VAL_RE.search(block.group(1))
        if match:
            return int(match.group(1))

    label_match = _POS_LABEL_RE.search(html)
    if label_match:
        return int(label_match.group(1))

    return None


def _parse_called(html: str) -> bool:
    for pattern in _CALLED_MARKERS:
        if pattern.search(html):
            return True
    statbar_match = re.search(
        r'class=["\'][^"\']*statbar[^"\']*["\'][^>]*>(.*?)</div>\s*</div>',
        html,
        re.IGNORECASE | re.DOTALL,
    )
    if statbar_match and re.search(r"\bвызван[ао]?\b", statbar_match.group(1), re.IGNORECASE):
        return True
    return False


async def fetch_plate_lookup(plate: str) -> PlateLookup:
    url = f"{_VEHICLE_URL}?num={plate}"
    try:
        async with httpx.AsyncClient(headers=_HEADERS, timeout=_TIMEOUT, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
            html = response.text
    except httpx.HTTPError:
        return PlateLookup(status="error")
    return parse_plate_lookup(html)
