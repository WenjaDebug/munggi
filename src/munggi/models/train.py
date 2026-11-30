"""Training, Out-of-time-Evaluation und Scoring.

Zeitliche Aufteilung (keine Information aus der Zukunft):
  * Training:   Schnappschüsse bis ``train_end``. Deren 12-Monats-Fenster endet spätestens
                beim ersten Test-Schnappschuss, sonst würde ein Konkurs in beiden Teilen auftauchen.
  * Validierung (Early Stopping): ein zufälliger Teil der *Firmen* aus dem Trainingszeitraum.
                Nach Firmen getrennt, damit das Modell keine einzelnen Firmen wiedererkennt.
  * Test:       Schnappschüsse ab ``test_start`` mit vollständig beobachtetem 12-Monats-Fenster

Negative Beispiele werden fürs Training unterabgetastet (``neg_frac``); die Wahrscheinlichkeiten
werden danach exakt auf die echte Basisrate zurückgerechnet (Prior-Korrektur).
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from munggi.features.panel import SHORT_HORIZONS, dissolving, feature_columns

log = logging.getLogger(__name__)

FEATURE_LABELS = {
    "known_years": "Jahre im SHAB nachweisbar",
    "gap_prev_days": "Tage seit vorheriger Meldung",
    "r1_persons_out": "Austritte von Personen im Quartal",
    "q_since_event": "Quartale seit letzter Meldung",
    "cum_ev": "HR-Meldungen gesamt",
    "r1_ev": "HR-Meldungen im Quartal",
    "r4_ev": "HR-Meldungen 12 Mt.",
    "r8_ev": "HR-Meldungen 24 Mt.",
    "cum_sb": "Betreibungs-Meldungen gesamt",
    "r1_sb": "Betreibungs-Meldungen im Quartal",
    "r4_sb": "Betreibungs-Meldungen 12 Mt.",
    "r8_sb": "Betreibungs-Meldungen 24 Mt.",
    "cum_sb_pay": "Zahlungsbefehle gesamt",
    "r4_sb_pay": "Zahlungsbefehle 12 Mt.",
    "r8_sb_pay": "Zahlungsbefehle 24 Mt.",
    "r4_sb_seize": "Pfändungen 12 Mt.",
    "r8_sb_seize": "Pfändungen 24 Mt.",
    "r4_sb_threat": "Konkursandrohungen 12 Mt.",
    "r8_sb_threat": "Konkursandrohungen 24 Mt.",
    "addr_firms": "Firmen an derselben Adresse",
    "addr_bankrupt": "Konkurse an derselben Adresse",
    "seat_firms": "Firmen in der Sitzgemeinde",
    "seat_bankrupt": "Konkurse in der Sitzgemeinde",
    "seat_rate": "Konkursquote der Sitzgemeinde",
    "persons_731b": "Personen mit früherer Zwangsauflösung (Art. 731b OR)",
    "max_mandates": "Höchste Mandatszahl einer Person",
    "persons_active": "Aktive Personen (seit Datenbeginn eingetragen)",
    "age_years": "Alter seit Gründung",
    "peer_wave": "Konkurswelle in Branche und Kanton",
    "aud_firms": "Kunden der Revisionsstelle",
    "aud_bankrupt": "Konkurse bei Kunden der Revisionsstelle",
    "aud_rate": "Konkursquote bei Kunden der Revisionsstelle",
    "co_firms": "Firmen beim selben Domizilgeber",
    "co_bankrupt": "Konkurse beim selben Domizilgeber",
    "co_rate": "Konkursquote beim selben Domizilgeber",
    "net_firms": "Über Personen verbundene Firmen",
    "no_address": "Ohne eigene Geschäftsadresse",
    "persons_known": "Bekannte Personen der Firma",
    "persons_bankrupt": "Personen mit früherem Firmenkonkurs",
    "share_persons_bankrupt": "Anteil Personen mit früherem Firmenkonkurs",
    "log_capital": "Kapital",
    "paid_ratio": "Liberierungsquote",
    "opting_out": "Ohne Revision (Opting-out)",
    "purpose_len": "Länge Zweckbeschreibung",
    "purpose_group": "Zweck-Gruppe (Textmodell)",
    **{f"purpose_pc{i}": "Inhalt der Zweckbeschreibung (Textmodell)" for i in range(8)},
    "legal_form": "Rechtsform",
    "canton": "Kanton",
    "sector": "Branche",
}
_EVENT_DE = {
    "name": "Namensänderungen",
    "seat": "Sitzverlegungen",
    "address": "Adressänderungen",
    "purpose": "Zweckänderungen",
    "cap_nominal": "Kapitaländerungen",
    "cap_paid": "Liberierungen",
    "cap_other": "andere Kapitaländerungen",
    "legal_status": "Rechtsformwechsel",
    "liq_731b": "Auflösungen Art. 731b OR",
    "liq_normal": "Liquidationsbeschlüsse",
    "suspension": "Einstellungen",
    "reentry": "Wiedereintragungen",
}
_EVENT_DE.update(
    {
        "persons_out": "Meldungen mit Austritten",
        "persons_in": "Meldungen mit Eintritten",
        "auditor": "Meldungen zur Revisionsstelle",
        "opting_out_new": "Verzicht auf Revision",
        "co_address": "c/o- oder Domiziladresse",
        "liquidator": "Liquidator genannt",
        "in_liquidation": "«in Liquidation»",
        "management": "Änderungen der Leitung",
        "auditor_out": "Rücktritte der Revisionsstelle",
        "shell": "Sitzverlegung mit Namens- oder Personenwechsel",
        "canton_move": "Wechsel in anderen Kanton",
        "cap_down": "Kapitalherabsetzungen",
        "cap_up": "Kapitalerhöhungen",
        "people_out": "ausgeschiedene Personen",
        "distress": "Hinweise auf Überschuldung/Sanierung",
        "in_kind": "Sacheinlage oder Sachübernahme",
        "offset": "Liberierung durch Verrechnung",
        "mantle": "Mantel-Muster (Name, Zweck und Personen neu)",
        "wake": "Lange stille Firma wird umgebaut",
        "purpose_shift": "Stärke der Zweckänderung",
        "net_bankrupt": "Konkurse verbundener Firmen",
        "net_dissolved": "Auflösungen verbundener Firmen",
        "net_threat": "Konkursandrohungen bei verbundenen Firmen",
    }
)
for _k, _v in _EVENT_DE.items():
    FEATURE_LABELS[f"cum_{_k}"] = f"{_v} gesamt"
    FEATURE_LABELS[f"r4_{_k}"] = f"{_v} 12 Mt."
    FEATURE_LABELS[f"r8_{_k}"] = f"{_v} 24 Mt."


@dataclass
class TrainConfig:
    # Konkurspublikationen (KK) sind erst ab Ende 2021 vollständig; frühere Zeitpunkte hätten
    # unvollständige Labels und dienen nur noch als Vorgeschichte für die Merkmale.
    train_start: str = "2021-09-30"
    train_end: str = "2024-03-31"
    valid_frac: float = 0.15
    test_start: str = "2025-03-31"
    test_end: str | None = None
    neg_frac: float = 0.25
    max_rounds: int = 1200  # 2 CPU-Kerne: Obergrenze hält jeden Fit unter ~20 Minuten
    seed: int = 0
    lgb_params: dict = field(
        default_factory=lambda: {
            "objective": "binary",
            "learning_rate": 0.08,
            "num_leaves": 31,
            "min_child_samples": 500,
            "feature_fraction": 0.8,
            "bagging_fraction": 0.8,
            "bagging_freq": 1,
            "lambda_l2": 5.0,
            "max_bin": 63,  # schneller, kaum Güteverlust
            "num_threads": 2,
            "verbose": -1,
        }
    )


def _prior_correct(p: np.ndarray, neg_frac: float) -> np.ndarray:
    """Rechnet Wahrscheinlichkeiten aus einem Training mit unterabgetasteten Negativen zurück."""
    odds = p / np.clip(1 - p, 1e-12, None)
    odds *= neg_frac
    return odds / (1 + odds)


def _subsample(df: pd.DataFrame, neg_frac: float, seed: int, label: str = "y") -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    keep = (df[label] == 1).to_numpy() | (rng.random(len(df)) < neg_frac)
    return df.loc[keep]


def metrics(y: np.ndarray, p: np.ndarray) -> dict:
    from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

    order = np.argsort(-p)
    ys = y[order]
    base = float(y.mean())
    out = {
        "n": int(len(y)),
        "positives": int(y.sum()),
        "base_rate": base,
        "roc_auc": float(roc_auc_score(y, p)),
        "pr_auc": float(average_precision_score(y, p)),
        "brier": float(brier_score_loss(y, p)),
        "mean_pred": float(p.mean()),
    }
    for share in (0.01, 0.05, 0.10):
        top = max(1, int(len(y) * share))
        hit = float(ys[:top].mean())
        out[f"precision_top{int(share * 100)}"] = hit
        out[f"lift_top{int(share * 100)}"] = hit / base if base > 0 else float("nan")
        out[f"recall_top{int(share * 100)}"] = float(ys[:top].sum() / max(1, y.sum()))
    return out


def calibration_table(y: np.ndarray, p: np.ndarray, bins: int = 10) -> pd.DataFrame:
    q = pd.qcut(pd.Series(p).rank(method="first"), bins, labels=False)
    return (
        pd.DataFrame({"bin": q, "y": y, "p": p})
        .groupby("bin")
        .agg(n=("y", "size"), predicted=("p", "mean"), observed=("y", "mean"))
        .reset_index()
    )


def _baseline_logit(train: pd.DataFrame, test: pd.DataFrame, feats: list[str]) -> np.ndarray:
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    num = [f for f in feats if str(train[f].dtype) != "category"]

    def prep(df: pd.DataFrame) -> np.ndarray:
        x = df[num].astype("float64")
        x = np.sign(x) * np.log1p(np.abs(x))
        return x.fillna(0).to_numpy()

    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500, C=0.5))
    model.fit(prep(train), train["y"].to_numpy())
    return model.predict_proba(prep(test))[:, 1]


def split(panel: pd.DataFrame, cfg: TrainConfig):
    """Train / Validierung (andere Firmen, gleicher Zeitraum) / Test (später, ohne Überlappung)."""
    known = panel[panel["label_known"]]
    snap = known["snapshot"]
    train_end, test_start = pd.Timestamp(cfg.train_end), pd.Timestamp(cfg.test_start)
    if train_end + pd.Timedelta(days=365) > test_start:
        raise ValueError("Trainings-Labels würden in den Testzeitraum reichen (Leakage).")
    in_train = known[(snap >= pd.Timestamp(cfg.train_start)) & (snap <= train_end)]
    firms = in_train["uid"].unique()
    rng = np.random.default_rng(cfg.seed)
    valid_firms = set(rng.choice(firms, size=int(len(firms) * cfg.valid_frac), replace=False))
    is_valid = in_train["uid"].isin(valid_firms)
    in_test = snap >= test_start
    if cfg.test_end:
        in_test &= snap <= pd.Timestamp(cfg.test_end)
    train, valid, test = in_train[~is_valid], in_train[is_valid], known[in_test]
    log.info("Train %d / Valid %d / Test %d Zeilen", len(train), len(valid), len(test))
    return train, valid, test


def fit(
    train: pd.DataFrame, valid: pd.DataFrame, feats: list[str], cfg: TrainConfig, label: str = "y"
):
    """LightGBM mit Early Stopping auf der Validierung. Gibt (Modell, beste Runde, AP) zurück."""
    import lightgbm as lgb

    tr = _subsample(train, cfg.neg_frac, cfg.seed, label)
    dtrain = lgb.Dataset(tr[feats], tr[label], categorical_feature="auto", free_raw_data=False)
    dvalid = lgb.Dataset(valid[feats], valid[label], reference=dtrain)
    booster = lgb.train(
        {**cfg.lgb_params, "metric": "average_precision", "seed": cfg.seed},
        dtrain,
        num_boost_round=cfg.max_rounds,
        valid_sets=[dvalid],
        callbacks=[lgb.early_stopping(60, verbose=False), lgb.log_evaluation(200)],
    )
    best_iter = booster.best_iteration or booster.current_iteration()
    ap = float(booster.best_score["valid_0"]["average_precision"])
    return booster, int(best_iter), ap


def train_and_evaluate(panel: pd.DataFrame, out_dir: Path, cfg: TrainConfig | None = None) -> dict:
    cfg = cfg or TrainConfig()
    out_dir.mkdir(parents=True, exist_ok=True)
    feats = feature_columns(panel)
    train, valid, test = split(panel, cfg)
    booster, best_iter, valid_ap = fit(train, valid, feats, cfg)
    tr = _subsample(train, cfg.neg_frac, cfg.seed)

    p_test = _prior_correct(booster.predict(test[feats], num_iteration=best_iter), cfg.neg_frac)
    y_test = test["y"].to_numpy()
    p_base = _baseline_logit(tr, test, feats)
    p_base = _prior_correct(p_base, cfg.neg_frac)

    result = {
        "config": asdict(cfg),
        "best_iteration": int(best_iter),
        "valid_pr_auc_subsampled": valid_ap,
        "rows": {"train": len(train), "valid": len(valid), "test": len(test)},
        "test_lightgbm": metrics(y_test, p_test),
        "test_baseline_logit": metrics(y_test, p_base),
    }
    imp = pd.DataFrame(
        {
            "feature": feats,
            "label": [FEATURE_LABELS.get(f, f) for f in feats],
            "gain": booster.feature_importance("gain", iteration=best_iter),
        }
    ).sort_values("gain", ascending=False)
    imp["gain_share"] = imp["gain"] / imp["gain"].sum()
    result["top_features"] = imp.head(15)[["label", "gain_share"]].to_dict("records")

    booster.save_model(str(out_dir / "model_eval.txt"), num_iteration=best_iter)
    imp.to_csv(out_dir / "feature_importance.csv", index=False)
    calibration_table(y_test, p_test).to_csv(out_dir / "calibration_test.csv", index=False)
    cols = ("uid", "snapshot", "y", "y_3m", "y_6m", "canton", "sector", "legal_form", "age_years")
    keep = [c for c in cols if c in test]
    test[keep].assign(p=p_test, dissolving=dissolving(test).to_numpy()).to_parquet(
        out_dir / "test_predictions.parquet"
    )
    (out_dir / "metrics.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False, default=str)
    )
    _plots(y_test, p_test, p_base, imp, out_dir)
    return result


def fit_final(
    panel: pd.DataFrame,
    out_dir: Path,
    n_iter: int,
    cfg: TrainConfig | None = None,
    label: str = "y",
):
    """Endmodell auf allen beschrifteten Daten (für das Scoring heute)."""
    import lightgbm as lgb

    cfg = cfg or TrainConfig()
    feats = feature_columns(panel)
    known = panel[panel["label_known"] & (panel["snapshot"] >= pd.Timestamp(cfg.train_start))]
    known = _subsample(known, cfg.neg_frac, cfg.seed, label)
    booster = lgb.train(
        {**cfg.lgb_params, "seed": cfg.seed},
        lgb.Dataset(known[feats], known[label], categorical_feature="auto"),
        num_boost_round=int(n_iter * 1.1),
    )
    suffix = "" if label == "y" else f"_{label[2:]}"
    booster.save_model(str(out_dir / f"model_final{suffix}.txt"))
    return booster


def evaluate_horizons(panel: pd.DataFrame, cfg: TrainConfig) -> list[dict]:
    """Güte für kürzere Horizonte (3 und 6 Monate) mit demselben zeitlichen Split."""
    feats = feature_columns(panel)
    train, valid, test = split(panel, cfg)
    rows = []
    for months in SHORT_HORIZONS:
        label = f"y_{months}m"
        if label not in panel or test[label].sum() == 0:
            continue
        booster, it, _ = fit(train, valid, feats, cfg, label)
        p = _prior_correct(booster.predict(test[feats], num_iteration=it), cfg.neg_frac)
        m = metrics(test[label].to_numpy(), p)
        rows.append({"months": months, "best_iteration": it, **m})
    return rows


def score_latest(
    panel: pd.DataFrame,
    booster,
    neg_frac: float,
    top_reasons: int = 3,
    short_boosters: dict | None = None,
    loss_booster=None,
) -> pd.DataFrame:
    """Risiko aller heute bewerteten Firmen: Wahrscheinlichkeit, Ratingklasse und Begründungen.

    Kalibrierung: Die Wahrscheinlichkeiten werden auf der Logit-Skala so verschoben, dass sie
    im jüngsten vollständig beobachteten Quartal die dort tatsächlich gemessene Konkursrate
    treffen. So folgt das Rating dem aktuellen Konkursniveau statt dem Mittel der Trainingsjahre.
    """
    from munggi.models.scoring import apply_shift, explain, rating, rating_label, shift_to_rate

    feats = feature_columns(panel)
    known = panel[panel["label_known"]]
    recent = known[known["snapshot"] == known["snapshot"].max()]
    p_recent = _prior_correct(booster.predict(recent[feats]), neg_frac)
    shift = shift_to_rate(p_recent, float(recent["y"].mean()))

    latest = panel[panel["is_latest"]].copy()
    p = apply_shift(_prior_correct(booster.predict(latest[feats]), neg_frac), shift)
    contrib = booster.predict(latest[feats], pred_contrib=True)[:, :-1]
    ups, downs = explain(contrib, latest, feats, FEATURE_LABELS, k=top_reasons)
    cols = ["uid", "company_name", "seat", "canton", "legal_form", "sector", "purpose_group"]
    cols = [c for c in cols if c in latest]
    out = latest[cols].copy()
    # Kürzere Horizonte, gleich kalibriert; ein kürzerer Horizont kann nie riskanter sein
    prev = None
    for months, b in sorted((short_boosters or {}).items()):
        label = f"y_{months}m"
        s_h = shift_to_rate(
            _prior_correct(b.predict(recent[feats]), neg_frac), float(recent[label].mean())
        )
        p_h = apply_shift(_prior_correct(b.predict(latest[feats]), neg_frac), s_h)
        p_h = np.minimum(p_h, p) if prev is None else np.clip(p_h, prev, p)
        out[f"p_{months}m"] = p_h
        prev = p_h
    out["p_12m"] = p
    if loss_booster is not None:
        # Falls es zum Konkurs kommt: Wahrscheinlichkeit, dass er mangels Aktiven eingestellt wird
        out["p_noassets"] = loss_booster.predict(latest[feats]).astype("float32")
    out["rating"] = rating(p)
    out["rating_label"] = [rating_label(r) for r in out["rating"]]
    out["risk_percentile"] = out["p_12m"].rank(pct=True)
    out["reasons"] = ups
    out["protective"] = downs
    out["status"] = np.where(dissolving(latest).to_numpy(), "in Auflösung", "aktiv")
    out.attrs["calibration_shift"] = shift
    out.attrs["calibration_snapshot"] = str(recent["snapshot"].max().date())
    out.attrs["calibration_rate"] = float(recent["y"].mean())
    return out.sort_values("p_12m", ascending=False).reset_index(drop=True)


def score_history(
    panel: pd.DataFrame, booster, neg_frac: float, shift: float, quarters: int = 8
) -> pd.DataFrame:
    """Verlauf: Risiko jeder Firma in den letzten ``quarters`` Quartalen (für die App).

    Gleiches Endmodell und gleiche Kalibrierung wie heute, damit eine Veränderung im Verlauf
    von der Firma kommt und nicht von einem anderen Modell.
    """
    from munggi.models.scoring import apply_shift, rating

    feats = feature_columns(panel)
    snaps = np.sort(panel["snapshot"].unique())[-quarters:]
    rows = panel[panel["snapshot"].isin(snaps)]
    p = apply_shift(_prior_correct(booster.predict(rows[feats]), neg_frac), shift)
    out = rows[["uid", "snapshot"]].copy()
    out["p_12m"] = p.astype("float32")
    out["rating"] = rating(p)
    return out.reset_index(drop=True)


def _plots(y, p, p_base, imp: pd.DataFrame, out_dir: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import precision_recall_curve, roc_curve

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    for name, pred, color in (("LightGBM", p, "#1f4e79"), ("Logit-Baseline", p_base, "#bbbbbb")):
        fpr, tpr, _ = roc_curve(y, pred)
        axes[0].plot(fpr, tpr, label=name, color=color)
        prec, rec, _ = precision_recall_curve(y, pred)
        axes[1].plot(rec, prec, label=name, color=color)
    axes[0].plot([0, 1], [0, 1], ls=":", color="#999")
    axes[0].set(title="ROC (Test 2025)", xlabel="Fehlalarmrate", ylabel="Trefferquote")
    axes[1].axhline(y.mean(), ls=":", color="#999")
    axes[1].set(title="Precision-Recall (Test 2025)", xlabel="Recall", ylabel="Precision")
    cal = calibration_table(y, p)
    axes[2].plot(cal["predicted"], cal["observed"], "o-", color="#1f4e79")
    lim = max(cal["predicted"].max(), cal["observed"].max())
    axes[2].plot([0, lim], [0, lim], ls=":", color="#999")
    axes[2].set(title="Kalibrierung (Dezile)", xlabel="vorhergesagt", ylabel="beobachtet")
    for ax in axes[:2]:
        ax.legend()
    fig.tight_layout()
    fig.savefig(out_dir / "evaluation.png", dpi=150)
    plt.close(fig)

    top = imp.head(15).iloc[::-1]
    fig, ax = plt.subplots(figsize=(7, 5))
    ax.barh(top["label"], top["gain_share"], color="#1f4e79")
    ax.set(title="Wichtigste Merkmale (Anteil Gain)", xlabel="Anteil")
    fig.tight_layout()
    fig.savefig(out_dir / "feature_importance.png", dpi=150)
    plt.close(fig)
