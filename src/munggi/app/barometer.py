"""Konkursbarometer: das öffentliche Schaufenster von Munggi.

Zeigt nur Durchschnittswerte je Kanton, Branche und Rechtsform sowie die Entwicklung der
Konkursrate. Es enthält keine einzelne Firma und kann deshalb frei veröffentlicht werden.
Gelesen werden die Aggregat-Dateien, die jeder Trainingslauf schreibt (``barometer_*.csv``,
``rating_today.csv``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from munggi.models.reasons import LEGAL_FORMS, SECTORS
from munggi.models.scoring import RATING_CLASSES

RATING_ORDER = [c for c, _, _ in RATING_CLASSES]
_EMPTY = ["firms", "mean_p_12m", "share_top5"]


@dataclass
class Barometer:
    canton: pd.DataFrame
    legal_form: pd.DataFrame
    sector: pd.DataFrame
    ratings: pd.Series  # Anzahl Firmen je Klasse
    trend: pd.DataFrame = field(default_factory=pd.DataFrame)  # snapshot, canton, firms, rate

    @property
    def firms(self) -> int:
        return int(self.ratings.sum())

    @property
    def mean_risk(self) -> float:
        c = self.canton
        return float((c["mean_p_12m"] * c["firms"]).sum() / max(1, c["firms"].sum()))


def _group(scores: pd.DataFrame, col: str, min_firms: int) -> pd.DataFrame:
    if col not in scores:
        return pd.DataFrame(columns=[col, *_EMPTY])
    cut = scores["p_12m"].quantile(0.95)
    g = scores.groupby(col, observed=True).agg(
        firms=("p_12m", "size"),
        mean_p_12m=("p_12m", "mean"),
        share_top5=("p_12m", lambda s: float((s >= cut).mean())),
    )
    return g[g["firms"] >= min_firms].sort_values("mean_p_12m", ascending=False).reset_index()


def from_scores(scores: pd.DataFrame, min_firms: int = 200) -> Barometer:
    """Barometer direkt aus den Bewertungen (App mit Daten, Vorführmodus)."""
    return Barometer(
        canton=_group(scores, "canton", min_firms),
        legal_form=_group(scores, "legal_form", min_firms),
        sector=_group(scores, "sector", min_firms),
        ratings=scores["rating"].value_counts().reindex(RATING_ORDER).fillna(0).astype(int),
    )


def demo_trend(seed: int = 3) -> pd.DataFrame:
    """Erfundener Verlauf für den Vorführmodus."""
    rng = np.random.default_rng(seed)
    snaps = pd.date_range("2022-03-31", periods=14, freq="QE")
    rate = 0.017 + 0.0006 * np.arange(len(snaps)) + rng.normal(0, 0.0004, len(snaps))
    return pd.DataFrame(
        {"snapshot": snaps.date.astype(str), "canton": "CH", "firms": 300_000, "rate": rate}
    )


def load(path: Path) -> Barometer | None:
    """Barometer aus den veröffentlichten Aggregat-Dateien; ``None``, wenn sie fehlen."""

    def read(name: str, key: str) -> pd.DataFrame:
        f = path / f"barometer_today_{name}.csv"
        if not f.exists():
            return pd.DataFrame(columns=[key, *_EMPTY])
        return pd.read_csv(f, dtype={key: str})

    canton = read("canton", "canton")
    rt = path / "rating_today.csv"
    if canton.empty or not rt.exists():
        return None
    ratings = pd.read_csv(rt, index_col=0).sum(axis=1).reindex(RATING_ORDER).fillna(0).astype(int)
    tr = path / "barometer_trend.csv"
    return Barometer(
        canton=canton,
        legal_form=read("legal_form", "legal_form"),
        sector=read("sector", "sector"),
        ratings=ratings,
        trend=pd.read_csv(tr) if tr.exists() else pd.DataFrame(),
    )


def labelled(b: Barometer, dim: str) -> pd.DataFrame:
    """Tabelle einer Dimension mit lesbaren Namen und Prozentwerten."""
    df = getattr(b, dim).copy()
    names = {"legal_form": LEGAL_FORMS, "sector": SECTORS}.get(dim, {})
    key = df[dim].astype(str)
    if dim == "legal_form":
        key = key.str.zfill(4)
    df["Gruppe"] = key.map(names).fillna(df[dim].astype(str))
    df["Firmen"] = df["firms"].astype(int)
    df["Mittleres Risiko 12 Mt."] = 100 * df["mean_p_12m"]
    df["Anteil im riskantesten 5 %"] = 100 * df["share_top5"]
    return df[["Gruppe", "Firmen", "Mittleres Risiko 12 Mt.", "Anteil im riskantesten 5 %"]]
