"""Async bi5 hour/day fetching with bounded concurrency and retries."""

from __future__ import annotations

import asyncio
import calendar
import logging
import random
from datetime import UTC, datetime, timedelta

import httpx

from scripts._dukascopy.codec import (
    Bar,
    aggregate_ticks_to_m1,
    build_hour_url,
    decompress_bi5,
    iter_ticks,
    price_divisor_for,
)

USER_AGENT = "jbacktest-v2-dukascopy-fetcher/1.0 (+https://datafeed.dukascopy.com)"
MAX_ATTEMPTS = 5
BACKOFF_BASE_S = 1.0
BACKOFF_CAP_S = 30.0

LOGGER = logging.getLogger(__name__)


def _backoff_delay(attempt: int) -> float:
    delay = min(BACKOFF_CAP_S, BACKOFF_BASE_S * (2 ** (attempt - 1)))
    return delay * random.uniform(0.5, 1.0)


async def _request_with_retries(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    url: str,
    failures: list[str] | None,
    not_found: list[str] | None,
) -> bytes | None:
    detail = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            async with sem:
                response = await client.get(url)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            detail = f"{type(exc).__name__}: {exc}"
        else:
            if response.status_code == 200:
                return response.content
            if response.status_code == 404:
                LOGGER.debug("404 (no data) for %s", url)
                if not_found is not None:
                    not_found.append(url)
                return None
            if response.status_code != 429 and not 500 <= response.status_code < 600:
                LOGGER.error("non-retryable HTTP %d for %s", response.status_code, url)
                if failures is not None:
                    failures.append(url)
                return None
            detail = f"HTTP {response.status_code}"
        if attempt < MAX_ATTEMPTS:
            delay = _backoff_delay(attempt)
            LOGGER.warning(
                "attempt %d/%d failed for %s (%s); retrying in %.2fs",
                attempt,
                MAX_ATTEMPTS,
                url,
                detail,
                delay,
            )
            await asyncio.sleep(delay)
        else:
            LOGGER.error("giving up on %s after %d attempts (%s)", url, MAX_ATTEMPTS, detail)
    if failures is not None:
        failures.append(url)
    return None


async def fetch_hour(
    client: httpx.AsyncClient, sem: asyncio.Semaphore, url: str
) -> bytes | None:
    """Fetch one hour's compressed payload; None on 404 or exhausted retries."""
    return await _request_with_retries(client, sem, url, None, None)


async def _hour_bars(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    symbol: str,
    hour_utc: datetime,
    failures: list[str] | None,
    not_found: list[str] | None,
) -> list[Bar]:
    url = build_hour_url(symbol, hour_utc)
    payload = await _request_with_retries(client, sem, url, failures, not_found)
    if payload is None:
        return []
    hour_start_ms = calendar.timegm(hour_utc.utctimetuple()) * 1000
    try:
        raw = decompress_bi5(payload)
        divisor = price_divisor_for(symbol)
        return aggregate_ticks_to_m1(iter_ticks(raw, hour_start_ms, divisor))
    except ValueError as exc:
        LOGGER.warning("skipping corrupt hour %s: %s", url, exc)
        if failures is not None:
            failures.append(url)
        return []


async def fetch_day_bars(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    symbol: str,
    day_utc: datetime,
    *,
    failures: list[str] | None = None,
    not_found: list[str] | None = None,
) -> list[Bar]:
    """Fetch all 24 hours concurrently, aggregating each hour inside its worker."""
    price_divisor_for(symbol)
    if day_utc.tzinfo is not None:
        day_utc = day_utc.astimezone(UTC)
    day_start = datetime(day_utc.year, day_utc.month, day_utc.day, tzinfo=UTC)
    hours = [day_start + timedelta(hours=hour) for hour in range(24)]
    results = await asyncio.gather(
        *(_hour_bars(client, sem, symbol, hour, failures, not_found) for hour in hours)
    )
    bars: list[Bar] = []
    for hour_bars in results:
        bars.extend(hour_bars)
    return bars
