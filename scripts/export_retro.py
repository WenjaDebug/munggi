"""Rückblick für die Website: echte Firmen, die in Konkurs gingen und gelöscht sind.

Gezeigt wird, was Munggi in den Quartalen vor dem Konkurs gesagt hätte. Dafür dient das
Modell aus der Evaluation (``model_eval.txt``, trainiert mit Zeitpunkten bis März 2024), damit
kein gezeigter Konkurs im Training als Konkurs vorkam. Auswahl:

* Konkurs (erste Konkursmeldung im SHAB) ab April 2025, also nach dem Trainingszeitraum
* danach aus dem Handelsregister gelöscht: Die Firma existiert rechtlich nicht mehr
* nur AG, GmbH und Genossenschaft, also keine Einzelunternehmen und keine Personengesellschaften
* Firmen, deren Name einen Personennamen enthält, werden von Hand ausgeschlossen (``--exclude``)
* Zufallsstichprobe, damit Treffer und verpasste Fälle im echten Verhältnis vorkommen

    python scripts/export_retro.py --list            # Stichprobe zur Durchsicht ausgeben
    python scripts/export_retro.py --exclude CHE-...,CHE-...   # public/retro.json schreiben
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from munggi.config import get_settings
from munggi.features.panel import CATEGORY_STATIC, FEATURES
from munggi.models.reasons import LEGAL_FORMS, SECTORS
from munggi.models.scoring import explain, rating, rating_label
from munggi.models.train import FEATURE_LABELS, _prior_correct

ROOT = Path(__file__).parents[1]
OUT = ROOT / "public" / "retro.json"
FORMS = {"0106", "0107", "0108"}
BANKRUPT_KINDS = {"Vorläufige Konkursanzeige", "Konkurspublikation und Schuldenruf"}
SINCE = pd.Timestamp("2025-04-01")
SAMPLE = 30
CANDIDATES = 60
SEED = 11


def _forms(s: pd.Series) -> pd.Series:
    return s.astype(str).str.replace(r"\.0$", "", regex=True).str.zfill(4)


def cases(s) -> pd.DataFrame:
    """Alle Firmen mit Konkurs ab ``SINCE`` und späterer Löschung, mit Daten."""
    tl = pd.read_parquet(s.processed_dir / "timeline.parquet")
    bd = tl[tl["kind"].isin(BANKRUPT_KINDS)].groupby("uid")["pub_date"].min().rename("bankrupt")
    deleted = tl[tl["kind"] == "Löschung"].groupby("uid")["pub_date"].max().rename("deleted")
    kk03 = tl[tl["kind"] == "Einstellung des Konkursverfahrens"].groupby("uid").size()
    c = pd.concat([bd, deleted], axis=1, join="inner")
    c = c[(c["bankrupt"] >= SINCE) & (c["deleted"] > c["bankrupt"])]
    c["no_assets"] = c.index.isin(kk03.index)
    return c


def _align(df: pd.DataFrame, booster, feats: list[str]) -> pd.DataFrame:
    """Kategorien wie im Training setzen (beim gefilterten Lesen fehlen sonst Werte)."""
    cat_cols = [f for f in feats if f in CATEGORY_STATIC]
    for col, cats in zip(cat_cols, booster.pandas_categorical or [], strict=False):
        df[col] = pd.Categorical(df[col].astype(object), categories=cats)
    return df


def load_rows(s, uids: set[str] | None, snapshots=None) -> pd.DataFrame:
    path = s.processed_dir / "panel.parquet"
    names = set(pq.read_schema(path).names)
    meta = ["uid", "snapshot", "company_name", "seat", "canton", "legal_form", "sector"]
    cols = [c for c in dict.fromkeys([*meta, *FEATURES]) if c in names]
    filt = []
    if uids is not None:
        filt.append(("uid", "in", sorted(uids)))
    if snapshots is not None:
        filt.append(("snapshot", "in", list(snapshots)))
    return pd.read_parquet(path, columns=cols, filters=filt or None)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--exclude", default="")
    a = ap.parse_args()
    s = get_settings()
    cfg = json.loads((s.models_dir / "metrics.json").read_text())["config"]
    booster = lgb.Booster(model_file=str(s.models_dir / "model_eval.txt"))
    feats = booster.feature_name()

    c = cases(s)
    rows = _align(load_rows(s, set(c.index)), booster, feats)
    rows["form_code"] = _forms(rows["legal_form"])
    last = rows.sort_values("snapshot").groupby("uid").tail(1).set_index("uid")
    ok = last[last["form_code"].isin(FORMS)].index
    c = c.loc[c.index.intersection(ok)]
    rows = rows[rows["uid"].isin(c.index)]
    rows = rows.join(c, on="uid")
    rows = rows[rows["snapshot"] < rows["bankrupt"]]
    rows["months"] = ((rows["bankrupt"] - rows["snapshot"]).dt.days / 30.44).round().astype(int)
    rows = rows[rows["months"] <= 24]

    # Rang unter allen Firmen desselben Stichtags (gleiches Modell)
    snaps = sorted(rows["snapshot"].unique())
    pct, mean_all = {}, {}
    for snap in snaps:
        all_rows = _align(load_rows(s, None, [snap]), booster, feats)
        p_all = np.sort(_prior_correct(booster.predict(all_rows[feats]), cfg["neg_frac"]))
        pct[snap] = p_all
        mean_all[snap] = float(p_all.mean())
        del all_rows
    rows["p"] = _prior_correct(booster.predict(rows[feats]), cfg["neg_frac"])
    rows["rating"] = rating(rows["p"].to_numpy())
    rows["top"] = [
        1 - np.searchsorted(pct[sn], p, side="left") / len(pct[sn])
        for sn, p in zip(rows["snapshot"], rows["p"], strict=True)
    ]

    # Kennzahl über alle Fälle: Klasse rund 9 bis 12 Monate vor dem Konkurs
    early = rows[(rows["months"] >= 9) & (rows["months"] <= 12)].sort_values("months")
    early = early.groupby("uid").tail(1)
    summary = {
        "cases": int(c.shape[0]),
        "withEarly": int(early.shape[0]),
        "classShare": {
            k: round(float(v), 4)
            for k, v in early["rating"].value_counts(normalize=True).sort_index().items()
        },
        "top10": round(float((early["top"] <= 0.10).mean()), 4),
        "top5": round(float((early["top"] <= 0.05).mean()), 4),
        "since": str(SINCE.date()),
        # Bilanz: Rang im Mittel (Anteil Firmen, die riskanter eingestuft waren) und Risiko im
        # Vergleich zur durchschnittlichen Firma am selben Stichtag. 1 - mittlerer Rang
        # entspricht der ROC-AUC gegenüber allen Firmen.
        "medianTop": round(float(early["top"].median()), 4),
        "auc": round(float(1 - early["top"].mean()), 4),
        "meanP": round(float(early["p"].mean()), 5),
        "meanAll": round(float(np.mean([mean_all[sn] for sn in early["snapshot"]])), 5),
        "byLead": [
            {
                "from": lo,
                "to": hi,
                "n": int(g.shape[0]),
                "top10": round(float((g["top"] <= 0.10).mean()), 4),
                "top25": round(float((g["top"] <= 0.25).mean()), 4),
                "medianTop": round(float(g["top"].median()), 4),
            }
            for lo, hi in ((1, 3), (4, 6), (7, 9), (10, 12), (13, 18), (19, 24))
            if (
                g := rows[(rows["months"] >= lo) & (rows["months"] <= hi)]
                .sort_values("months")
                .groupby("uid")
                .head(1)
            ).shape[0]
        ],
    }

    rng = np.random.default_rng(SEED)
    pool = early["uid"].to_numpy()
    pick = list(rng.permutation(pool)[:CANDIDATES])
    if a.list:
        for uid in pick:
            r = last.loc[uid]
            print(f"{uid}  {r['company_name']}  ({r['seat']})")
        print(json.dumps(summary, ensure_ascii=False))
        return

    excluded = {u.strip() for u in a.exclude.split(",") if u.strip()}
    pick = [u for u in pick if u not in excluded][:SAMPLE]
    tl = pd.read_parquet(s.processed_dir / "timeline.parquet", filters=[("uid", "in", pick)])
    firms = []
    for uid in pick:
        h = rows[rows["uid"] == uid].sort_values("snapshot")
        head = h[(h["months"] >= 9) & (h["months"] <= 12)].iloc[-1]
        contrib = booster.predict(h[feats], pred_contrib=True)[:, :-1]
        ups, downs = explain(contrib, h, feats, FEATURE_LABELS, k=3)
        i = h.index.get_loc(head.name)
        info = last.loc[uid]
        ev = tl[(tl["uid"] == uid) & (tl["pub_date"] >= head["snapshot"] - pd.Timedelta(days=730))]
        firms.append(
            {
                "uid": uid,
                "name": str(info["company_name"]),
                "seat": str(info["seat"]),
                "canton": str(info["canton"]),
                "form": LEGAL_FORMS.get(info["form_code"], info["form_code"]),
                "sector": SECTORS.get(info["sector"], str(info["sector"])),
                "bankrupt": str(head["bankrupt"].date()),
                "deleted": str(head["deleted"].date()),
                "noAssets": bool(head["no_assets"]),
                "early": {
                    "date": str(head["snapshot"].date()),
                    "months": int(head["months"]),
                    "p": round(float(head["p"]), 5),
                    "rating": head["rating"],
                    "label": rating_label(head["rating"]),
                    "top": round(float(head["top"]), 4),
                    "reasons": ups[i].split(" · "),
                    "protective": downs[i],
                },
                "history": [
                    {
                        "date": str(x.snapshot.date()),
                        "months": int(x.months),
                        "p": round(float(x.p), 5),
                        "rating": x.rating,
                    }
                    for x in h.itertuples()
                ],
                "events": [
                    {
                        "date": str(e.pub_date.date()),
                        "kind": e.kind,
                        "detail": e.detail or "",
                        "id": e.id,
                    }
                    for e in ev.sort_values("pub_date").itertuples()
                ],
            }
        )
    firms.sort(key=lambda f: f["bankrupt"], reverse=True)
    OUT.write_text(json.dumps({"summary": summary, "firms": firms}, ensure_ascii=False, indent=1))
    print(f"{OUT}: {len(firms)} Firmen", json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
