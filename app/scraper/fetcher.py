"""HTTP client for the GPK source page."""

from __future__ import annotations

import httpx

from app.scraper.headers import USER_AGENT

_HEADERS = {
    "User-Agent": USER_AGENT,
}

_TIMEOUT = httpx.Timeout(20.0, connect=10.0)


async def fetch_gpk_html(url: str) -> str:
    async with httpx.AsyncClient(headers=_HEADERS, timeout=_TIMEOUT, follow_redirects=True) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.text
