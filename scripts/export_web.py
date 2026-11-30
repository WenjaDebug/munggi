"""Daten für die Web-Oberfläche (``web/``) als eine JSON-Datei schreiben.

Einzelne Firmen sind immer erfunden (``demo_data``); echt sind nur die Durchschnittswerte aus
``public/`` (Barometer, Verteilung der Klassen, Güte des Modells). Die erfundenen Meldungen
werden aus den Begründungen abgeleitet, damit Akte und Einstufung zusammenpassen.

    python scripts/export_web.py            # schreibt web/src/data/munggi.json
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from munggi.app.data import NATURAL_FORMS, demo_data
from munggi.models.reasons import LEGAL_FORMS, SECTORS
from munggi.models.scoring import RATING_CLASSES

ROOT = Path(__file__).parents[1]
PUBLIC = ROOT / "public"
OUT = ROOT / "web" / "src" / "data" / "munggi.json"
# Datenstand: vom Tageslauf in public/stand.json geschrieben
_STAND = PUBLIC / "stand.json"
TODAY = pd.Timestamp(json.loads(_STAND.read_text())["asOf"] if _STAND.exists() else "2026-11-30")
PER_CLASS = 6

# Begründung -> Meldungen (Rubrik, Art, Zahl, frühester und spätester Abstand in Tagen)
EVENTS = {
    "Konkursandrohung": ("SB", "Konkursandrohung", 2, 30, 330),
    "Rücktritt der Revisionsstelle": (
        "HR02",
        "Mutation: Revisionsstelle ausgeschieden",
        1,
        60,
        330,
    ),
    "Sitzverlegung": ("HR02", "Mutation: Sitzverlegung", 2, 90, 700),
    "weniger als einem Jahr": ("HR01", "Neueintragung", 1, 200, 340),
    "verbundene Firma": ("KK", "Konkurseröffnung über eine verbundene Firma", 1, 40, 330),
}
TRADE_SECTOR = {
    "Bau": "Bau und Handwerk",
    "Montage": "Bau und Handwerk",
    "Malerei": "Bau und Handwerk",
    "Elektro": "Bau und Handwerk",
    "Gastro": "Gastronomie und Hotellerie",
    "Catering": "Gastronomie und Hotellerie",
    "Reinigung": "Reinigung und Hauswartung",
    "Transport": "Transport und Logistik",
    "Logistik": "Transport und Logistik",
    "Garage": "Autogewerbe",
    "Informatik": "Informatik",
    "Immobilien": "Immobilien",
    "Beratung": "Beratung",
    "Treuhand": "Beratung",
    "Handel": "Handel",
    "Holding": "Beteiligungen (Holding)",
}
NEUTRAL = [
    ("HR02", "Mutation: Adresse"),
    ("HR02", "Mutation: Zeichnungsberechtigte"),
    ("HR02", "Mutation: Zweck"),
    ("HR02", "Mutation: Kapital"),
]


def _events(uid: str, reasons: list[str]) -> list[dict]:
    rng = np.random.default_rng(int("".join(c for c in uid if c.isdigit())))
    out = []
    for i, reason in enumerate(reasons):
        for key, (rubric, kind, n, lo, hi) in EVENTS.items():
            if key in reason:
                for d in sorted(rng.integers(lo, hi, n)):
                    out.append((int(d), rubric, kind, i))
    for rubric, kind in [NEUTRAL[j] for j in rng.choice(len(NEUTRAL), rng.integers(1, 4), False)]:
        out.append((int(rng.integers(50, 720)), rubric, kind, None))
    return [
        {
            "date": str((TODAY - pd.Timedelta(days=d)).date()),
            "rubric": rubric,
            "text": kind,
            "driver": driver,
            "no": f"{rubric}-{rng.integers(1_000_000, 9_999_999)}",
        }
        for d, rubric, kind, driver in sorted(out)
    ]


def firms() -> tuple[list[dict], dict]:
    b = demo_data(n=400)
    s = b.scores[~b.scores["legal_form"].isin(NATURAL_FORMS)]
    pick = pd.concat([g.head(PER_CLASS) for _, g in s.groupby("rating", sort=True)])
    rows = []
    for r in pick.sort_values("p_12m", ascending=False).itertuples():
        h = b.history[b.history["uid"] == r.uid].sort_values("snapshot")
        reasons = str(r.reasons).split(" · ")
        rows.append(
            {
                "uid": r.uid,
                "name": r.company_name.replace(" (Beispiel)", ""),
                "seat": r.seat,
                "canton": r.canton,
                "form": LEGAL_FORMS[r.legal_form],
                "formCode": str(int(r.legal_form)),
                "sector": TRADE_SECTOR.get(
                    r.company_name.split()[1], SECTORS.get(r.sector, r.sector)
                ),
                "status": r.status,
                "rating": r.rating,
                "label": r.rating_label,
                "p3": round(float(r.p_3m), 5),
                "p6": round(float(r.p_6m), 5),
                "p12": round(float(r.p_12m), 5),
                "percentile": min(99, int(r.risk_percentile * 100)),
                "noAssets": round(float(r.p_noassets), 3),
                "reasons": reasons,
                "protective": r.protective,
                "history": [
                    {
                        "date": str(x.snapshot.date()),
                        "p": round(float(x.p_12m), 5),
                        "rating": x.rating,
                    }
                    for x in h.itertuples()
                ],
                "events": _events(r.uid, reasons),
            }
        )
    means = {k: round(float(b.scores[c].mean()), 5) for k, c in (("p3", "p_3m"), ("p6", "p_6m"))}
    return rows, means


def aggregates() -> dict:
    m = json.loads((PUBLIC / "metrics.json").read_text())
    ratings = pd.read_csv(PUBLIC / "rating_today.csv").set_index("rating").sum(axis=1)
    cantons = pd.read_csv(PUBLIC / "barometer_today_canton.csv")
    forms = pd.read_csv(PUBLIC / "barometer_today_legal_form.csv")
    forms["name"] = forms["legal_form"].map(lambda c: LEGAL_FORMS.get(f"{int(c):04d}", str(c)))
    forms = forms[forms["legal_form"] != 101]  # Einzelunternehmen werden nicht ausgewiesen
    total = int(cantons["firms"].sum())
    keep = ("n", "positives", "base_rate", "roc_auc", "pr_auc", "brier", "precision_top1")
    keep += ("lift_top1", "recall_top1", "precision_top5", "recall_top5", "recall_top10")
    test = {k: m["test_lightgbm"][k] for k in keep}
    return {
        "asOf": str(TODAY.date()),
        "firms": total,
        "meanRisk": float((cantons["firms"] * cantons["mean_p_12m"]).sum() / total),
        "classes": [
            {"code": c, "upper": u, "label": lab, "firms": int(ratings.get(c, 0))}
            for c, u, lab in RATING_CLASSES
        ],
        "cantons": [
            {"code": r.canton, "firms": int(r.firms), "risk": r.mean_p_12m, "top5": r.share_top5}
            for r in cantons.itertuples()
        ],
        "forms": [
            {
                "code": str(int(r.legal_form)),
                "name": r.name,
                "firms": int(r.firms),
                "risk": r.mean_p_12m,
                "top5": r.share_top5,
            }
            for r in forms.itertuples()
        ],
        "model": {
            "trainStart": m["config"]["train_start"],
            "trainEnd": m["config"]["train_end"],
            "testStart": m["config"]["test_start"],
            "test": test,
            "gini": 2 * test["roc_auc"] - 1,
            "ratingTest": m["rating_test"],
            "horizons": [
                {k: h[k] for k in ("months", "base_rate", "roc_auc", "lift_top1", "recall_top10")}
                for h in m["horizons"]
            ]
            + [
                {
                    "months": 12,
                    **{k: test[k] for k in ("base_rate", "roc_auc", "lift_top1", "recall_top10")},
                }
            ],
            "quarters": m["per_snapshot"],
            "backtest": m["backtest"],
            "ablation": [
                {"without": a["without"], "roc_auc": a["roc_auc"], "pr_auc": a["pr_auc"]}
                for a in m["ablation"]
            ],
            "economics": m["economics"],
        },
    }


def main() -> None:
    rows, means = firms()
    data = aggregates()
    data["firmsDemo"] = rows
    # Rückblick: echte, gelöschte Konkursfirmen (scripts/export_retro.py, auf dem Pod erzeugt)
    retro = PUBLIC / "retro.json"
    if retro.exists():
        data["retro"] = json.loads(retro.read_text())
    data["meanP3"], data["meanP6"] = means["p3"], means["p6"]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print(
        f"{OUT.relative_to(ROOT)}: {len(rows)} Beispielfirmen, {data['firms']:,} bewertete Firmen"
    )


if __name__ == "__main__":
    main()
