"""Tägliche Überwachung: Was hat sich seit der letzten Bewertung verändert?

Vergleicht zwei Bewertungsstände und liefert Alarme: Klasse verschlechtert, neu in Klasse F/G,
neu bewertet mit hohem Risiko, nicht mehr bewertet (Konkurs, Löschung oder Auflösung).
Firmenlisten bleiben auf dem Rechner, auf dem Munggi läuft; nach aussen gehen nur Zählungen.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from munggi.models.scoring import RATING_CLASSES

_ORDER = {c: i for i, (c, _, _) in enumerate(RATING_CLASSES)}
HIGH = ("F", "G")


def compare(prev: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """Alarme je Firma: (uid, company_name, alarm, rating_before, rating, p_12m, reasons)."""
    keep = [c for c in ("uid", "company_name", "rating", "p_12m", "reasons") if c in new]
    m = new[keep].merge(
        prev[[c for c in ("uid", "company_name", "rating", "p_12m") if c in prev]].rename(
            columns={"company_name": "name_before", "rating": "rating_before", "p_12m": "p_before"}
        ),
        on="uid",
        how="outer",
        indicator=True,
    )
    if "name_before" in m:
        m["company_name"] = m["company_name"].fillna(m.pop("name_before"))
    step = m["rating"].map(_ORDER) - m["rating_before"].map(_ORDER)
    alarm = pd.Series(pd.NA, index=m.index, dtype="string")
    both = m["_merge"] == "both"
    alarm[both & (step > 0)] = "Klasse verschlechtert"
    alarm[both & m["rating"].isin(HIGH) & ~m["rating_before"].isin(HIGH)] = "neu in Klasse F/G"
    alarm[(m["_merge"] == "left_only") & m["rating"].isin(HIGH)] = "neu bewertet, hohes Risiko"
    alarm[m["_merge"] == "right_only"] = "nicht mehr bewertet"
    m["alarm"] = alarm
    m["steps"] = step
    out = m[m["alarm"].notna()].drop(columns=["_merge"])
    return out.sort_values(["alarm", "p_12m"], ascending=[True, False]).reset_index(drop=True)


def summary(alerts: pd.DataFrame) -> dict[str, int]:
    return {str(k): int(v) for k, v in alerts["alarm"].value_counts().items()}


def watch_alerts(alerts: pd.DataFrame, watchlist: Path) -> pd.DataFrame:
    """Nur Alarme zu Firmen auf der eigenen Watchlist (CSV mit Spalte ``uid``)."""
    if not watchlist.exists():
        return alerts.head(0)
    w = pd.read_csv(watchlist, dtype=str)
    col = "uid" if "uid" in w else w.columns[0]
    digits = set(w[col].str.replace(r"\D", "", regex=True))
    return alerts[alerts["uid"].str.replace(r"\D", "", regex=True).isin(digits)]
