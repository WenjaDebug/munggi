"""Höflicher, robuster Client für die öffentliche SHAB-API des Amtsblattportals.

- Token-Bucket-Drosselung (Anfragen pro Sekunde) plus begrenzte Parallelität
- Wiederholung mit exponentiellem Backoff bei Netzwerkfehlern, 429 und 5xx
- Respektiert ``Retry-After`` und senkt die Rate automatisch, wenn der Server bremst
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass
from typing import Any

import httpx

from munggi.config import Settings

log = logging.getLogger(__name__)

API_PREFIX = "/api/v1"
RETRY_STATUS = {429, 500, 502, 503, 504}


class RateLimiter:
    """Einfacher asynchroner Token-Bucket. Die Rate kann zur Laufzeit gesenkt werden."""

    def __init__(self, rate_per_sec: float, min_rate: float = 0.5) -> None:
        self.rate = rate_per_sec
        self.min_rate = min_rate
        self._next_slot = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self._next_slot - now
            self._next_slot = max(now, self._next_slot) + 1.0 / self.rate
        if wait > 0:
            await asyncio.sleep(wait)

    def slow_down(self, factor: float = 0.5) -> None:
        new_rate = max(self.min_rate, self.rate * factor)
        if new_rate < self.rate:
            log.warning("Server bremst: Rate %.2f -> %.2f req/s", self.rate, new_rate)
        self.rate = new_rate


@dataclass
class ClientStats:
    requests: int = 0
    retries: int = 0
    throttled: int = 0
    errors: int = 0


class ShabClient:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.s = settings
        self.limiter = RateLimiter(settings.rate_per_sec)
        self.sem = asyncio.Semaphore(settings.concurrency)
        self.stats = ClientStats()
        self._http = httpx.AsyncClient(
            base_url=settings.base_url,
            headers={"User-Agent": settings.user_agent},
            timeout=settings.timeout_s,
            follow_redirects=True,
            limits=httpx.Limits(max_connections=settings.concurrency * 2),
            transport=transport,
        )

    async def __aenter__(self) -> ShabClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._http.aclose()

    async def _get(self, path: str, params: dict[str, Any] | None, accept: str) -> httpx.Response:
        delay = 1.0
        for attempt in range(self.s.max_retries + 1):
            await self.limiter.acquire()
            async with self.sem:
                self.stats.requests += 1
                try:
                    resp = await self._http.get(
                        API_PREFIX + path, params=params, headers={"Accept": accept}
                    )
                except httpx.TransportError as e:
                    resp = None
                    err: str = repr(e)
            if resp is not None and resp.status_code not in RETRY_STATUS:
                resp.raise_for_status()
                return resp
            if resp is not None:
                err = f"HTTP {resp.status_code}"
                if resp.status_code == 429:
                    self.stats.throttled += 1
                    self.limiter.slow_down()
                retry_after = resp.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    delay = max(delay, float(retry_after))
            if attempt == self.s.max_retries:
                break
            self.stats.retries += 1
            sleep = delay + random.uniform(0, delay / 2)
            log.info("Wiederhole %s in %.1fs (%s)", path, sleep, err)
            await asyncio.sleep(sleep)
            delay = min(delay * 2, 120)
        self.stats.errors += 1
        raise RuntimeError(f"GET {path} fehlgeschlagen nach {self.s.max_retries} Versuchen: {err}")

    async def list_publications(
        self,
        *,
        rubrics: list[str] | None = None,
        sub_rubrics: list[str] | None = None,
        date_start: str | None = None,
        date_end: str | None = None,
        page: int = 0,
        size: int | None = None,
    ) -> dict[str, Any]:
        """Eine Seite der Publikationsliste (nur Metadaten), als JSON."""
        params: list[tuple[str, Any]] = [("publicationStates", "PUBLISHED")]
        params += [("rubrics", r) for r in rubrics or []]
        params += [("subRubrics", r) for r in sub_rubrics or []]
        if date_start:
            params.append(("publicationDate.start", date_start))
        if date_end:
            params.append(("publicationDate.end", date_end))
        params += [("pageRequest.page", page), ("pageRequest.size", size or self.s.page_size)]
        resp = await self._get("/publications", params, "application/json")  # type: ignore[arg-type]
        return resp.json()

    async def publication_xml(self, publication_id: str) -> str:
        """Volltext einer Publikation als XML (strukturierter Export)."""
        resp = await self._get(f"/publications/{publication_id}/xml", None, "application/xml")
        return resp.text
