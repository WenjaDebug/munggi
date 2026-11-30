#!/usr/bin/env bash
# Einrichtung auf einem frischen RunPod-Pod (oder jedem Linux-Rechner).
# Installiert bei Bedarf Python 3.11 (Ubuntu 20.04 liefert nur 3.8).
set -euo pipefail

cd "$(dirname "$0")/.."

have_py311() { command -v python3.11 >/dev/null 2>&1; }

if ! have_py311; then
  ver=$(python3 -c 'import sys; print(f"{sys.version_info.minor}")' 2>/dev/null || echo 0)
  if [ "$ver" -ge 11 ] && python3 -c 'import venv' 2>/dev/null; then
    PY=python3
  else
    echo ">> Installiere Python 3.11 ..."
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq software-properties-common tmux
    add-apt-repository -y ppa:deadsnakes/ppa
    apt-get update -qq
    apt-get install -y -qq python3.11 python3.11-venv python3.11-dev
    PY=python3.11
  fi
else
  PY=python3.11
fi

command -v tmux >/dev/null || (apt-get update -qq && apt-get install -y -qq tmux)

$PY -m venv .venv
source .venv/bin/activate
pip install -q --upgrade pip
pip install -q -e ".[dev]"

pytest -q
echo
echo "Bereit. Weiter mit: source .venv/bin/activate && munggi probe"
