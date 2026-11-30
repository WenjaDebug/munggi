"""Ende-zu-Ende-Test von Welle 1, Welle 2 und Parser gegen eine simulierte API."""

import asyncio
from dataclasses import replace
from datetime import date
from pathlib import Path

import httpx
import pandas as pd

from munggi.config import Settings
from munggi.ingest.client import ShabClient
from munggi.ingest.details import run_details
from munggi.ingest.listing import run_listing
from munggi.ingest.state import State
from munggi.parse.build import build_tables

FIX = Path(__file__).parent / "fixtures"
XML = (FIX / "hr02_bankruptcy_dismissal.xml").read_text("utf-8")

# 25 Meldungen im Januar 2024, gleichmässig verteilt
PUBS = [{"id": f"id-{i:02d}", "date": f"2024-01-{(i % 28) + 1:02d}"} for i in range(25)]


def make_transport(throttle_first: int = 0) -> httpx.MockTransport:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= throttle_first:
            return httpx.Response(429, headers={"Retry-After": "0"})
        path = request.url.path
        if path == "/api/v1/publications":
            q = request.url.params
            lo, hi = q["publicationDate.start"], q["publicationDate.end"]
            page, size = int(q["pageRequest.page"]), int(q["pageRequest.size"])
            hits = [p for p in PUBS if lo <= p["date"] <= hi]
            chunk = hits[page * size : (page + 1) * size]
            content = [
                {
                    "meta": {
                        "id": p["id"],
                        "rubric": "HR",
                        "subRubric": "HR02",
                        "publicationDate": p["date"] + "T00:00:00.000Z",
                        "title": {"de": "Mutation Test AG"},
                    }
                }
                for p in chunk
            ]
            return httpx.Response(200, json={"content": content, "total": len(hits)})
        if path.endswith("/xml"):
            pid = path.split("/")[-2]
            return httpx.Response(
                200, text=XML.replace("00000000-0000-4000-8000-000000000001", pid)
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def settings(tmp_path: Path) -> Settings:
    return replace(
        Settings(), data_dir=tmp_path, rate_per_sec=1000, concurrency=3, page_size=4, max_retries=3
    )


def test_full_pipeline(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("asyncio.sleep", _fast_sleep)
    s = settings(tmp_path)
    state = State(s.state_db)

    async def go():
        async with ShabClient(s, transport=make_transport(throttle_first=2)) as c:
            # max_window=10 erzwingt das Halbieren des Monatsfensters
            await run_listing(c, state, ["HR"], date(2024, 1, 1), date(2024, 1, 31), max_window=10)
            assert c.stats.throttled == 2
            state.select("rubric='HR'")
            await run_details(c, state, s.xml_dir, shard_size=10)

    asyncio.run(go())
    rows = state.summary()
    assert rows == [("HR", 25, "2024-01-01", "2024-01-25", 25, 25, 0)]
    # Zweiter Lauf: nichts mehr offen, Welle 1 überspringt erledigte Fenster
    assert list(state.pending()) == []
    state.close()

    counts = build_tables(s.xml_dir, s.interim_dir)
    assert counts == {"HR": 25}
    df = pd.read_parquet(s.interim_dir / "publications_HR.parquet")
    assert df["uid"].eq("CHE-000.000.287").all()
    assert df["chg_status_changed_bankruptcy_dismissal"].all()


_real_sleep = asyncio.sleep


async def _fast_sleep(_delay: float, *a, **k):
    await _real_sleep(0)
