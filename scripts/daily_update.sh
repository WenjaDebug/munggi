#!/usr/bin/env bash
# Tägliche Aktualisierung: neue SHAB-Meldungen laden, alle Firmen neu bewerten, Alarme erzeugen.
# Sonntags zusätzlich neues Training mit kompletter Auswertung (scripts/long_run_body.sh).
set -uo pipefail
cd /workspace/munggi
source .venv/bin/activate
export FR_DATA_DIR=/workspace/munggi-data FR_RATE=${FR_RATE:-20} FR_CONCURRENCY=${FR_CONCURRENCY:-8}
git pull -q --ff-only origin main || echo "git pull fehlgeschlagen, laufe mit lokalem Stand"
SINCE=$(date -d '-4 days' +%F)  # Überlappung, damit verspätete Meldungen nicht fehlen
echo "== $(date '+%F %T') Tagesupdate ab $SINCE"
munggi listing --since "$SINCE" || exit 1
munggi select --rubric HR --since "$SINCE" --sub-rubric HR01 --sub-rubric HR02 --sub-rubric HR03
munggi select --rubric KK --rubric SB --since "$SINCE"
munggi details || exit 1
if [ "$(date +%u)" = "7" ]; then
  PARSE=1 bash scripts/long_run_body.sh > /workspace/long.log 2>&1
else
  # Für die Bewertung genügen die letzten ~9 Quartale (Verlauf 8 Quartale, Kalibrierung auf
  # dem jüngsten Quartal mit bekanntem Ausgang). So braucht der Lauf deutlich weniger Speicher.
  RECENT=$(date -d "$(date +%Y-%m-01) -27 months" +%Y-%m-01)
  munggi parse && munggi embed && munggi features --min-snapshot "$RECENT" && munggi score
fi
echo "== $(date '+%F %T') fertig"
