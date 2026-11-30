"""Validierung nach dem Muster von Bank-Ratingmodellen.

Banken prüfen ein Ratingmodell nicht nur mit einer Kennzahl, sondern in drei Richtungen:

* **Trennschärfe:** Gini (Accuracy Ratio) und Kolmogorov-Smirnov, mit Vertrauensbereich.
* **Kalibrierung:** Liegt die tatsächliche Ausfallrate je Ratingklasse im erwarteten Bereich?
* **Stabilität:** Bleibt die Verteilung der Klassen über die Zeit stabil (PSI), und wie oft
  wechseln Firmen die Klasse (Migrationsmatrix)?

Dazu kommen die **Vorwarnzeit** (wie früh vor dem Konkurs ist eine Firma auffällig) und
**Teilgruppen** (arbeitet das Modell in allen Sprachregionen und Rechtsformen gleich gut).
Alle Funktionen arbeiten auf den Test-Vorhersagen und liefern nur Aggregate.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from munggi.models.scoring import RATING_CLASSES, rating

CLASSES = [c for c, _, _ in RATING_CLASSES]
WARN_CLASSES = ("E", "F", "G")
_FRENCH = {"GE", "VD", "NE", "JU", "FR", "VS"}
REGION_LABELS = {"de": "Deutschschweiz", "fr": "Romandie", "it": "Tessin"}


def language_region(canton: pd.Series) -> pd.Series:
    """Grobe Sprachregion je Kanton (zweisprachige Kantone nach Mehrheit)."""
    c = canton.astype("string")
    return pd.Series(
        np.where(c == "TI", "it", np.where(c.isin(_FRENCH), "fr", "de")), index=canton.index
    ).where(c.notna())


def ks_statistic(y: np.ndarray, p: np.ndarray) -> float:
    """Grösster Abstand zwischen den Verteilungen der Konkurse und der Überlebenden."""
    order = np.argsort(p)
    ys = np.asarray(y)[order]
    pos, neg = ys.sum(), len(ys) - ys.sum()
    if pos == 0 or neg == 0:
        return float("nan")
    return float(np.abs(np.cumsum(ys) / pos - np.cumsum(1 - ys) / neg).max())


def discrimination(pred: pd.DataFrame, n_boot: int = 200, seed: int = 0) -> dict:
    """Gini und KS; Vertrauensbereich per Bootstrap über Firmen (nicht über Zeilen).

    Eine Firma erscheint in mehreren Quartalen. Würde man Zeilen ziehen, wäre der Bereich zu
    eng; deshalb werden ganze Firmen gezogen.
    """
    from sklearn.metrics import roc_auc_score

    y, p = pred["y"].to_numpy(), pred["p"].to_numpy()
    auc = float(roc_auc_score(y, p))
    out = {"roc_auc": auc, "gini": 2 * auc - 1, "ks": ks_statistic(y, p)}
    if "uid" not in pred or n_boot <= 0:
        return out
    codes, firms = pd.factorize(pred["uid"])
    rng = np.random.default_rng(seed)
    aucs = []
    for _ in range(n_boot):
        w = np.bincount(rng.integers(0, len(firms), len(firms)), minlength=len(firms))[codes]
        if (w * y).sum() == 0:
            continue
        aucs.append(roc_auc_score(y, p, sample_weight=w))
    if aucs:
        lo, hi = np.percentile(aucs, [2.5, 97.5])
        out.update(
            roc_auc_ci=[float(lo), float(hi)],
            gini_ci=[float(2 * lo - 1), float(2 * hi - 1)],
            bootstrap_samples=len(aucs),
        )
    return out


def _wilson(k: float, n: float, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return float("nan"), float("nan")
    ph = k / n
    den = 1 + z**2 / n
    mid = (ph + z**2 / (2 * n)) / den
    half = z * np.sqrt(ph * (1 - ph) / n + z**2 / (4 * n**2)) / den
    return float(mid - half), float(mid + half)


def calibration_by_class(pred: pd.DataFrame, target_rate: float | None = None) -> list[dict]:
    """Je Ratingklasse: tatsächliche Rate mit 95-%-Bereich und Ampel.

    ``target_rate``: Wird sie gesetzt, werden die Vorhersagen vorher wie im Betrieb auf diese
    Rate verschoben (die Rate des letzten vollständig beobachteten Quartals vor dem Test).
    Ampel: grün, wenn die vorhergesagte Rate im Bereich liegt; gelb, wenn sie höchstens um den
    Faktor 1.5 daneben liegt; sonst rot.
    """
    from munggi.models.scoring import apply_shift, shift_to_rate

    p = pred["p"].to_numpy()
    if target_rate:
        p = apply_shift(p, shift_to_rate(p, target_rate))
    df = pd.DataFrame({"y": pred["y"].to_numpy(), "p": p, "rating": rating(p)})
    rows = []
    for cls in CLASSES:
        g = df[df["rating"] == cls]
        if g.empty:
            continue
        n, k = len(g), int(g["y"].sum())
        obs, exp = k / n, float(g["p"].mean())
        lo, hi = _wilson(k, n)
        ratio = obs / exp if exp > 0 else float("nan")
        light = "grün" if lo <= exp <= hi else "gelb" if 1 / 1.5 <= ratio <= 1.5 else "rot"
        rows.append(
            {
                "rating": cls,
                "n": n,
                "bankruptcies": k,
                "predicted": exp,
                "observed": obs,
                "ci_low": lo,
                "ci_high": hi,
                "light": light,
            }
        )
    return rows


def psi(expected: pd.Series, actual: pd.Series) -> float:
    """Population Stability Index zweier Klassenverteilungen (< 0.10 stabil, > 0.25 instabil)."""
    e = expected.value_counts(normalize=True).reindex(CLASSES).fillna(0).clip(lower=1e-4)
    a = actual.value_counts(normalize=True).reindex(CLASSES).fillna(0).clip(lower=1e-4)
    return float(((a - e) * np.log(a / e)).sum())


def stability(pred: pd.DataFrame) -> dict:
    """PSI zwischen erstem und letztem Testquartal und Klassenwechsel von Quartal zu Quartal."""
    df = pred.assign(rating=rating(pred["p"].to_numpy()))
    snaps = np.sort(df["snapshot"].unique())
    if len(snaps) < 2:
        return {}
    first, last = df[df["snapshot"] == snaps[0]], df[df["snapshot"] == snaps[-1]]
    out: dict = {
        "psi": psi(first["rating"], last["rating"]),
        "from": str(pd.Timestamp(snaps[0]).date()),
        "to": str(pd.Timestamp(snaps[-1]).date()),
    }
    if "uid" not in df:
        return out
    pairs = []
    for a, b in zip(snaps[:-1], snaps[1:], strict=True):
        left = df.loc[df["snapshot"] == a, ["uid", "rating"]]
        right = df.loc[df["snapshot"] == b, ["uid", "rating"]]
        pairs.append(left.merge(right, on="uid", suffixes=("_from", "_to")))
    mig = pd.concat(pairs, ignore_index=True)
    if mig.empty:
        return out
    step = mig["rating_to"].map(CLASSES.index) - mig["rating_from"].map(CLASSES.index)
    matrix = (
        pd.crosstab(mig["rating_from"], mig["rating_to"], normalize="index")
        .reindex(index=CLASSES, columns=CLASSES)
        .fillna(0.0)
    )
    out.update(
        pairs=int(len(mig)),
        same_class=float((step == 0).mean()),
        within_one=float((step.abs() <= 1).mean()),
        worse_by_two=float((step >= 2).mean()),
        better_by_two=float((step <= -2).mean()),
        migration={r: {c: float(matrix.loc[r, c]) for c in CLASSES} for r in CLASSES},
    )
    return out


def lead_time(pred: pd.DataFrame) -> list[dict]:
    """Vorwarnzeit: Wie viele spätere Konkurse waren schon auffällig, je Abstand zum Konkurs?

    Braucht ``y_3m`` und ``y_6m`` neben ``y`` (12 Monate). «Auffällig» heisst Klasse E bis G
    beziehungsweise im riskantesten Zehntel des Quartals.
    """
    if not {"y_3m", "y_6m"} <= set(pred.columns):
        return []
    df = pred.assign(rating=rating(pred["p"].to_numpy()))
    df["top10"] = df.groupby("snapshot")["p"].rank(pct=True) > 0.9
    warn = df["rating"].isin(WARN_CLASSES)
    buckets = {
        "0 bis 3 Monate": df["y_3m"] == 1,
        "3 bis 6 Monate": (df["y_6m"] == 1) & (df["y_3m"] == 0),
        "6 bis 12 Monate": (df["y"] == 1) & (df["y_6m"] == 0),
    }
    rows = []
    for name, mask in buckets.items():
        if not mask.any():
            continue
        rows.append(
            {
                "until_bankruptcy": name,
                "bankruptcies": int(mask.sum()),
                "share_warn_class": float(warn[mask].mean()),
                "share_top10": float(df.loc[mask, "top10"].mean()),
                "median_p": float(df.loc[mask, "p"].median()),
            }
        )
    base = {"share_warn_class": float(warn.mean()), "median_p": float(df["p"].median())}
    return [{**r, "all_firms_warn_class": base["share_warn_class"]} for r in rows]


def slices(pred: pd.DataFrame, min_pos: int = 30) -> list[dict]:
    """Güte je Teilgruppe: Sprachregion, Rechtsform, Alter der Firma."""
    from sklearn.metrics import roc_auc_score

    from munggi.models.reasons import LEGAL_FORMS

    groups: dict[str, pd.Series] = {}
    if "canton" in pred:
        groups["Sprachregion"] = language_region(pred["canton"]).map(REGION_LABELS)
    if "legal_form" in pred:
        lf = pred["legal_form"].astype("string")
        groups["Rechtsform"] = lf.map(LEGAL_FORMS).fillna(lf)
    if "age_years" in pred:
        groups["Alter"] = pd.cut(
            pred["age_years"],
            [-np.inf, 2, 5, 10, np.inf],
            labels=["bis 2 Jahre", "2 bis 5 Jahre", "5 bis 10 Jahre", "über 10 Jahre"],
        ).astype("string")
    rows = []
    for dim, key in groups.items():
        for val, g in pred.groupby(key.to_numpy(), observed=True):
            if g["y"].sum() < min_pos or g["y"].nunique() < 2:
                continue
            rows.append(
                {
                    "dimension": dim,
                    "group": str(val),
                    "n": int(len(g)),
                    "observed": float(g["y"].mean()),
                    "predicted": float(g["p"].mean()),
                    "roc_auc": float(roc_auc_score(g["y"], g["p"])),
                }
            )
    return rows


def validate(pred: pd.DataFrame, target_rate: float | None = None, n_boot: int = 200) -> dict:
    return {
        "discrimination": discrimination(pred, n_boot=n_boot),
        "calibration": calibration_by_class(pred, target_rate),
        "calibration_target_rate": target_rate,
        "stability": stability(pred),
        "lead_time": lead_time(pred),
        "slices": slices(pred),
    }
