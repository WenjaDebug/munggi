"""Fortsetzbarer Zustand des Downloads in einer SQLite-Datei.

Die Tabelle ``publications`` ist zugleich der Katalog aller Meldungen (Welle 1)
und die Arbeitsliste für den Volltext-Download (Welle 2, Spalte ``fetched``).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Iterator
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS publications (
    id            TEXT PRIMARY KEY,
    rubric        TEXT NOT NULL,
    sub_rubric    TEXT,
    pub_date      TEXT,
    language      TEXT,
    cantons       TEXT,
    title_de      TEXT,
    office        TEXT,
    pub_number    TEXT,
    fetched       INTEGER NOT NULL DEFAULT 0,   -- 0 offen, 1 geladen, -1 dauerhaft fehlgeschlagen
    selected      INTEGER NOT NULL DEFAULT 0    -- für Welle 2 ausgewählt
);
CREATE INDEX IF NOT EXISTS ix_pub_rubric_date ON publications(rubric, pub_date);
CREATE INDEX IF NOT EXISTS ix_pub_fetch ON publications(selected, fetched);

CREATE TABLE IF NOT EXISTS listing_windows (
    rubric      TEXT NOT NULL,
    date_start  TEXT NOT NULL,
    date_end    TEXT NOT NULL,
    total       INTEGER,
    done        INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (rubric, date_start, date_end)
);
"""

PUB_COLUMNS = (
    "id",
    "rubric",
    "sub_rubric",
    "pub_date",
    "language",
    "cantons",
    "title_de",
    "office",
    "pub_number",
)


class State:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # --- Welle 1 -----------------------------------------------------------------
    def window_done(self, rubric: str, start: str, end: str) -> bool:
        row = self.conn.execute(
            "SELECT done FROM listing_windows WHERE rubric=? AND date_start=? AND date_end=?",
            (rubric, start, end),
        ).fetchone()
        return bool(row and row[0])

    def mark_window(self, rubric: str, start: str, end: str, total: int) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO listing_windows VALUES (?,?,?,?,1)",
            (rubric, start, end, total),
        )
        self.conn.commit()

    def upsert_publications(self, rows: Iterable[dict]) -> int:
        cols = ",".join(PUB_COLUMNS)
        marks = ",".join("?" * len(PUB_COLUMNS))
        data = [tuple(r.get(c) for c in PUB_COLUMNS) for r in rows]
        self.conn.executemany(f"INSERT OR IGNORE INTO publications ({cols}) VALUES ({marks})", data)
        self.conn.commit()
        return len(data)

    # --- Welle 2 -----------------------------------------------------------------
    def select(self, where_sql: str, params: tuple = ()) -> int:
        cur = self.conn.execute(f"UPDATE publications SET selected=1 WHERE {where_sql}", params)
        self.conn.commit()
        return cur.rowcount

    def pending(self, limit: int | None = None) -> Iterator[tuple[str, str]]:
        sql = (
            "SELECT id, rubric FROM publications WHERE selected=1 AND fetched=0 "
            "ORDER BY pub_date DESC"
        )
        if limit:
            sql += f" LIMIT {int(limit)}"
        yield from self.conn.execute(sql).fetchall()

    def mark_fetched(self, ids: Iterable[str], status: int = 1) -> None:
        self.conn.executemany(
            "UPDATE publications SET fetched=? WHERE id=?", [(status, i) for i in ids]
        )
        self.conn.commit()

    # --- Übersicht ---------------------------------------------------------------
    def summary(self) -> list[tuple]:
        return self.conn.execute(
            "SELECT rubric, COUNT(*), MIN(pub_date), MAX(pub_date), "
            "SUM(selected), SUM(fetched=1), SUM(fetched=-1) "
            "FROM publications GROUP BY rubric ORDER BY rubric"
        ).fetchall()
