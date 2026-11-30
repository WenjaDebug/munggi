"""Shards mit Roh-XML -> Parquet-Tabellen pro Rubrik (dedupliziert)."""

from __future__ import annotations

import logging
import shutil
from multiprocessing import Pool
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from tqdm import tqdm

from munggi.ingest.details import iter_shards
from munggi.parse.xml_parser import parse_publication

log = logging.getLogger(__name__)


def _flush(items: list[dict], part_dir: Path, n: int) -> Path:
    df = pd.DataFrame(items)
    for col in ("pub_date", "journal_date"):
        if col in df:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    path = part_dir / f"part-{n:05d}.parquet"
    df.to_parquet(path, index=False)
    return path


def _align(table: pa.Table, schema: pa.Schema) -> pa.Table:
    """Fehlende Spalten als leer ergänzen und in die Reihenfolge des Schemas bringen.

    Teil-Dateien haben nicht alle dieselben Spalten: Eine Spalte wie ``chg_seat_changed``
    entsteht nur, wenn im Block mindestens eine Meldung sie enthält.
    """
    for field in schema:
        if field.name not in table.column_names:
            table = table.append_column(field.name, pa.nulls(table.num_rows, field.type))
    return table.select(schema.names).cast(schema)


def _merge_parts(parts: list[Path], target: Path) -> int:
    """Teil-Dateien zu einer Datei zusammenfügen, ohne alles im Speicher zu halten.

    Doppelte ``id`` (z. B. nach einem erneuten Lauf) werden entfernt, spätere Einträge gewinnen.
    """
    schema = pa.unify_schemas([pq.read_schema(p) for p in parts], promote_options="permissive")
    seen: set[str] = set()
    total = 0
    with pq.ParquetWriter(target, schema) as writer:
        for path in reversed(parts):  # neueste zuerst, damit späte Duplikate gewinnen
            table = _align(pq.read_table(path), schema)
            ids = table.column("id").to_pylist()
            keep = []
            for i, ident in enumerate(ids):
                if ident not in seen:
                    seen.add(ident)
                    keep.append(i)
            if len(keep) < len(ids):
                table = table.take(keep)
            writer.write_table(table)
            total += table.num_rows
    return total


def build_tables(
    xml_dir: Path, out_dir: Path, chunk: int = 50_000, workers: int | None = None
) -> dict[str, int]:
    """Parst alle Shards und schreibt ``publications_<RUBRIK>.parquet``.

    Die Zeilen werden blockweise auf die Platte geschrieben, damit auch mehrere Millionen
    Meldungen in wenig Arbeitsspeicher passen.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    part_dir = out_dir / "_parts"
    if part_dir.exists():
        shutil.rmtree(part_dir)
    part_dir.mkdir()
    buffers: dict[str, list[dict]] = {}
    parts: dict[str, list[Path]] = {}
    errors = 0
    with Pool(workers) as pool:
        results = pool.imap(_parse_one, iter_shards(xml_dir), chunksize=200)
        for rec, row in tqdm(results, desc="Parsen", unit="Meldung"):
            if row is None:
                errors += 1
                continue
            _collect(rec, row, buffers, parts, part_dir, chunk)
    for rubric, buf in buffers.items():
        if buf:
            rub_parts = parts.setdefault(rubric, [])
            rub_parts.append(_flush(buf, part_dir, len(rub_parts) + 1000 * ord(rubric[0])))

    counts: dict[str, int] = {}
    for rubric, rub_parts in parts.items():
        counts[rubric] = _merge_parts(sorted(rub_parts), out_dir / f"publications_{rubric}.parquet")
    shutil.rmtree(part_dir)
    if errors:
        log.warning("%d Meldungen konnten nicht geparst werden", errors)
    return counts


def _parse_one(rec: dict) -> tuple[dict, dict | None]:
    """Läuft in einem Arbeitsprozess. Ein kaputtes XML darf den Lauf nicht stoppen."""
    try:
        row = parse_publication(rec["xml"])
    except Exception as e:  # noqa: BLE001
        log.debug("Parsefehler %s: %s", rec.get("id"), e)
        return {"id": rec.get("id")}, None
    return {"id": rec.get("id"), "rubric": rec.get("rubric")}, row


def _collect(rec, row, buffers, parts, part_dir, chunk) -> None:
    row["id"] = row["id"] or rec["id"]
    rubric = rec.get("rubric") or row.get("rubric") or "XX"
    buf = buffers.setdefault(rubric, [])
    buf.append(row)
    if len(buf) >= chunk:
        rub_parts = parts.setdefault(rubric, [])
        rub_parts.append(_flush(buf, part_dir, len(rub_parts) + 1000 * ord(rubric[0])))
        buf.clear()
