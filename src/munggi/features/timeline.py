"""Belege: die SHAB-Meldungen je Firma als Zeitleiste, mit Link zur Originalpublikation.

Jede Begründung von Munggi beruht auf öffentlichen Meldungen. Die Zeitleiste macht sie
nachprüfbar: Datum, Art der Meldung, was sich geändert hat, und der Link ins Amtsblatt.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from munggi.features.panel import EVENT_FLAGS

SHAB_URL = "https://www.shab.ch/#!/search/publications/detail/"
KINDS = {
    "HR01": "Neueintragung",
    "HR02": "Mutation",
    "HR03": "Löschung",
    "KK01": "Vorläufige Konkursanzeige",
    "KK02": "Konkurspublikation und Schuldenruf",
    "KK03": "Einstellung des Konkursverfahrens",
    "KK04": "Kollokationsplan und Inventar",
    "KK05": "Verteilungsliste und Schlussrechnung",
    "KK06": "Schluss des Konkursverfahrens",
    "KK07": "Widerruf des Konkurses",
    "KK08": "Konkursamtliche Grundstücksteigerung",
    "KK09": "Lastenverzeichnis",
    "KK10": "Beschwerde im Konkursverfahren",
    "KK11": "Anerkennung eines ausländischen Konkurses",
    "SB01": "Betreibungsamtliche Grundstücksteigerung",
    "SB02": "Zahlungsbefehl",
    "SB03": "Arrestbefehl",
    "SB04": "Pfändungsanzeige",
    "SB07": "Konkursandrohung",
}
_CHANGES = {
    "name": "Name",
    "seat": "Sitz",
    "address": "Adresse",
    "purpose": "Zweck",
    "cap_nominal": "Kapital",
    "cap_paid": "Liberierung",
    "legal_status": "Rechtsform oder Status",
}
COLUMNS = ["uid", "pub_date", "kind", "detail", "id"]


def _details(df: pd.DataFrame) -> pd.Series:
    """Kurzbeschreibung einer Mutation aus den Änderungs-Kennzeichen («Sitz, Zweck»)."""
    out = pd.Series("", index=df.index, dtype="object")
    for short, col in EVENT_FLAGS.items():
        if col in df.columns and short in _CHANGES:
            hit = df[col].fillna(False).astype(bool)
            out = out.where(~hit, out + _CHANGES[short] + ", ")
    return out.str.rstrip(", ")


def build_timeline(interim: Path, since: str | None = None) -> pd.DataFrame:
    """Alle Meldungen mit UID, sortiert nach Firma und Datum."""
    parts = []
    for rubric in ("HR", "KK", "SB"):
        path = interim / f"publications_{rubric}.parquet"
        if not path.exists():
            continue
        df = pd.read_parquet(path)
        if "id" not in df or df.empty:
            continue
        df = df[df["uid"].notna()]
        part = pd.DataFrame(
            {
                "uid": df["uid"].astype(str),
                "pub_date": pd.to_datetime(df["pub_date"]),
                "kind": df["sub_rubric"].map(KINDS).fillna(df["sub_rubric"]),
                "detail": _details(df) if rubric == "HR" else "",
                "id": df["id"].astype(str),
            }
        )
        parts.append(part)
    if not parts:
        return pd.DataFrame(columns=COLUMNS)
    out = pd.concat(parts, ignore_index=True)
    if since:
        out = out[out["pub_date"] >= pd.Timestamp(since)]
    return out.sort_values(["uid", "pub_date"]).reset_index(drop=True)


def write_timeline(interim: Path, out: Path, since: str | None = None) -> int:
    df = build_timeline(interim, since)
    # kleine Zeilengruppen, damit die App eine Firma liest, ohne die ganze Datei zu laden
    df.to_parquet(out, index=False, row_group_size=50_000)
    return len(df)


def read_timeline(path: Path, uid: str) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS)
    df = pd.read_parquet(path, filters=[("uid", "==", uid)])
    return df.sort_values("pub_date", ascending=False).reset_index(drop=True)
