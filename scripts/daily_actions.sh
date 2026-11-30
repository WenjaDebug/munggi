#!/usr/bin/env bash
# Tageslauf auf GitHub Actions: neue SHAB-Meldungen laden, alle Firmen mit dem gespeicherten
# Modell neu bewerten und die Durchschnittswerte für die Website nach public/ schreiben.
# Erwartet FR_DATA_DIR mit dem Datenstand (scripts/datastore.sh pull). Ein neues Training gibt
# es hier nicht: Es braucht mehr Arbeitsspeicher, als ein kostenloser Runner hat.
set -euo pipefail
: "${FR_DATA_DIR:?FR_DATA_DIR fehlt}"
export FR_RATE=${FR_RATE:-20} FR_CONCURRENCY=${FR_CONCURRENCY:-8}
export ARROW_DEFAULT_MEMORY_POOL=system

SINCE=$(date -d '-4 days' +%F)  # Überlappung, damit verspätete Meldungen nicht fehlen
RECENT=$(date -d "$(date +%Y-%m-01) -27 months" +%Y-%m-01)
step() { echo "== $(date '+%F %T') $*"; }

step "Meldungen ab $SINCE"
munggi listing --since "$SINCE"
munggi select --rubric HR --since "$SINCE" --sub-rubric HR01 --sub-rubric HR02 --sub-rubric HR03
munggi select --rubric KK --rubric SB --since "$SINCE"
munggi details
step "Parsen"
munggi parse
step "Zweck-Einbettung"
munggi embed
step "Merkmale ab $RECENT"
munggi features --min-snapshot "$RECENT" > /dev/null
step "Bewertung"
munggi score > /dev/null  # Ausgabe nennt Firmen: nicht ins öffentliche Log

step "Öffentliche Durchschnittswerte"
for f in rating_today.csv barometer_today_canton.csv barometer_today_legal_form.csv \
         barometer_today_sector.csv; do
  cp "$FR_DATA_DIR/models/$f" public/
done
python - <<'EOF'
import json, pandas as pd
from munggi.config import get_settings
s = get_settings()
tl = pd.read_parquet(s.processed_dir / "timeline.parquet", columns=["pub_date"])
json.dump({"asOf": str(tl["pub_date"].max().date())}, open("public/stand.json", "w"))
EOF
python scripts/check_public.py
step "fertig"
