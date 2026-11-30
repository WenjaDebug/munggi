"""Datenzugriff für die App: Bewertungen laden, Firmen suchen, Watchlist auswerten.

Die echten Bewertungen (``scores.parquet``, ``scores_history.parquet``) liegen nur dort, wo das
Modell läuft. Für Vorführungen ohne echte Firmennamen erzeugt ``demo_data`` einen erfundenen
Bestand mit derselben Struktur.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from munggi.models.scoring import RATING_CLASSES, rating, rating_label

RATING_ORDER = [c for c, _, _ in RATING_CLASSES]
# Einzelunternehmen sind natürliche Personen. Ihre Bewertung wäre ein Urteil über eine Person
# (Datenschutzgesetz), deshalb zählen sie nur in den Durchschnitten und werden nie einzeln gezeigt.
NATURAL_FORMS = {"0101"}
HIDDEN_NOTE = "Einzelunternehmen, wird nicht einzeln ausgewiesen"


def is_natural(scores: pd.DataFrame) -> pd.Series:
    if "legal_form" not in scores:
        return pd.Series(False, index=scores.index)
    return scores["legal_form"].astype("string").str.zfill(4).isin(NATURAL_FORMS)


def listed(scores: pd.DataFrame) -> pd.DataFrame:
    """Firmen, die einzeln gezeigt werden dürfen (ohne Einzelunternehmen)."""
    return scores[~is_natural(scores).to_numpy()]


@dataclass
class Bestand:
    scores: pd.DataFrame
    history: pd.DataFrame
    as_of: str
    demo: bool = False
    timeline_path: Path | None = None


def load(data_dir: Path) -> Bestand:
    processed = data_dir / "processed"
    scores = pd.read_parquet(processed / "scores.parquet")
    hist_path = processed / "scores_history.parquet"
    history = (
        pd.read_parquet(hist_path)
        if hist_path.exists()
        else pd.DataFrame(columns=["uid", "snapshot", "p_12m", "rating"])
    )
    as_of = str(pd.to_datetime(history["snapshot"]).max().date()) if len(history) else "–"
    metrics = data_dir / "models" / "metrics.json"
    if metrics.exists():
        cal = json.loads(metrics.read_text()).get("calibration_today", {})
        scores.attrs.update(cal)
    return Bestand(
        scores=scores, history=history, as_of=as_of, timeline_path=processed / "timeline.parquet"
    )


def timeline(b: Bestand, uid: str) -> pd.DataFrame:
    """Meldungen einer Firma (neueste zuerst) mit Link zur Originalpublikation im SHAB."""
    from munggi.features.timeline import SHAB_URL, read_timeline

    if b.demo:
        rng = np.random.default_rng(int("".join(ch for ch in uid if ch.isdigit())) % 2**32)
        kinds = [
            ("Mutation", "Adresse"),
            ("Mutation", "Sitz, Zweck"),
            ("Zahlungsbefehl", ""),
            ("Mutation", "Kapital"),
            ("Konkursandrohung", ""),
            ("Mutation", "Name"),
        ]
        n = int(rng.integers(3, 7))
        days = np.sort(rng.integers(20, 700, n))
        pick = rng.choice(len(kinds), n)
        return pd.DataFrame(
            {
                "Datum": [pd.Timestamp("2026-11-28") - pd.Timedelta(days=int(d)) for d in days],
                "Meldung": [kinds[i][0] for i in pick],
                "Änderung": [kinds[i][1] for i in pick],
                "Original": [None] * n,
            }
        )
    t = read_timeline(b.timeline_path, uid) if b.timeline_path else pd.DataFrame()
    if t.empty:
        return pd.DataFrame(columns=["Datum", "Meldung", "Änderung", "Original"])
    return pd.DataFrame(
        {
            "Datum": t["pub_date"],
            "Meldung": t["kind"],
            "Änderung": t["detail"],
            "Original": SHAB_URL + t["id"],
        }
    )


def parse_entries(lines: list[str]) -> tuple[list[str], dict[str, float]]:
    """Zeilen «UID oder Name» mit optionaler Forderung nach Strichpunkt: ``CHE-1; 25000``."""
    entries, amounts = [], {}
    for raw in lines:
        key, _, amount = raw.partition(";")
        key = key.strip()
        if not key:
            continue
        entries.append(key)
        digits = "".join(ch for ch in amount if ch.isdigit() or ch == ".")
        if digits.count(".") <= 1 and digits.strip("."):
            amounts[key] = float(digits)
    return entries, amounts


_PLACES = (
    # Bewusst keine Orte oder Regionen: Der Sitz wird zufällig gezogen und soll nicht widersprechen
    "Alpen",
    "Bergblick",
    "Edelweiss",
    "Helvetia",
    "Enzian",
    "Arve",
    "Steinbock",
    "Lärche",
    "Firn",
    "Gletscher",
    "Morgenrot",
    "Kristall",
    "Granit",
    "Föhn",
    "Tanne",
    "Adler",
    "Gämse",
    "Quelle",
    "Nordwind",
    "Alpenrose",
    "Kompass",
    "Horizont",
    "Fels",
    "Ahorn",
    "Panorama",
)
_CANTON_OF = {
    "Zürich": "ZH",
    "Winterthur": "ZH",
    "Bern": "BE",
    "Thun": "BE",
    "Luzern": "LU",
    "Genève": "GE",
    "Lausanne": "VD",
    "Lugano": "TI",
    "St. Gallen": "SG",
    "Aarau": "AG",
    "Basel": "BS",
    "Zug": "ZG",
    "Herisau": "AR",
    "Sion": "VS",
    "Chur": "GR",
}
_TRADES = (
    "Bau",
    "Gastro",
    "Reinigung",
    "Transport",
    "Garage",
    "Informatik",
    "Immobilien",
    "Beratung",
    "Handel",
    "Holding",
    "Montage",
    "Logistik",
    "Malerei",
    "Treuhand",
    "Catering",
    "Elektro",
)
_REASONS = [
    "Keine eigene Geschäftsadresse",
    "An derselben Adresse gingen bereits 6 Firmen in Konkurs",
    "50 % der Personen waren schon bei einer Firma, die in Konkurs ging",
    "1 Rücktritt der Revisionsstelle in den letzten 12 Monaten",
    "2 Sitzverlegungen in den letzten 24 Monaten",
    "Kapital zu 50 % einbezahlt",
    "2 Konkursandrohungen in den letzten 12 Monaten",
    "1 verbundene Firma (gleiche Personen) in Konkurs in den letzten 12 Monaten",
    "Erst seit weniger als einem Jahr im Handelsamtsblatt",
]
_PROTECTIVE = [
    "Seit 9 Jahren im Handelsamtsblatt nachweisbar",
    "Kapital CHF 250'000",
    "Mit Revisionsstelle",
    "Eigene Geschäftsadresse",
    "In den letzten 24 Monaten keine Personen ausgetreten",
]


def demo_data(n: int = 400, seed: int = 7) -> Bestand:
    """Erfundener Bestand (keine echten Firmen) mit realistischer Risikoverteilung."""
    rng = np.random.default_rng(seed)
    forms = ["GmbH", "Aktiengesellschaft", "Einzelunternehmen", "Genossenschaft"]
    form_codes = {
        "GmbH": "0107",
        "Aktiengesellschaft": "0106",
        "Einzelunternehmen": "0101",
        "Genossenschaft": "0108",
    }
    seats = rng.choice(list(_CANTON_OF), n)
    sectors = ["bau", "gastro", "reinigung", "it", "beratung", "handel", "immo", "andere"]
    # UID-Nummern beginnen bei CHE-100.000.000; der Bereich CHE-000.xxx.xxx ist nie vergeben.
    uids = [f"CHE-000.{i // 1000 % 1000:03d}.{i % 1000:03d}" for i in range(n)]
    form = [forms[i % 2] if i % 5 else "Aktiengesellschaft" for i in range(n)]
    short = {"GmbH": "GmbH", "Aktiengesellschaft": "AG"}
    names = [
        # «Beispiel» am Anfang, damit kein erfundener Name zufällig einer echten Firma gleicht
        f"Beispiel {_TRADES[i // len(_PLACES) % len(_TRADES)]} {_PLACES[i % len(_PLACES)]} "
        f"{short[form[i]]}"
        for i in range(n)
    ]
    p = np.clip(rng.lognormal(mean=np.log(0.012), sigma=1.1, size=n), 0.0005, 0.9)
    snaps = pd.date_range("2024-12-31", periods=8, freq="QE")
    drift = rng.normal(0, 0.35, size=(n, 8)).cumsum(axis=1)
    drift -= drift[:, -1:]
    logit = np.log(p / (1 - p))[:, None] + drift
    hist_p = 1 / (1 + np.exp(-logit))
    history = pd.DataFrame(
        {
            "uid": np.repeat(uids, 8),
            "snapshot": np.tile(snaps, n),
            "p_12m": hist_p.ravel().astype("float32"),
        }
    )
    history["rating"] = rating(history["p_12m"])
    scores = pd.DataFrame(
        {
            "uid": uids,
            "company_name": [f"{nm} (Beispiel)" for nm in names],
            "seat": seats,
            "canton": [_CANTON_OF[x] for x in seats],
            "legal_form": [form_codes[f] for f in form],
            "sector": rng.choice(sectors, n),
            "p_3m": p * rng.uniform(0.15, 0.35, n),
            "p_6m": p * rng.uniform(0.4, 0.65, n),
            "p_12m": p,
        }
    )
    scores["rating"] = rating(scores["p_12m"])
    scores["rating_label"] = [rating_label(r) for r in scores["rating"]]
    scores["risk_percentile"] = scores["p_12m"].rank(pct=True)
    scores["reasons"] = [" · ".join(rng.choice(_REASONS, 3, replace=False)) for _ in range(n)]
    scores["protective"] = rng.choice(_PROTECTIVE, n)
    scores["status"] = np.where(rng.random(n) < 0.06, "in Auflösung", "aktiv")
    scores["p_noassets"] = np.clip(0.35 + 0.4 * scores["risk_percentile"] ** 2, 0, 0.9)
    scores = scores.sort_values("p_12m", ascending=False).reset_index(drop=True)
    scores.attrs.update(calibration_snapshot="2025-09-30", calibration_rate=0.0257)
    return Bestand(scores=scores, history=history, as_of=str(snaps[-1].date()), demo=True)


def search(scores: pd.DataFrame, query: str, limit: int = 50) -> pd.DataFrame:
    """Firmen nach Name oder UID (CHE-000.456.789, auch ohne Punkte)."""
    q = query.strip()
    if not q:
        return scores.head(0)
    scores = listed(scores)
    digits = "".join(ch for ch in q if ch.isdigit())
    if len(digits) >= 6:
        uid_digits = scores["uid"].str.replace(r"\D", "", regex=True)
        hit = uid_digits.str.contains(digits, regex=False)
    else:
        hit = scores["company_name"].str.contains(q, case=False, regex=False, na=False)
    return scores[hit].head(limit)


def firm_history(history: pd.DataFrame, uid: str) -> pd.DataFrame:
    h = history[history["uid"] == uid].sort_values("snapshot")
    return h.assign(snapshot=pd.to_datetime(h["snapshot"]))


def watchlist(
    b: Bestand,
    entries: list[str],
    amounts: dict[str, float] | None = None,
    loss_otherwise: float = 0.9,
) -> pd.DataFrame:
    """Rating heute und im Vorquartal je Eintrag (UID oder exakter Firmenname).

    Mit ``amounts`` (Forderung in CHF je Eintrag) kommt der erwartete Verlust dazu:
    Forderung x Konkurswahrscheinlichkeit x Verlustquote.
    """
    amounts = amounts or {}
    s = b.scores
    uid_digits = s["uid"].str.replace(r"\D", "", regex=True)
    rows = []
    for raw in entries:
        e = raw.strip()
        if not e:
            continue
        d = "".join(ch for ch in e if ch.isdigit())
        m = s[uid_digits == d] if len(d) == 9 else s[s["company_name"].str.lower() == e.lower()]
        if m.empty:
            rows.append({"Eingabe": e, "Firma": "nicht gefunden"})
            continue
        if is_natural(m.head(1)).iloc[0]:
            rows.append({"Eingabe": e, "Firma": HIDDEN_NOTE})
            continue
        r = m.iloc[0]
        h = firm_history(b.history, r["uid"])
        prev = h["rating"].iloc[-2] if len(h) >= 2 else None
        change = 0 if prev is None else RATING_ORDER.index(r["rating"]) - RATING_ORDER.index(prev)
        row_extra = {}
        if amounts:
            amount = amounts.get(raw.strip(), np.nan)
            p_na = (
                float(r["p_noassets"]) if "p_noassets" in r and pd.notna(r["p_noassets"]) else 0.5
            )
            rate = p_na + (1 - p_na) * loss_otherwise
            row_extra = {
                "Forderung CHF": amount,
                "Erwarteter Verlust CHF": amount * float(r["p_12m"]) * rate,
            }
        rows.append(
            {
                "Eingabe": e,
                "Firma": r["company_name"],
                "UID": r["uid"],
                "Klasse": r["rating"],
                "Vorquartal": prev or "–",
                "Veränderung": change,
                "Risiko 12 Mt.": 100 * float(r["p_12m"]),
                "Risiko 3 Mt.": 100 * float(r["p_3m"]) if "p_3m" in r else np.nan,
                "Hauptgrund": str(r["reasons"]).split(" · ")[0],
                **row_extra,
            }
        )
    out = pd.DataFrame(rows)
    if "Veränderung" in out:
        out = out.sort_values(["Veränderung", "Risiko 12 Mt."], ascending=False, na_position="last")
    return out.reset_index(drop=True)
