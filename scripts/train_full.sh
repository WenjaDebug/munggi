#!/usr/bin/env bash
# Vollständiges Training: Panel neu bauen, Modelle trainieren, ausführliche Auswertung, Barometer.
# Schiebt Kennzahlen, Grafiken und Aggregat-Tabellen (keine Firmenlisten) auf den Branch 'results',
# auch wenn ein Schritt scheitert (dann mit Log zur Fehlersuche).
#
#   FR_DATA_DIR=/pfad/zu/munggi-data bash scripts/train_full.sh   # PARSE=1: XML neu parsen
#
# Braucht rund 20 GB Arbeitsspeicher (Panel mit 11 Millionen Zeilen) und läuft deshalb nicht auf
# einem kostenlosen GitHub-Runner.
set -uo pipefail
cd "$(dirname "$0")/.."
[ -f .venv/bin/activate ] && source .venv/bin/activate
: "${FR_DATA_DIR:?FR_DATA_DIR fehlt}"
# Systemspeicher statt Arrow-Pool: gibt freigegebenen Speicher sofort zurück
export ARROW_DEFAULT_MEMORY_POOL=system
LOG=${LOG:-$FR_DATA_DIR/train.log}
exec > >(tee -a "$LOG") 2>&1

publish() {
  # Nur veröffentlichen, wenn der lokale Stand auf GitHub aufbaut (sonst könnte alte Geschichte
  # zurück auf GitHub gelangen)
  git fetch -q origin main
  if ! git merge-base --is-ancestor origin/main HEAD; then
    echo "== Lokaler Stand weicht von GitHub ab, nichts veröffentlicht"
    return
  fi
  rm -rf reports && mkdir -p reports
  for f in REPORT.md metrics.json evaluation.png feature_importance.png feature_importance.csv \
           calibration_test.csv ablation.png rating.png rating_*.csv barometer_*.csv; do
    cp "$FR_DATA_DIR"/models/$f reports/ 2>/dev/null || true
  done
  # Nur die Schrittmarken, nie die Ausgabe einzelner Firmen
  grep '^== ' "$LOG" > reports/run.log 2>/dev/null || true
  echo "$1" > reports/STATUS
  ID=(-c user.name=WenjaDebug -c user.email=343926189+WenjaDebug@users.noreply.github.com)
  git checkout -q -B results
  git add -f reports
  git "${ID[@]}" commit -q -m "Auswertung Training $(date +%F) ($1)"
  for i in 1 2 3 4; do git push -q -f origin results && break; sleep $((i * 15)); done
  git checkout -q main
  # Aggregate für die öffentliche App (keine Firmen): public/ auf main aktualisieren
  if [ "$1" = "ok" ]; then
    mkdir -p public
    for f in metrics.json rating_today.csv barometer_today_*.csv barometer_trend.csv; do
      cp "$FR_DATA_DIR"/models/$f public/ 2>/dev/null || true
    done
    if ! python scripts/check_public.py; then
      git checkout -q -- public
      echo "== Sperre: öffentliche Daten nicht veröffentlicht"
      return
    fi
    git add public
    git "${ID[@]}" commit -q -m "Öffentliche Kennzahlen aktualisiert $(date +%F)" || true
    for i in 1 2 3; do
      git pull -q --rebase origin main && git push -q origin main && break
      sleep $((i * 15))
    done
  fi
}

# Neuesten Code holen
git pull -q --ff-only origin main || echo "git pull fehlgeschlagen, laufe mit lokalem Stand"
echo "== $(date +%T) Start Training, Stand $(git log --oneline -1)"
# Nur installieren, wenn etwas fehlt (pip kann ohne Netz minutenlang hängen)
if ! python -c "import lightgbm, sklearn, matplotlib, munggi" 2>/dev/null; then
  timeout 600 pip install -q -e ".[model]" || { publish "pip fehlgeschlagen"; exit 1; }
fi
rm -f "$FR_DATA_DIR"/models/*.csv "$FR_DATA_DIR"/models/*.png "$FR_DATA_DIR"/models/metrics.json
if [ "${PARSE:-0}" = "1" ]; then
  echo "== $(date +%T) XML neu parsen (neue Felder)"
  munggi parse || { publish "parse fehlgeschlagen"; exit 1; }
fi
if [ "${PARSE:-0}" = "1" ] || [ ! -f "$FR_DATA_DIR/interim/purpose_table.parquet" ]; then
  echo "== $(date +%T) Zweck-Einbettung (Textmodell)"
  munggi embed || echo "Zweck-Einbettung fehlgeschlagen, weiter ohne"
fi
echo "== $(date +%T) Merkmale"
munggi features || { publish "features fehlgeschlagen"; exit 1; }
echo "== $(date +%T) Training mit voller Auswertung"
munggi train --full || { publish "train fehlgeschlagen"; exit 1; }
echo "== $(date +%T) FERTIG"
publish "ok"
echo "== Ergebnisse auf Branch results gepusht"
