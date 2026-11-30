# Erst-Download auf RunPod

Der Download ist durch das Tempo der API begrenzt, nicht durch Rechenleistung.
Ein **CPU-Pod** reicht (kein GPU nötig, kostet nur Rappen pro Stunde).

## 1. Pod starten

- Typ: CPU, 2–4 vCPU, 8 GB RAM
- **Network Volume** mit 30 GB anlegen und unter `/workspace` einhängen. Ohne Volume ist
  beim Stoppen des Pods alles weg.
- Template: ein beliebiges Python-3.11+-Image (z. B. `runpod/base`)

## 2. Einrichten (einmal)

Solange das Repo privat ist, braucht der Clone einen GitHub-Token
(Fine-grained, nur dieses Repo, *Contents: Read-only*):

```bash
cd /workspace
git clone https://<TOKEN>@github.com/WenjaDebug/munggi.git && cd munggi
bash scripts/runpod_setup.sh
```

Fehlt `venv`: vorher `apt-get update && apt-get install -y python3-venv`.

## 3. Laufen lassen

`tmux` hält den Prozess am Leben, auch wenn das Terminal zugeht.

```bash
tmux new -s munggi
source .venv/bin/activate
export FR_DATA_DIR=/workspace/munggi-data

munggi probe                                   # zuerst Tempo messen
munggi listing --since 2019-01-01              # Welle 1, ca. 1-2 h
munggi select --rubric KK --rubric SB --since 2019-01-01
munggi select --rubric HR --since 2023-01-01
munggi details                                 # Welle 2, läuft lange
# Abkoppeln: Ctrl+B, dann D.  Wieder ankoppeln: tmux attach -t munggi
```

Abgebrochen? Einfach denselben Befehl erneut starten, er macht dort weiter.
Fortschritt jederzeit mit `munggi status`.

## 4. Tempo einstellen

Standard: 4 Anfragen/s, 4 parallel. Zeigt `munggi probe` keine Drosselung, vorsichtig
erhöhen, z. B. `export FR_RATE=8 FR_CONCURRENCY=8`. Meldet der Server 429, senkt der
Client die Rate automatisch.

## 5. Ergebnisse sichern

```bash
munggi parse
tar czf /workspace/munggi-interim.tgz -C $FR_DATA_DIR interim
```

`interim/` (Parquet, wenige GB) herunterladen; die Roh-Shards bleiben auf dem Volume.
Danach den Pod stoppen.
