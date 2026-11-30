"""Welle 2: Volltext-XML für ausgewählte Meldungen laden.

Gespeichert wird in gzip-komprimierten JSON-Lines-Shards (``{"id", "rubric", "xml"}``).
Eine Meldung gilt erst als geladen, wenn ihr Shard sauber geschlossen ist. Bricht der
Lauf ab, werden die Meldungen des offenen Shards beim nächsten Start erneut geladen;
Duplikate entfernt der Parser.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import logging
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
from tqdm import tqdm

from munggi.ingest.client import ShabClient
from munggi.ingest.state import State

log = logging.getLogger(__name__)


class ShardWriter:
    """Schreibt Datensätze in rotierende ``.jsonl.gz``-Dateien."""

    def __init__(self, out_dir: Path, max_records: int = 20_000) -> None:
        self.out_dir = out_dir
        self.max_records = max_records
        out_dir.mkdir(parents=True, exist_ok=True)
        self._fh: gzip.GzipFile | None = None
        self._ids: list[str] = []
        self._path: Path | None = None

    def _open(self) -> None:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self._path = self.out_dir / f"shard-{stamp}-{time.monotonic_ns() % 10**6:06d}.jsonl.gz"
        self._fh = gzip.open(self._path.with_suffix(".part"), "wt", encoding="utf-8")  # type: ignore[assignment]  # noqa: SIM115

    def write(self, rec: dict) -> list[str]:
        """Schreibt einen Datensatz; gibt die IDs eines eben geschlossenen Shards zurück."""
        if self._fh is None:
            self._open()
        self._fh.write(json.dumps(rec, ensure_ascii=False) + "\n")  # type: ignore[union-attr]
        self._ids.append(rec["id"])
        if len(self._ids) >= self.max_records:
            return self.close()
        return []

    def close(self) -> list[str]:
        if self._fh is None:
            return []
        self._fh.close()
        assert self._path is not None
        self._path.with_suffix(".part").rename(self._path)
        ids, self._ids, self._fh = self._ids, [], None
        return ids


def iter_shards(xml_dir: Path) -> Iterator[dict]:
    """Liest alle fertigen Shards. Unvollständige ``.part``-Dateien werden ignoriert."""
    for path in sorted(xml_dir.rglob("*.jsonl.gz")):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                for line in fh:
                    yield json.loads(line)
        except (EOFError, OSError) as e:
            log.warning("Shard %s beschädigt, überspringe Rest: %s", path.name, e)


async def run_details(
    client: ShabClient,
    state: State,
    out_dir: Path,
    limit: int | None = None,
    shard_size: int = 20_000,
) -> None:
    todo = list(state.pending(limit))
    if not todo:
        log.info("Nichts zu tun: alle ausgewählten Meldungen sind geladen.")
        return
    writer = ShardWriter(out_dir, shard_size)
    failed: list[str] = []
    queue: asyncio.Queue[tuple[str, str] | None] = asyncio.Queue(maxsize=client.s.concurrency * 4)
    bar = tqdm(total=len(todo), desc="Welle 2 (XML)", unit="Meldung")

    async def worker() -> None:
        while (item := await queue.get()) is not None:
            pid, rubric = item
            try:
                xml = await client.publication_xml(pid)
            except (RuntimeError, httpx.HTTPStatusError) as e:
                log.warning("Meldung %s nicht geladen: %s", pid, e)
                failed.append(pid)
            else:
                done = writer.write({"id": pid, "rubric": rubric, "xml": xml})
                if done:
                    state.mark_fetched(done)
            bar.update()

    workers = [asyncio.create_task(worker()) for _ in range(client.s.concurrency)]
    try:
        for item in todo:
            await queue.put(item)
    finally:
        for _ in workers:
            await queue.put(None)
        await asyncio.gather(*workers, return_exceptions=True)
        state.mark_fetched(writer.close())
        if failed:
            state.mark_fetched(failed, status=-1)
        bar.close()
        st = client.stats
        log.info(
            "Fertig: %d Anfragen, %d Wiederholungen, %d gebremst, %d Fehler",
            st.requests,
            st.retries,
            st.throttled,
            len(failed),
        )
