"""Schnittstelle (REST) für die Einbindung in andere Systeme, etwa ein ERP oder CRM.

Start: ``uvicorn munggi.app.api:app``. Liest dieselben Bewertungen wie die App
(``FR_DATA_DIR``; ohne Daten oder mit ``MUNGGI_DEMO=1`` der erfundene Vorführbestand).

* ``GET /firms/{uid}``  Bewertung einer Firma mit Gründen und Verlauf
* ``GET /search?q=``    Suche nach Name oder UID
* ``POST /portfolio``   Liste von UIDs mit Forderungen, Antwort mit erwartetem Verlust
* ``GET /health``       Datenstand und Anzahl bewerteter Firmen
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from munggi.app.data import Bestand, demo_data, firm_history, listed, load, search, watchlist

app = FastAPI(
    title="Munggi",
    description="Frühwarnung für Konkurse von Schweizer Firmen aus dem Handelsamtsblatt.",
    version="0.1",
)


@lru_cache(maxsize=1)
def bestand() -> Bestand:
    path = Path(os.environ.get("FR_DATA_DIR", "data"))
    if os.environ.get("MUNGGI_DEMO") == "1" or not (path / "processed/scores.parquet").exists():
        return demo_data()
    return load(path)


def _firm(r: pd.Series) -> dict:
    out = {
        "uid": r["uid"],
        "name": r["company_name"],
        "seat": r.get("seat"),
        "canton": r.get("canton"),
        "rating": r["rating"],
        "rating_label": r["rating_label"],
        "p_12m": float(r["p_12m"]),
        "status": r.get("status"),
        "reasons": str(r["reasons"]).split(" · "),
        "protective": r.get("protective"),
    }
    for col in ("p_3m", "p_6m", "p_noassets"):
        if col in r and pd.notna(r[col]):
            out[col] = float(r[col])
    return out


class Position(BaseModel):
    uid: str
    amount: float = Field(gt=0, description="Offene Forderung in CHF")


class Portfolio(BaseModel):
    positions: list[Position] = Field(max_length=5000)
    loss_otherwise: float = Field(0.9, ge=0, le=1)


@app.get("/health")
def health() -> dict:
    b = bestand()
    return {"as_of": b.as_of, "firms": int(len(b.scores)), "demo": b.demo}


@app.get("/search")
def find(q: str = Query(min_length=2), limit: int = Query(20, ge=1, le=50)) -> list[dict]:
    return [_firm(r) for _, r in search(bestand().scores, q, limit).iterrows()]


@app.get("/firms/{uid}")
def firm(uid: str) -> dict:
    b = bestand()
    digits = "".join(ch for ch in uid if ch.isdigit())
    s = listed(b.scores)
    hit = s[s["uid"].str.replace(r"\D", "", regex=True) == digits]
    if len(digits) != 9 or hit.empty:
        # Einzelunternehmen (natürliche Personen) werden bewusst nicht einzeln ausgegeben
        raise HTTPException(404, "Firma nicht gefunden oder nicht einzeln ausgewiesen")
    r = hit.iloc[0]
    h = firm_history(b.history, r["uid"])
    history = [
        {"date": str(d.date()), "p_12m": float(p), "rating": c}
        for d, p, c in zip(h["snapshot"], h["p_12m"], h["rating"], strict=True)
    ]
    return {**_firm(r), "history": history, "as_of": b.as_of}


@app.post("/portfolio")
def portfolio(body: Portfolio) -> dict:
    amounts = {p.uid: p.amount for p in body.positions}
    t = watchlist(bestand(), list(amounts), amounts, body.loss_otherwise)
    found = t[t.get("Klasse", pd.Series(dtype=str)).notna()] if "Klasse" in t else t.head(0)
    rows = [
        {
            "uid": r["UID"],
            "name": r["Firma"],
            "rating": r["Klasse"],
            "p_12m": r["Risiko 12 Mt."] / 100,
            "amount": r["Forderung CHF"],
            "expected_loss": r["Erwarteter Verlust CHF"],
        }
        for _, r in found.iterrows()
    ]
    return {
        "positions": rows,
        "not_found": [e for e in amounts if e not in set(found.get("Eingabe", []))],
        "total_amount": float(sum(r["amount"] for r in rows)),
        "expected_loss": float(sum(r["expected_loss"] for r in rows)),
    }
