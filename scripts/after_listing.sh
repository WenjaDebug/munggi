#!/usr/bin/env bash
# Wartet auf das Ende von Welle 1 und startet danach automatisch Welle 2.
# Start (im Hintergrund, überlebt das Schliessen des Browsers):
#   tmux new -d -s welle2 'bash scripts/after_listing.sh 2>&1 | tee -a /workspace/welle2.log'
set -u
cd /workspace/munggi
source .venv/bin/activate
export FR_DATA_DIR=/workspace/munggi-data
while pgrep -f "munggi listing" >/dev/null; do sleep 30; done
munggi status
munggi select --rubric KK --rubric SB --since 2019-01-01
munggi select --rubric HR --since 2023-01-01 --sub-rubric HR02
munggi details
