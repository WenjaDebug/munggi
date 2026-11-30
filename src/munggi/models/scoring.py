"""Vom Modellwert zur verständlichen Einstufung: Ratingklasse, Kalibrierung und Begründungen.

* **Ratingklasse** A (sehr tiefes Risiko) bis G (sehr hohes Risiko) über feste Schwellen der
  12-Monats-Konkurswahrscheinlichkeit, ähnlich wie Ratingskalen von Kreditauskunfteien.
* **Kalibrierung** auf die jüngste bekannte Konkursrate: Die Konkurszahlen steigen seit 2023,
  ein Modell aus älteren Daten schätzt sonst systematisch zu tief.
* **Begründungen** aus den SHAP-Beiträgen des Modells, als ganze Sätze (siehe ``reasons``).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from munggi.models.reasons import sentence

# (Klasse, obere Grenze der Wahrscheinlichkeit, Bezeichnung)
RATING_CLASSES = [
    ("A", 0.005, "sehr tief"),
    ("B", 0.010, "tief"),
    ("C", 0.020, "eher tief"),
    ("D", 0.040, "mittel"),
    ("E", 0.080, "erhöht"),
    ("F", 0.160, "hoch"),
    ("G", 1.000, "sehr hoch"),
]


def rating(p: np.ndarray | pd.Series) -> np.ndarray:
    """Ratingklasse (A–G) je Wahrscheinlichkeit."""
    edges = [u for _, u, _ in RATING_CLASSES[:-1]]
    idx = np.searchsorted(edges, np.asarray(p, dtype="float64"), side="right")
    return np.array([c for c, _, _ in RATING_CLASSES])[idx]


def rating_label(code: str) -> str:
    return {c: lab for c, _, lab in RATING_CLASSES}[code]


def rating_table(y: np.ndarray, p: np.ndarray) -> pd.DataFrame:
    """Pro Klasse: Anteil der Firmen, vorhergesagte und tatsächliche Konkursrate."""
    df = pd.DataFrame({"y": y, "p": p, "rating": rating(p)})
    g = df.groupby("rating").agg(
        firms=("y", "size"), predicted=("p", "mean"), observed=("y", "mean")
    )
    g["share_firms"] = g["firms"] / g["firms"].sum()
    g["share_bankruptcies"] = df.groupby("rating")["y"].sum() / max(1, df["y"].sum())
    g = g.reindex([c for c, _, _ in RATING_CLASSES]).dropna(subset=["firms"]).reset_index()
    g["label"] = g["rating"].map(rating_label)
    return g[
        ["rating", "label", "firms", "share_firms", "predicted", "observed", "share_bankruptcies"]
    ]


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-9, 1 - 1e-9)
    return np.log(p / (1 - p))


def shift_to_rate(p: np.ndarray, target: float) -> float:
    """Verschiebung auf der Logit-Skala, nach der der Mittelwert von ``p`` ``target`` ergibt."""
    z = _logit(np.asarray(p, dtype="float64"))
    lo, hi = -5.0, 5.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if (1 / (1 + np.exp(-(z + mid)))).mean() < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def apply_shift(p: np.ndarray, shift: float) -> np.ndarray:
    return 1 / (1 + np.exp(-(_logit(np.asarray(p, dtype="float64")) + shift)))


def explain(
    contrib: np.ndarray, x: pd.DataFrame, feats: list[str], labels: dict[str, str], k: int = 3
) -> tuple[list[str], list[str]]:
    """Die ``k`` stärksten Risikotreiber und den stärksten entlastenden Faktor je Firma."""
    up_idx = np.argsort(-contrib, axis=1)[:, :k]
    down_idx = np.argmin(contrib, axis=1)
    ups, downs = [], []
    values = x[feats].itertuples(index=False)
    for row, ui, di, c in zip(values, up_idx, down_idx, contrib, strict=True):
        parts = [sentence(feats[j], row[j], labels.get(feats[j])) for j in ui if c[j] > 0]
        ups.append(" · ".join(parts) if parts else "Keine auffälligen Risikotreiber")
        downs.append(sentence(feats[di], row[di], labels.get(feats[di])) if c[di] < 0 else "")
    return ups, downs
