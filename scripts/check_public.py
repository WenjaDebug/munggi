"""Sperre vor jeder Veröffentlichung: Die Website darf keine bestehende echte Firma nennen.

Erlaubt sind nur
* erfundene Beispielfirmen (Name beginnt mit «Beispiel», UID im nie vergebenen Bereich CHE-000…),
* der Rückblick auf Firmen, deren Konkurs im SHAB stand und die danach gelöscht wurden,
* Durchschnittswerte über Gruppen mit mindestens ``MIN_GROUP`` Firmen.

Jede andere UID in den veröffentlichten Daten lässt die Prüfung scheitern, ebenso Spalten mit
Firmennamen in ``public/``. Läuft in CI und vor dem Bau der Website.

    python scripts/check_public.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parents[1]
PUBLIC = ROOT / "public"
WEB_DATA = ROOT / "web" / "src" / "data" / "munggi.json"
UID = re.compile(r"CHE-\d{3}\.\d{3}\.\d{3}")
MIN_GROUP = 200
RETRO_FORMS = {"Aktiengesellschaft", "GmbH", "Genossenschaft"}
NAME_COLUMNS = {"company_name", "name", "firma", "seat"}


def _strings(obj, path="$"):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _strings(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        yield path, obj


def check_retro(retro: dict) -> tuple[list[str], set[str]]:
    errors, uids = [], set()
    for f in retro.get("firms", []):
        uid = f.get("uid", "")
        uids.add(uid)
        if not f.get("bankrupt") or not f.get("deleted"):
            errors.append(f"Rückblick {uid}: Konkurs- oder Löschdatum fehlt")
        elif f["deleted"] <= f["bankrupt"]:
            errors.append(f"Rückblick {uid}: Löschung liegt nicht nach dem Konkurs")
        if f.get("form") not in RETRO_FORMS:
            errors.append(f"Rückblick {uid}: Rechtsform {f.get('form')!r} nicht erlaubt")
    return errors, uids


def check_web(data: dict) -> list[str]:
    errors = []
    for f in data.get("firmsDemo", []):
        if not f["name"].startswith("Beispiel ") or not f["uid"].startswith("CHE-000."):
            errors.append(f"Beispielfirma sieht echt aus: {f['name']} {f['uid']}")
    retro_errors, retro_uids = check_retro(data.get("retro", {}))
    errors += retro_errors
    for path, text in _strings(data):
        for uid in UID.findall(text):
            if not uid.startswith("CHE-000.") and uid not in retro_uids:
                errors.append(f"Echte UID ausserhalb des Rückblicks: {uid} bei {path}")
    for key in ("cantons", "forms"):
        for g in data.get(key, []):
            if g.get("firms", MIN_GROUP) < MIN_GROUP:
                errors.append(f"Gruppe zu klein ({key}): {g}")
    return errors


def check_public_dir() -> list[str]:
    errors = []
    for path in sorted(PUBLIC.glob("*.csv")):
        df = pd.read_csv(path, dtype=str)
        if NAME_COLUMNS & {c.lower() for c in df.columns}:
            errors.append(f"{path.name}: Spalte mit Firmennamen")
        if df.astype(str).apply(lambda s: s.str.contains(UID)).any().any():
            errors.append(f"{path.name}: enthält UID-Nummern")
        if "firms" in df.columns:
            small = pd.to_numeric(df["firms"], errors="coerce") < MIN_GROUP
            if small.any():
                errors.append(f"{path.name}: {int(small.sum())} Gruppen unter {MIN_GROUP} Firmen")
    retro = PUBLIC / "retro.json"
    if retro.exists():
        errors += check_retro(json.loads(retro.read_text()))[0]
    return errors


def main() -> int:
    errors = check_public_dir()
    if WEB_DATA.exists():
        errors += check_web(json.loads(WEB_DATA.read_text()))
    for e in errors:
        print("FEHLER:", e)
    if errors:
        return 1
    print("Öffentliche Daten geprüft: keine bestehende echte Firma genannt.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
