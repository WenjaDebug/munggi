"""Verlusthöhe: Wenn eine Firma in Konkurs geht, bleibt dann überhaupt etwas übrig?

Rund die Hälfte der Firmenkonkurse wird **mangels Aktiven eingestellt**: Das Vermögen reicht
nicht einmal für die Verfahrenskosten, ungesicherte Gläubiger erhalten nichts. Das SHAB meldet
diese Einstellung. Daraus lernt ein zweites Modell, wie wahrscheinlich ein Konkurs ohne Aktiven
endet. Zusammen mit der Konkurswahrscheinlichkeit ergibt das den erwarteten Verlust:

    erwarteter Verlust = Forderung x P(Konkurs) x Verlustquote
    Verlustquote       = P(ohne Aktiven) x 100 % + (1 - P(ohne Aktiven)) x Verlustquote sonst

Die Verlustquote in durchgeführten Verfahren steht nicht im SHAB und ist deshalb eine offene,
einstellbare Annahme (``LOSS_OTHERWISE``).
"""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from munggi.features.panel import feature_columns
from munggi.models.train import TrainConfig, fit, fit_final, split

log = logging.getLogger(__name__)

LABEL = "y_noassets"
# Annahme: Verlust ungesicherter Forderungen, wenn das Verfahren durchgeführt wird
LOSS_OTHERWISE = 0.9
MIN_ROWS = 200


def _rows(panel: pd.DataFrame) -> pd.DataFrame:
    """Firmen-Zeitpunkte vor einem Konkurs, dessen Ausgang schon bekannt ist."""
    if LABEL not in panel:
        return panel.head(0)
    return panel[(panel["y"] == 1) & panel["noassets_known"] & panel["label_known"]]


def _cfg(cfg: TrainConfig) -> TrainConfig:
    # kleine Datenmenge, beide Klassen ähnlich häufig: keine Unterabtastung, kleinere Bäume
    params = {**cfg.lgb_params, "num_leaves": 15, "min_child_samples": 40}
    return replace(cfg, neg_frac=1.0, lgb_params=params)


def evaluate(panel: pd.DataFrame, cfg: TrainConfig) -> dict:
    """Zeitlich getrennter Test: Wie gut lässt sich der Ausgang eines Konkurses vorhersagen?"""
    from sklearn.metrics import roc_auc_score

    rows = _rows(panel)
    if len(rows) < MIN_ROWS:
        return {}
    c = _cfg(cfg)
    train, valid, test = split(rows, c)
    if min(train[LABEL].nunique(), valid[LABEL].nunique(), test[LABEL].nunique()) < 2:
        return {}
    feats = feature_columns(panel)
    booster, it, _ = fit(train, valid, feats, c, LABEL)
    p = booster.predict(test[feats], num_iteration=it)
    y = test[LABEL].to_numpy()
    third = pd.qcut(pd.Series(p).rank(method="first"), 3, labels=["tief", "mittel", "hoch"])
    groups = (
        pd.DataFrame({"g": third, "y": y, "p": p})
        .groupby("g", observed=True)
        .agg(n=("y", "size"), predicted=("p", "mean"), observed=("y", "mean"))
        .reset_index()
    )
    res = {
        "best_iteration": it,
        "n_train": int(len(train)),
        "n_test": int(len(test)),
        "base_rate": float(y.mean()),
        "rate_all": float(rows[LABEL].mean()),
        "roc_auc": float(roc_auc_score(y, p)),
        "terciles": groups.to_dict("records"),
        "loss_otherwise": LOSS_OTHERWISE,
    }
    log.info(
        "Verlusthöhe: %.0f%% ohne Aktiven, AUC %.3f (%d Testzeilen)",
        100 * res["base_rate"],
        res["roc_auc"],
        res["n_test"],
    )
    return res


def fit_final_loss(panel: pd.DataFrame, out_dir: Path, n_iter: int, cfg: TrainConfig):
    """Endmodell für den Ausgang; gespeichert als ``model_final_noassets.txt``."""
    rows = _rows(panel)
    if len(rows) < MIN_ROWS or rows[LABEL].nunique() < 2:
        return None
    return fit_final(rows, out_dir, n_iter, _cfg(cfg), LABEL)


def loss_rate(p_noassets: np.ndarray | pd.Series, otherwise: float = LOSS_OTHERWISE):
    """Erwartete Verlustquote einer ungesicherten Forderung im Konkursfall."""
    return p_noassets + (1 - p_noassets) * otherwise
