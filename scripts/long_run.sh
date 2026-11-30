#!/usr/bin/env bash
# Startet einen langen Lauf, sobald die neuen Merkmale auf main liegen.
#   cd /workspace/munggi && git pull && tmux new -d -s long 'bash scripts/long_run.sh 2>&1 | tee /workspace/long.log'
# 1. wartet, bis ein noch laufendes Training fertig ist
# 2. holt alle 2 Minuten main, bis scripts/long_run_body.sh existiert (höchstens 4 Stunden)
# 3. führt scripts/long_run_body.sh in der dann aktuellen Version aus
set -uo pipefail
cd /workspace/munggi
while pgrep -f "munggi (features|train)" >/dev/null; do
  echo "$(date +%T) warte auf laufendes Training ..."
  sleep 60
done
for _ in $(seq 1 120); do
  git pull -q origin main || true
  [ -f scripts/long_run_body.sh ] && break
  echo "$(date +%T) warte auf neue Merkmale ..."
  sleep 120
done
if [ -f scripts/long_run_body.sh ]; then
  exec bash scripts/long_run_body.sh
fi
echo "Kein long_run_body.sh gefunden, starte Standardlauf"
exec bash scripts/run_model.sh
