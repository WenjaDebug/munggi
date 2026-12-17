"""Ausführliche Auswertung: Parametersuche, zweiter Zeitraum, Merkmalsgruppen, Nutzen in CHF.

Alles hier nutzt dieselbe zeitliche Aufteilung wie ``train.py``. Ausgewählt wird nur anhand der
Validierung (andere Firmen im Trainingszeitraum); der Testzeitraum dient ausschliesslich der
Berichterstattung.
"""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from munggi.features.panel import TEXT_FLAGS, feature_columns
from munggi.models.loss import evaluate as evaluate_loss
from munggi.models.reasons import LEGAL_FORMS
from munggi.models.train import (
    TrainConfig,
    _prior_correct,
    evaluate_horizons,
    fit,
    metrics,
    split,
    train_and_evaluate,
)
from munggi.models.validation import validate

log = logging.getLogger(__name__)

# Kandidaten für die Parametersuche (klein gehalten, 2 CPU-Kerne)
PARAM_GRID = [
    {},
    {"num_leaves": 63, "min_child_samples": 300},
    {"num_leaves": 15, "min_child_samples": 1000, "feature_fraction": 0.6, "lambda_l2": 20.0},
]

# Zweiter, früherer Zeitraum als Stabilitätscheck (Rolling Origin)
BACKTEST = {"train_end": "2023-09-30", "test_start": "2024-09-30", "test_end": "2024-12-31"}

_TEXT = (*TEXT_FLAGS, "shell", "canton_move")
GROUPS = {
    "Personen-Netzwerk": lambda f: (
        f.startswith(("persons_", "share_persons"))
        or "net_" in f
        or f in ("max_mandates", "r4_people_out", "r8_people_out")
    ),
    "Adresse und Gemeinde": lambda f: f.startswith(("addr_", "seat_")) or f == "no_address",
    "Betreibungen (SB)": lambda f: "_sb" in f,
    "Meldungstexte": lambda f: any(f.endswith(f"_{t}") for t in _TEXT),
    "Kapital": lambda f: f in ("log_capital", "paid_ratio") or f.endswith(("_cap_down", "_cap_up")),
    "Zweck und Branche": lambda f: f.startswith("purpose_") or f == "sector",
    "Vorgeschichte": lambda f: f in ("known_years", "gap_prev_days"),
    "Mantel-Muster und Alter": lambda f: (
        f.endswith(("_mantle", "_wake", "_purpose_shift")) or f == "age_years"
    ),
    "Dienstleister-Risiko": lambda f: f.startswith(("aud_", "co_")),
    "Konkurswelle im Umfeld": lambda f: f == "peer_wave",
}

# Annahmen für die Nutzenrechnung: bewusst einfach und offen gelegt.
ECONOMICS = {
    "portfolio_firms": 10_000,
    "exposure_chf": 10_000,  # offene Forderung je Geschäftskunde
    "loss_given_default": 0.9,  # Ungesicherte Gläubiger erhalten im Konkurs meist wenig zurück
    "mitigation": 0.5,  # Anteil des Verlusts, der durch Vorkasse/Limite vermieden wird
    "review_cost_chf": 50,  # Prüfaufwand je markierter Firma
}


def economics(test_metrics: dict, a: dict = ECONOMICS) -> list[dict]:
    """Was bringt es einem Lieferanten mit ``portfolio_firms`` Geschäftskunden?"""
    n, base = a["portfolio_firms"], test_metrics["base_rate"]
    bankrupt = n * base
    loss_per = a["exposure_chf"] * a["loss_given_default"] * a["mitigation"]
    rows = []
    for share in (1, 5, 10):
        flagged = n * share / 100
        caught = bankrupt * test_metrics[f"recall_top{share}"]
        caught_random = bankrupt * share / 100
        saved = caught * loss_per
        cost = flagged * a["review_cost_chf"]
        rows.append(
            {
                "top_share_pct": share,
                "flagged": round(flagged),
                "bankruptcies_in_portfolio": round(bankrupt, 1),
                "caught": round(caught, 1),
                "caught_random": round(caught_random, 1),
                "avoided_loss_chf": round(saved),
                "review_cost_chf": round(cost),
                "net_benefit_chf": round(saved - cost),
                "net_benefit_vs_random_chf": round((caught - caught_random) * loss_per),
            }
        )
    return rows


def _test_metrics(booster, test, feats, best_iter, cfg) -> dict:
    p = _prior_correct(booster.predict(test[feats], num_iteration=best_iter), cfg.neg_frac)
    return metrics(test["y"].to_numpy(), p)


def _short(m: dict) -> dict:
    keys = ("roc_auc", "pr_auc", "lift_top1", "recall_top10", "base_rate", "n", "positives")
    return {k: m[k] for k in keys}


def parameter_search(panel: pd.DataFrame, cfg: TrainConfig) -> tuple[TrainConfig, list[dict]]:
    feats = feature_columns(panel)
    train, valid, _ = split(panel, cfg)
    rows, best = [], (-1.0, cfg)
    for i, params in enumerate(PARAM_GRID):
        c = replace(cfg, lgb_params={**cfg.lgb_params, **params})
        _, it, ap = fit(train, valid, feats, c)
        log.info(
            "Suche %d/%d %s: Valid-AP %.4f (%d Runden)", i + 1, len(PARAM_GRID), params, ap, it
        )
        rows.append({"params": params, "valid_pr_auc": ap, "iterations": it})
        if ap > best[0]:
            best = (ap, c)
    return best[1], rows


def backtest(panel: pd.DataFrame, cfg: TrainConfig) -> dict:
    c = replace(cfg, **BACKTEST)
    feats = feature_columns(panel)
    train, valid, test = split(panel, c)
    if test.empty or test["y"].sum() == 0:
        return {}
    booster, it, _ = fit(train, valid, feats, c)
    return {**BACKTEST, **_short(_test_metrics(booster, test, feats, it, c))}


def ablation(panel: pd.DataFrame, cfg: TrainConfig) -> list[dict]:
    """Ohne jeweils eine Merkmalsgruppe: Wie viel Güte geht verloren?"""
    feats = feature_columns(panel)
    train, valid, test = split(panel, cfg)
    rows = []
    for name, rule in GROUPS.items():
        drop = [f for f in feats if rule(f)]
        if not drop:
            continue
        keep = [f for f in feats if f not in drop]
        booster, it, _ = fit(train, valid, keep, cfg)
        m = _short(_test_metrics(booster, test, keep, it, cfg))
        rows.append({"without": name, "n_features_dropped": len(drop), **m})
        log.info("Ohne %s: AUC %.3f, PR-AUC %.3f", name, m["roc_auc"], m["pr_auc"])
    return rows


def per_snapshot(pred: pd.DataFrame) -> list[dict]:
    from sklearn.metrics import average_precision_score, roc_auc_score

    out = []
    for snap, g in pred.groupby("snapshot"):
        if g["y"].nunique() < 2:
            continue
        out.append(
            {
                "snapshot": str(pd.Timestamp(snap).date()),
                "n": len(g),
                "base_rate": float(g["y"].mean()),
                "roc_auc": float(roc_auc_score(g["y"], g["p"])),
                "pr_auc": float(average_precision_score(g["y"], g["p"])),
            }
        )
    return out


def barometer(pred: pd.DataFrame, by: str) -> pd.DataFrame:
    """Beobachtete und vorhergesagte Konkursrate je Gruppe (nur Aggregate, keine Firmen)."""
    g = pred.groupby(by, observed=True).agg(
        firms=("y", "size"), observed=("y", "mean"), predicted=("p", "mean")
    )
    return g[g["firms"] >= 200].sort_values("observed", ascending=False).reset_index()


def _rate_before_test(panel: pd.DataFrame, cfg: TrainConfig) -> float | None:
    """Konkursrate des letzten Quartals, dessen 12 Monate zu Testbeginn schon abgelaufen waren.

    Genau diese Rate kennt man im Betrieb, wenn man das Modell für den Testzeitraum kalibriert.
    """
    known = panel[panel["snapshot"] <= pd.Timestamp(cfg.test_start) - pd.Timedelta(days=365)]
    if known.empty:
        return None
    rate = float(known.loc[known["snapshot"] == known["snapshot"].max(), "y"].mean())
    return rate if rate > 0 else None


def full_evaluation(panel: pd.DataFrame, out_dir: Path, cfg: TrainConfig | None = None) -> dict:
    cfg = cfg or TrainConfig()
    out_dir.mkdir(parents=True, exist_ok=True)

    best_cfg, search = parameter_search(panel, cfg)
    res = train_and_evaluate(panel, out_dir, best_cfg)
    res["search"] = search

    pred = pd.read_parquet(out_dir / "test_predictions.parquet")
    res["per_snapshot"] = per_snapshot(pred)
    from munggi.models.scoring import rating_table

    rt = rating_table(pred["y"].to_numpy(), pred["p"].to_numpy())
    rt.to_csv(out_dir / "rating_test.csv", index=False)
    res["rating_test"] = rt.to_dict("records")
    _plot_rating(rt, out_dir)
    # Getrennt: noch aktive Firmen (die eigentliche Frühwarnung) vs. bereits in Auflösung
    if "dissolving" in pred:
        act, dis = pred[~pred["dissolving"]], pred[pred["dissolving"]]
        res["test_active"] = metrics(act["y"].to_numpy(), act["p"].to_numpy())
        res["dissolving"] = {
            "share_of_rows": float(pred["dissolving"].mean()),
            "share_of_bankruptcies": float(dis["y"].sum() / max(1, pred["y"].sum())),
            "bankruptcy_rate": float(dis["y"].mean()) if len(dis) else None,
        }
    base = res.get("test_active", res["test_lightgbm"])
    res["economics"] = {"assumptions": ECONOMICS, "basis": "aktive Firmen", "rows": economics(base)}
    for col in ("canton", "sector", "legal_form"):
        if col in pred:
            barometer(pred, col).to_csv(out_dir / f"barometer_test_{col}.csv", index=False)

    res["validation"] = validate(pred, _rate_before_test(panel, best_cfg))
    res["horizons"] = evaluate_horizons(panel, best_cfg)
    res["loss"] = evaluate_loss(panel, best_cfg)
    res["backtest"] = backtest(panel, best_cfg)
    res["ablation"] = ablation(panel, best_cfg)
    (out_dir / "metrics.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False, default=str)
    )
    _plot_ablation(res, out_dir)
    write_markdown(res, out_dir)
    return {"result": res, "config": best_cfg}


def _plot_rating(rt: pd.DataFrame, out_dir: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7, 4))
    x = np.arange(len(rt))
    ax.bar(x - 0.2, rt["observed"] * 100, width=0.4, color="#1f4e79", label="tatsächlich")
    ax.bar(x + 0.2, rt["predicted"] * 100, width=0.4, color="#9dc3e6", label="vorhergesagt")
    ax.set_xticks(x, [f"{r}\n{lab}" for r, lab in zip(rt["rating"], rt["label"], strict=True)])
    for i, sh in enumerate(rt["share_firms"]):
        ax.text(i, rt["observed"].iloc[i] * 100, f"{sh:.0%}", ha="center", va="bottom", fontsize=8)
    ax.set(
        title="Konkursrate je Ratingklasse (Test 2025)",
        ylabel="Konkurse in 12 Monaten (%)",
        xlabel="Ratingklasse (Zahl über Balken: Anteil der Firmen)",
    )
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_dir / "rating.png", dpi=150)
    plt.close(fig)


def _plot_ablation(res: dict, out_dir: Path) -> None:
    if not res.get("ablation"):
        return
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    full = res["test_lightgbm"]["pr_auc"]
    rows = sorted(res["ablation"], key=lambda r: r["pr_auc"])
    labels = [r["without"] for r in rows]
    drop = [full - r["pr_auc"] for r in rows]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh(labels[::-1], drop[::-1], color="#1f4e79")
    ax.axvline(0, color="#999", lw=0.8)
    ax.set(
        title="Verlust an PR-AUC ohne Merkmalsgruppe (Test)",
        xlabel=f"PR-AUC-Verlust (Gesamtmodell {full:.3f})",
    )
    fig.tight_layout()
    fig.savefig(out_dir / "ablation.png", dpi=150)
    plt.close(fig)


def latest_barometer(scores: pd.DataFrame, out_dir: Path) -> None:
    """Heutiges Konkursbarometer je Kanton/Rechtsform: nur Durchschnittswerte, keine Firmen."""
    cut = scores["p_12m"].quantile(0.95)
    for col in ("canton", "legal_form", "sector"):
        if col not in scores:
            continue
        g = scores.groupby(col, observed=True).agg(
            firms=("p_12m", "size"),
            mean_p_12m=("p_12m", "mean"),
            share_top5=("p_12m", lambda s: float((s >= cut).mean())),
        )
        g = g[g["firms"] >= 200].sort_values("mean_p_12m", ascending=False).reset_index()
        g.to_csv(out_dir / f"barometer_today_{col}.csv", index=False)
    if "rating" in scores:
        dist = scores.groupby(["rating", "status"]).size().unstack(fill_value=0)
        dist.to_csv(out_dir / "rating_today.csv")


def barometer_trend(panel: pd.DataFrame, out_dir: Path, min_firms: int = 200) -> pd.DataFrame:
    """Gemessene Konkursrate je Quartal, gesamt («CH») und je Kanton.

    Je Stichtag der Anteil der Firmen, die in den folgenden 12 Monaten in Konkurs gingen. Nur
    Stichtage mit vollständig beobachtetem Fenster, nur Gruppen ab ``min_firms`` Firmen.
    """
    known = panel[panel["label_known"]]
    total = known.groupby("snapshot").agg(firms=("y", "size"), rate=("y", "mean")).reset_index()
    parts = [total.assign(canton="CH")]
    if "canton" in known:
        by = (
            known.groupby(["snapshot", "canton"], observed=True)
            .agg(firms=("y", "size"), rate=("y", "mean"))
            .reset_index()
        )
        parts.append(by[by["firms"] >= min_firms])
    out = pd.concat(parts, ignore_index=True)[["snapshot", "canton", "firms", "rate"]]
    out["snapshot"] = pd.to_datetime(out["snapshot"]).dt.date.astype(str)
    out.to_csv(out_dir / "barometer_trend.csv", index=False)
    return out


def summary_lines(res: dict) -> list[str]:
    """Kurzfassung für Log und Konsole."""
    m = res["test_lightgbm"]
    lines = [
        f"Test {m['n']:,} Firmen-Zeitpunkte, Basisrate {m['base_rate']:.2%}: "
        f"AUC {m['roc_auc']:.3f}, PR-AUC {m['pr_auc']:.3f}, Lift Top 1% {m['lift_top1']:.1f}x, "
        f"Top 10% erfasst {m['recall_top10']:.0%}",
    ]
    b = res["test_baseline_logit"]
    lines.append(f"Logit-Baseline: AUC {b['roc_auc']:.3f}, PR-AUC {b['pr_auc']:.3f}")
    if res.get("test_active"):
        a, d = res["test_active"], res["dissolving"]
        lines.append(
            f"Nur aktive Firmen ({1 - d['share_of_rows']:.0%} der Zeilen, Basisrate "
            f"{a['base_rate']:.2%}): AUC {a['roc_auc']:.3f}, PR-AUC {a['pr_auc']:.3f}, "
            f"Lift Top 1% {a['lift_top1']:.1f}x, Top 10% erfasst {a['recall_top10']:.0%}"
        )
        lines.append(
            f"Bereits in Auflösung: {d['share_of_rows']:.1%} der Zeilen, aber "
            f"{d['share_of_bankruptcies']:.0%} der Konkurse"
        )
    if res.get("backtest"):
        bt = res["backtest"]
        lines.append(
            f"Backtest (Test ab {bt['test_start']}): AUC {bt['roc_auc']:.3f}, "
            f"PR-AUC {bt['pr_auc']:.3f}"
        )
    for r in res.get("ablation", []):
        lines.append(
            f"  ohne {r['without']:<24} AUC {r['roc_auc']:.3f}  PR-AUC {r['pr_auc']:.3f}  "
            f"(Δ {r['pr_auc'] - m['pr_auc']:+.3f})"
        )
    for r in res.get("rating_test", []):
        lines.append(
            f"  Klasse {r['rating']} ({r['label']:<9}) {r['share_firms']:6.1%} der Firmen, "
            f"Konkursrate {r['observed']:6.2%} (vorhergesagt {r['predicted']:.2%})"
        )
    for r in res["economics"]["rows"]:
        lines.append(
            f"  Top {r['top_share_pct']}% von 10'000 Kunden: {r['caught']:.0f} von "
            f"{r['bankruptcies_in_portfolio']:.0f} Konkursen erkannt, Nettonutzen "
            f"CHF {r['net_benefit_chf']:,}"
        )
    return lines


def _pct(v: float, d: int = 1) -> str:
    return f"{v * 100:.{d}f} %"


def _table(rows: list[list], head: list[str]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def _validation_section(v: dict) -> list[str]:
    """Abschnitt «Validierung wie bei einem Bank-Rating» für den Bericht."""
    if not v:
        return []
    L = ["## Validierung wie bei einem Bank-Rating\n"]
    d = v["discrimination"]
    line = f"**Trennschärfe:** Gini {d['gini']:.3f}, Kolmogorov-Smirnov {d['ks']:.3f}"
    if d.get("gini_ci"):
        line += (
            f". Der 95-%-Bereich des Gini liegt bei {d['gini_ci'][0]:.3f} bis "
            f"{d['gini_ci'][1]:.3f} (Bootstrap über Firmen, {d['bootstrap_samples']} Ziehungen)"
        )
    L.append(line + ".\n")
    if v.get("calibration"):
        t = v.get("calibration_target_rate")
        L.append(
            "**Kalibrierung je Klasse:** "
            + (
                f"Die Vorhersagen sind wie im Betrieb auf die zuletzt bekannte Konkursrate vor "
                f"dem Test ({_pct(t, 2)}) eingestellt. "
                if t
                else ""
            )
            + "Grün heisst, die vorhergesagte Rate liegt im 95-%-Bereich der tatsächlichen; "
            "gelb, sie weicht höchstens um den Faktor 1.5 ab.\n"
        )
        L.append(
            _table(
                [
                    [
                        r["rating"],
                        f"{r['n']:,}".replace(",", "'"),
                        _pct(r["predicted"], 2),
                        _pct(r["observed"], 2),
                        f"{_pct(r['ci_low'], 2)} bis {_pct(r['ci_high'], 2)}",
                        r["light"],
                    ]
                    for r in v["calibration"]
                ],
                ["Klasse", "Firmen-Zeitpunkte", "vorhergesagt", "tatsächlich", "95-%-Bereich", ""],
            )
        )
        L.append("")
    s = v.get("stability") or {}
    if s:
        psi = s["psi"]
        verdict = "stabil" if psi < 0.1 else "leicht verschoben" if psi < 0.25 else "instabil"
        line = (
            f"**Stabilität:** Der Population Stability Index der Klassenverteilung zwischen "
            f"{s['from']} und {s['to']} beträgt {s['psi']:.3f} ({verdict}; unter 0.10 gilt als "
            f"stabil)."
        )
        if "same_class" in s:
            line += (
                f" Von Quartal zu Quartal bleiben {_pct(s['same_class'], 0)} der Firmen in ihrer "
                f"Klasse und {_pct(s['within_one'], 0)} höchstens eine Klasse daneben; "
                f"{_pct(s['worse_by_two'])} verschlechtern sich um zwei oder mehr Klassen."
            )
        L.append(line + "\n")
    if v.get("lead_time"):
        L.append(
            "**Vorwarnzeit:** Wie viele der späteren Konkurse waren schon auffällig, je nachdem "
            "wie weit der Konkurs noch entfernt war?\n"
        )
        L.append(
            _table(
                [
                    [
                        r["until_bankruptcy"],
                        f"{r['bankruptcies']:,}".replace(",", "'"),
                        _pct(r["share_warn_class"], 0),
                        _pct(r["share_top10"], 0),
                    ]
                    for r in v["lead_time"]
                ],
                ["Konkurs in", "Fälle", "bereits in Klasse E bis G", "im riskantesten Zehntel"],
            )
        )
        L.append(
            f"\nZum Vergleich: Von allen Firmen stehen "
            f"{_pct(v['lead_time'][0]['all_firms_warn_class'])} in Klasse E bis G.\n"
        )
    if v.get("slices"):
        L.append(
            "**Teilgruppen:** Das Modell soll in allen Sprachregionen, Rechtsformen und "
            "Altersgruppen ähnlich gut trennen.\n"
        )
        L.append(
            _table(
                [
                    [
                        r["dimension"],
                        r["group"],
                        f"{r['n']:,}".replace(",", "'"),
                        _pct(r["observed"], 2),
                        _pct(r["predicted"], 2),
                        f"{r['roc_auc']:.3f}",
                    ]
                    for r in v["slices"]
                ],
                ["", "Gruppe", "Firmen-Zeitpunkte", "tatsächlich", "vorhergesagt", "ROC-AUC"],
            )
        )
        L.append("")
    return L


def _loss_section(lo: dict) -> list[str]:
    """Abschnitt «Verlusthöhe» für den Bericht."""
    if not lo:
        return []
    L = ["## Verlusthöhe: Bleibt im Konkurs etwas übrig?\n"]
    L.append(
        f"{_pct(lo['base_rate'], 0)} der Konkurse im Testzeitraum wurden **mangels Aktiven "
        f"eingestellt**: Es war nicht einmal genug Vermögen da, um das Verfahren zu bezahlen, "
        f"ungesicherte Gläubiger erhielten nichts. Ein zweites Modell schätzt für jede Firma, "
        f"wie wahrscheinlich ein Konkurs so endet (ROC-AUC {lo['roc_auc']:.3f}, "
        f"{lo['n_test']:,} Firmen-Zeitpunkte im Test).\n".replace(",", "'")
    )
    L.append(
        _table(
            [
                [
                    r["g"],
                    f"{r['n']:,}".replace(",", "'"),
                    _pct(r["predicted"], 0),
                    _pct(r["observed"], 0),
                ]
                for r in lo["terciles"]
            ],
            [
                "Geschätztes Risiko «ohne Aktiven»",
                "Fälle",
                "vorhergesagt",
                "tatsächlich eingestellt",
            ],
        )
    )
    L.append(
        f"\nDaraus entsteht der erwartete Verlust einer Forderung: Forderung × "
        f"Konkurswahrscheinlichkeit × Verlustquote. Die Verlustquote ist 100 %, wenn das "
        f"Verfahren mangels Aktiven eingestellt wird; für durchgeführte Verfahren gilt die "
        f"Annahme {_pct(lo['loss_otherwise'], 0)} (im SHAB nicht messbar, in der App "
        f"einstellbar).\n"
    )
    return L


def write_markdown(res: dict, out_dir: Path) -> Path:
    """Automatischer Auswertungsbericht (Markdown) aus ``metrics.json`` und den CSV-Tabellen."""
    m, b = res["test_lightgbm"], res["test_baseline_logit"]
    a = res.get("test_active", m)
    cfg = res["config"]
    L: list[str] = []
    L.append("# Munggi – Auswertungsbericht\n")
    L.append(
        "Automatisch erzeugt bei jedem Modelllauf. Alle Zahlen stammen aus einem **zeitlich "
        "getrennten Test**: Das Modell wurde mit Bewertungszeitpunkten von "
        f"{cfg.get('train_start', 'Datenbeginn')} bis {cfg['train_end']} trainiert und auf "
        f"Firmen-Zeitpunkten ab {cfg['test_start']} "
        "geprüft, deren 12-Monats-Fenster vollständig beobachtet ist.\n"
    )
    L.append("## Kernergebnis\n")
    L.append(
        _table(
            [
                ["Firmen-Zeitpunkte im Test", f"{m['n']:,}".replace(",", "'"), ""],
                [
                    "Konkurse innert 12 Monaten",
                    f"{m['positives']:,}".replace(",", "'"),
                    f"Basisrate {_pct(m['base_rate'], 2)}",
                ],
                ["ROC-AUC", f"{m['roc_auc']:.3f}", f"Logit-Baseline {b['roc_auc']:.3f}"],
                ["PR-AUC", f"{m['pr_auc']:.3f}", f"Logit-Baseline {b['pr_auc']:.3f}"],
                [
                    "Trefferquote oberstes 1 %",
                    _pct(m["precision_top1"]),
                    f"{m['lift_top1']:.1f}× Basisrate",
                ],
                ["Anteil Konkurse im obersten 10 %", _pct(m["recall_top10"], 0), ""],
                [
                    "Nur aktive Firmen (ohne Liquidation): ROC-AUC",
                    f"{a['roc_auc']:.3f}",
                    f"PR-AUC {a['pr_auc']:.3f}",
                ],
            ],
            ["Kennzahl", "Wert", "Vergleich"],
        )
    )
    if res.get("backtest"):
        bt = res["backtest"]
        L.append(
            f"\n**Stabilität:** Mit gleichem Verfahren auf einem früheren Zeitraum (Training bis "
            f"{bt['train_end']}, Test ab {bt['test_start']}) erreicht das Modell ROC-AUC "
            f"{bt['roc_auc']:.3f} und PR-AUC {bt['pr_auc']:.3f}."
        )
    if res.get("per_snapshot"):
        L.append(
            "\n**Je Test-Quartal:** "
            + ", ".join(f"{r['snapshot']}: AUC {r['roc_auc']:.3f}" for r in res["per_snapshot"])
            + "\n"
        )
    L.append("![Auswertung](evaluation.png)\n")

    if res.get("rating_test"):
        L.append("## Ratingskala\n")
        L.append(
            "Jede Firma erhält eine Klasse von **A** (sehr tiefes Risiko) bis **G** (sehr hohes "
            "Risiko). Entscheidend ist, dass die tatsächliche Konkursrate von Klasse zu Klasse "
            "steigt und zur Vorhersage passt:\n"
        )
        L.append(
            _table(
                [
                    [
                        r["rating"],
                        r["label"],
                        _pct(r["share_firms"]),
                        _pct(r["predicted"], 2),
                        _pct(r["observed"], 2),
                        _pct(r["share_bankruptcies"]),
                    ]
                    for r in res["rating_test"]
                ],
                [
                    "Klasse",
                    "Risiko",
                    "Anteil Firmen",
                    "vorhergesagt",
                    "tatsächlich",
                    "Anteil aller Konkurse",
                ],
            )
        )
        L.append("\n![Ratingklassen](rating.png)\n")
        cal = res.get("calibration_today")
        if cal:
            L.append(
                f"Für die heutige Bewertung wird das Modell auf die jüngste beobachtete "
                f"Konkursrate kalibriert (Quartal {cal['calibration_snapshot']}: "
                f"{_pct(cal['calibration_rate'], 2)}), weil die Konkurszahlen seit 2023 steigen.\n"
            )

    L.extend(_validation_section(res.get("validation") or {}))

    if res.get("horizons"):
        L.append("## Wie bald? Risiko nach Zeithorizont\n")
        L.append(
            "Neben 12 Monaten schätzt Munggi auch, ob ein Konkurs schon innert 3 oder 6 Monaten "
            "kommt. Für Debitoren zählt «bald» besonders: Eine Lieferung auf Rechnung ist meist "
            "nach 30 bis 90 Tagen fällig.\n"
        )
        L.append("| Horizont | Konkursrate | ROC-AUC | PR-AUC | Anteil Konkurse im obersten 10 % |")
        L.append("|---|---|---|---|---|")
        for h in res["horizons"]:
            L.append(
                f"| {h['months']} Monate | {_pct(h['base_rate'], 2)} | {h['roc_auc']:.3f} | "
                f"{h['pr_auc']:.3f} | {_pct(h['recall_top10'], 0)} |"
            )
        L.append(
            f"| 12 Monate | {_pct(m['base_rate'], 2)} | {m['roc_auc']:.3f} | {m['pr_auc']:.3f} | "
            f"{_pct(m['recall_top10'], 0)} |\n"
        )

    L.extend(_loss_section(res.get("loss") or {}))

    if res.get("ablation"):
        L.append("## Was das Modell nutzt\n")
        L.append(
            "Ablation: Das Modell wird ohne jeweils eine Merkmalsgruppe neu trainiert. Je "
            "grösser der Verlust, desto wichtiger die Gruppe.\n"
        )
        L.append(
            _table(
                [
                    [
                        r["without"],
                        r["n_features_dropped"],
                        f"{r['roc_auc']:.3f}",
                        f"{r['pr_auc']:.3f}",
                        f"{r['pr_auc'] - m['pr_auc']:+.3f}",
                    ]
                    for r in sorted(res["ablation"], key=lambda r: r["pr_auc"])
                ],
                ["ohne Gruppe", "Merkmale", "ROC-AUC", "PR-AUC", "Δ PR-AUC"],
            )
        )
        L.append("\n![Ablation](ablation.png)\n")
    L.append(
        "**Wichtigste Einzelmerkmale (Anteil am Gain):** "
        + ", ".join(f"{f['label']} {_pct(f['gain_share'], 0)}" for f in res["top_features"][:10])
        + "\n"
    )
    L.append("![Merkmale](feature_importance.png)\n")

    eco = res.get("economics")
    if eco:
        asm = eco["assumptions"]
        L.append("## Wirtschaftlicher Nutzen (Beispielrechnung)\n")
        firms = f"{asm['portfolio_firms']:,}".replace(",", "'")
        exposure = f"{asm['exposure_chf']:,}".replace(",", "'")
        L.append(
            f"Ein Lieferant mit {firms} Geschäftskunden prüft die riskantesten "
            f"Kunden genauer (Vorkasse, Limiten). Annahmen: offene Forderung CHF "
            f"{exposure} je Kunde, {_pct(asm['loss_given_default'], 0)} Ausfall im "
            f"Konkurs, {_pct(asm['mitigation'], 0)} davon vermeidbar, CHF "
            f"{asm['review_cost_chf']} Prüfaufwand je Kunde. Grundlage: {eco.get('basis', '')}.\n"
        )
        L.append(
            _table(
                [
                    [
                        f"oberste {r['top_share_pct']} %",
                        r["flagged"],
                        f"{r['caught']:.0f}",
                        f"{r['caught_random']:.0f}",
                        f"CHF {r['net_benefit_chf']:,}".replace(",", "'"),
                    ]
                    for r in eco["rows"]
                ],
                ["geprüft", "Kunden", "erkannte Konkurse", "bei Zufallsauswahl", "Nettonutzen"],
            )
        )
        L.append("")

    for col, title in (("legal_form", "Rechtsform"), ("sector", "Branche"), ("canton", "Kanton")):
        p = out_dir / f"barometer_test_{col}.csv"
        if not p.exists():
            continue
        t = pd.read_csv(p, dtype={col: str}).head(8)
        if col == "legal_form":
            t[col] = t[col].map(lambda v: LEGAL_FORMS.get(str(v).zfill(4), v))
        if col == "legal_form":
            L.append("## Konkursbarometer (Testzeitraum)\n")
        L.append(f"**{title}** (höchste Raten zuerst)\n")
        L.append(
            _table(
                [
                    [
                        r[col],
                        f"{r['firms']:,}".replace(",", "'"),
                        _pct(r["observed"], 2),
                        _pct(r["predicted"], 2),
                    ]
                    for _, r in t.iterrows()
                ],
                [title, "Firmen-Zeitpunkte", "tatsächlich", "vorhergesagt"],
            )
        )
        L.append("")

    L.append("## Grenzen\n")
    L.append(
        "- Grundlage sind nur öffentliche SHAB-Meldungen (Handelsregister ab 2019, Konkurse "
        "vollständig ab Ende 2021, Betreibungen ab Ende 2023). Bilanzen, Zahlungsverhalten und "
        "Bonitätsdaten fehlen.\n"
        "- Bewertet werden Firmen mit mindestens einer Handelsregister-Meldung seit 2019.\n"
        "- Die Wahrscheinlichkeiten sind Schätzungen für Gruppen ähnlicher Firmen, kein Urteil "
        "über eine einzelne Firma. Auch in Klasse G überlebt ein Teil der Firmen.\n"
        "- Personen fliessen nur anonymisiert (Hash) und nur als Firmenmerkmal ein. Herkunft oder "
        "Nationalität von Personen werden bewusst nicht verwendet.\n"
    )
    path = out_dir / "REPORT.md"
    path.write_text("\n".join(L), encoding="utf-8")
    return path
