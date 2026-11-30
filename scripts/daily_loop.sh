#!/usr/bin/env bash
# Startet das Tagesupdate jeden Morgen um 05:30 (Zürich). Wartet zuerst, bis das Nachladen
# der Jahre 2019–2022 fertig ist.
# Start: tmux new -d -s daily 'bash scripts/daily_loop.sh 2>&1 | tee -a /workspace/daily.log'
set -u
cd /workspace/munggi
while tmux has -t backfill 2>/dev/null; do sleep 600; done
while true; do
  now=$(date +%s)
  next=$(TZ=Europe/Zurich date -d 'today 05:30' +%s)
  [ "$next" -le "$now" ] && next=$(TZ=Europe/Zurich date -d 'tomorrow 05:30' +%s)
  echo "== nächstes Update: $(TZ=Europe/Zurich date -d "@$next" '+%a %d.%m. %H:%M') Zürich"
  sleep $((next - now))
  bash scripts/daily_update.sh
done
