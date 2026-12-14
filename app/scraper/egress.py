"""Outbound IP of this host, for diagnosing IP-based blocking by the border API."""

from __future__ import annotations

import httpx


async def get_egress_ip() -> str:
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0)) as client:
            response = await client.get("https://api.ipify.org")
            return response.text.strip()
    except Exception as exc:  # noqa: BLE001
        return f"unknown ({type(exc).__name__})"
