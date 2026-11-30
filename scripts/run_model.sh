#!/usr/bin/env bash
# Baut das Panel, trainiert und testet das Modell und schiebt die Auswertung
# (ohne Firmenlisten) auf den Branch 'results'.
#   tmux new -d -s model 'bash scripts/run_model.sh 2>&1 | tee /workspace/model.log'
set -euo pipefail
cd /workspace/munggi
source .venv/bin/activate
export FR_DATA_DIR=/workspace/munggi-data
pip install -q -e ".[model]"
munggi features
munggi train
rm -rf reports && mkdir -p reports
cp "$FR_DATA_DIR"/models/{metrics.json,evaluation.png,feature_importance.png,feature_importance.csv,calibration_test.csv} reports/
cp /workspace/model.log reports/model.log 2>/dev/null || true
ID=(-c user.name=WenjaDebug -c user.email=343926189+WenjaDebug@users.noreply.github.com)
git checkout -B results
git add -f reports
git "${ID[@]}" commit -m "Auswertung Modelllauf $(date +%F)"
git push -f origin results
git checkout main
echo "FERTIG"
