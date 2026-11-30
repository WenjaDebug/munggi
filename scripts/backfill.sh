#!/usr/bin/env bash
# Lädt Handelsregister-Volltexte 2019–2022 nach, neueste Jahre zuerst, und trainiert nach
# jedem fertigen Block neu (Ergebnisse gehen wie beim langen Lauf auf den Branch 'results').
# Start: tmux new -d -s backfill 'bash scripts/backfill.sh 2>&1 | tee -a /workspace/backfill.log'
set -uo pipefail
cd /workspace/munggi
source .venv/bin/activate
export FR_DATA_DIR=/workspace/munggi-data
# 22 req/s liefen ohne eine einzige Drosselung; der Client bremst bei 429 selbst.
export FR_RATE=${FR_RATE:-40} FR_CONCURRENCY=${FR_CONCURRENCY:-16}

block() {  # $1 = Bezeichnung, danach Argumente für «munggi select»
  local name=$1; shift
  echo "== $(date +%T) Block $name: Auswahl"
  munggi select --rubric HR "$@"
  echo "== $(date +%T) Block $name: Volltexte laden"
  munggi details
  munggi reset-failed && munggi details  # einmal nachfassen
  munggi status
  echo "== $(date +%T) Block $name: neu trainieren"
  PARSE=1 bash scripts/long_run_body.sh 2>&1 | tee /workspace/long.log
}

# 1) 2022 und alle Neueintragungen ab 2022 (Gründungsdatum, Gründer, Startkapital)
munggi select --rubric HR --since 2022-01-01 --until 2022-12-31 --sub-rubric HR02
block 2022 --since 2022-01-01 --sub-rubric HR01 --sub-rubric HR03
block 2021 --since 2021-01-01 --until 2021-12-31 --sub-rubric HR01 --sub-rubric HR02 --sub-rubric HR03
block 2020 --since 2020-01-01 --until 2020-12-31 --sub-rubric HR01 --sub-rubric HR02 --sub-rubric HR03
block 2019 --since 2019-01-01 --until 2019-12-31 --sub-rubric HR01 --sub-rubric HR02 --sub-rubric HR03
echo "== $(date +%T) Nachladen komplett"
