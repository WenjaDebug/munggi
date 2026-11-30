"""Prüft, ob «schon länger in hoher Klasse» zusätzliches Risiko bedeutet.

Für Firmen mit gleicher Klasse im selben Quartal wird die tatsächliche Konkursrate verglichen,
getrennt danach, wie viele Quartale direkt davor die Firma schon in dieser Klasse oder
schlechter lag. Modell aus der Evaluation, nur Stichtage im Testzeitraum mit bekanntem Ausgang.

    python scripts/analyze_persistence.py
"""

from __future__ import annotations

import json

import lightgbm as lgb
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from munggi.config import get_settings
from munggi.features.panel import CATEGORY_STATIC, FEATURES
from munggi.models.scoring import rating
from munggi.models.train import _prior_correct

ORDER = {c: i for i, c in enumerate("ABCDEFG")}


def main() -> None:
    s = get_settings()
    cfg = json.loads((s.models_dir / "metrics.json").read_text())["config"]
    booster = lgb.Booster(model_file=str(s.models_dir / "model_eval.txt"))
    feats = booster.feature_name()
    path = s.processed_dir / "panel.parquet"
    names = set(pq.read_schema(path).names)
    cols = [
        c for c in dict.fromkeys(["uid", "snapshot", "y", "label_known", *FEATURES]) if c in names
    ]
    start = pd.Timestamp(cfg["test_start"]) - pd.DateOffset(months=9)
    df = pd.read_parquet(path, columns=cols, filters=[("snapshot", ">=", start)])
    cat_cols = [f for f in feats if f in CATEGORY_STATIC]
    for col, cats in zip(cat_cols, booster.pandas_categorical or [], strict=False):
        df[col] = pd.Categorical(df[col].astype(object), categories=cats)
    df["p"] = _prior_correct(booster.predict(df[feats]), cfg["neg_frac"])
    df = df[["uid", "snapshot", "y", "label_known", "p"]].sort_values(["uid", "snapshot"])
    df["r"] = pd.Series(rating(df["p"].to_numpy()), index=df.index).map(ORDER)

    # Wie viele Quartale direkt davor mindestens so schlecht wie heute (0, 1, 2, 3+)
    g = df.groupby("uid")
    run = np.zeros(len(df), dtype=int)
    still = np.ones(len(df), dtype=bool)
    for lag in (1, 2, 3):
        prev_r = g["r"].shift(lag)
        prev_s = g["snapshot"].shift(lag)
        ok = (prev_r >= df["r"]) & (prev_s == df["snapshot"] - pd.offsets.QuarterEnd(lag))
        still &= ok.to_numpy()
        run += still
    df["run"] = np.minimum(run, 3)

    t = df[(df["snapshot"] >= pd.Timestamp(cfg["test_start"])) & df["label_known"]]
    out = (
        t[t["r"] >= ORDER["C"]]
        .groupby(["r", "run"])
        .agg(firms=("y", "size"), observed=("y", "mean"), predicted=("p", "mean"))
        .reset_index()
    )
    out["r"] = out["r"].map({v: k for k, v in ORDER.items()})
    pd.set_option("display.width", 120)
    print(out.to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    # Kontrolle mit gleicher vorhergesagter Wahrscheinlichkeit: Rate pro p-Dezil, nach Dauer
    hi = t[t["r"] >= ORDER["D"]].copy()
    hi["pbin"] = pd.qcut(hi["p"], 5, labels=False)
    tab = hi.groupby(["pbin", hi["run"] > 0]).agg(
        firms=("y", "size"), observed=("y", "mean"), predicted=("p", "mean")
    )
    print(tab.to_string(float_format=lambda v: f"{v:.4f}"))


if __name__ == "__main__":
    main()
