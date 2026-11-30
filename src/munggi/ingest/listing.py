"""Welle 1: Metadaten aller Meldungen einer Rubrik in Zeitfenstern laden.

Grosse Zeitfenster werden automatisch halbiert, bis sie unter ``max_window`` Treffer
fallen. So bleibt die Paginierung flach, und ein Abbruch kostet nur ein Fenster.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from typing import Any

from tqdm import tqdm

from munggi.ingest.client import ShabClient
from munggi.ingest.state import State

log = logging.getLogger(__name__)


def month_windows(start: date, end: date) -> list[tuple[date, date]]:
    """Kalendermonate von ``start`` bis ``end`` (beide inklusive)."""
    out: list[tuple[date, date]] = []
    cur = start.replace(day=1)
    while cur <= end:
        nxt = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
        out.append((max(cur, start), min(nxt - timedelta(days=1), end)))
        cur = nxt
    return out


def meta_to_row(item: dict[str, Any]) -> dict[str, Any]:
    """Ein Listeneintrag -> flache Zeile für die Tabelle ``publications``."""
    m = item.get("meta", item)
    title = m.get("title") or {}
    office = m.get("registrationOffice") or {}
    cantons = m.get("cantons")
    if isinstance(cantons, list):
        cantons = ",".join(cantons)
    pub_date = (m.get("publicationDate") or "")[:10] or None
    return {
        "id": m["id"],
        "rubric": m.get("rubric"),
        "sub_rubric": m.get("subRubric"),
        "pub_date": pub_date,
        "language": m.get("language"),
        "cantons": cantons,
        "title_de": title.get("de") or next(iter(title.values()), None),
        "office": office.get("displayName"),
        "pub_number": m.get("publicationNumber"),
    }


async def _fetch_window(
    client: ShabClient, state: State, rubric: str, start: date, end: date, max_window: int
) -> int:
    s, e = start.isoformat(), end.isoformat()
    if state.window_done(rubric, s, e):
        return 0
    first = await client.list_publications(rubrics=[rubric], date_start=s, date_end=e, page=0)
    total = int(first.get("total", 0))

    if total > max_window and start < end:
        mid = start + (end - start) // 2
        a = await _fetch_window(client, state, rubric, start, mid, max_window)
        b = await _fetch_window(client, state, rubric, mid + timedelta(days=1), end, max_window)
        state.mark_window(rubric, s, e, total)
        return a + b

    size = client.s.page_size
    pages = (total + size - 1) // size
    n = state.upsert_publications(meta_to_row(x) for x in first.get("content", []))

    async def one(p: int) -> list[dict]:
        r = await client.list_publications(rubrics=[rubric], date_start=s, date_end=e, page=p)
        return [meta_to_row(x) for x in r.get("content", [])]

    for rows in await asyncio.gather(*(one(p) for p in range(1, pages))):
        n += state.upsert_publications(rows)
    if n < total:
        log.warning("%s %s..%s: %d von %d Einträgen erhalten", rubric, s, e, n, total)
    state.mark_window(rubric, s, e, total)
    return n


async def run_listing(
    client: ShabClient,
    state: State,
    rubrics: list[str],
    start: date,
    end: date,
    max_window: int = 10_000,
) -> None:
    windows = [(r, a, b) for r in rubrics for a, b in month_windows(start, end)]
    with tqdm(total=len(windows), desc="Welle 1 (Monate)", unit="Monat") as bar:
        for rubric, a, b in windows:
            n = await _fetch_window(client, state, rubric, a, b, max_window)
            bar.set_postfix(rubrik=rubric, monat=a.strftime("%Y-%m"), neu=n)
            bar.update()
