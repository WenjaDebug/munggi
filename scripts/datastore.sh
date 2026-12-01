#!/usr/bin/env bash
# Datenstand (Rohdaten, Zwischentabellen, Modelle) als Release-Dateien in einem PRIVATEN Repo.
#
# Die Daten enthalten echte Firmennamen und gehören deshalb nie ins öffentliche Repo. Der
# Tageslauf auf GitHub Actions holt sie mit ``pull`` und legt den neuen Stand mit ``push`` ab.
#
#   DATA_TOKEN=... DATA_REPO=owner/repo bash scripts/datastore.sh push /pfad/zu/munggi-data
#   DATA_TOKEN=... DATA_REPO=owner/repo bash scripts/datastore.sh pull /pfad/zu/munggi-data
#
# Ein Stand besteht aus Teilen (je < 2 GB) und zuletzt einem Manifest mit Prüfsummen. ``pull``
# nimmt das neueste Manifest, ``push`` löscht nach erfolgreichem Hochladen ältere Stände bis auf
# einen.
set -euo pipefail

CMD=${1:?push oder pull}
DIR=${2:?Datenverzeichnis}
: "${DATA_TOKEN:?DATA_TOKEN fehlt}"
: "${DATA_REPO:?DATA_REPO fehlt}"
TAG=${DATA_TAG:-daten}
API=https://api.github.com/repos/$DATA_REPO
AUTH=(-H "Authorization: Bearer $DATA_TOKEN")  # Accept je Aufruf, sonst gehen zwei mit
WORK=${DATA_WORK:-$(mktemp -d)}

api() { curl -fsSL "${AUTH[@]}" -H "Accept: application/vnd.github+json" "$@"; }

release_id() {
  local id code
  code=$(curl -s -o /dev/null -w '%{http_code}' "${AUTH[@]}" -H "Accept: application/vnd.github+json" "$API")
  case $code in
    200) ;;
    401) echo "DATA_TOKEN ungültig oder gelöscht (401)" >&2; exit 1 ;;
    403|404) echo "DATA_TOKEN hat keinen Zugriff auf $DATA_REPO ($code)" >&2; exit 1 ;;
    *) echo "GitHub antwortet mit $code" >&2; exit 1 ;;
  esac
  id=$(api "$API/releases/tags/$TAG" 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])' 2>/dev/null || true)
  if [ -z "$id" ]; then
    id=$(api -X POST "$API/releases" -d "{\"tag_name\":\"$TAG\",\"name\":\"Datenstand\",\"body\":\"Interner Datenstand für den Tageslauf. Nicht veröffentlichen.\"}" \
      | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
  fi
  echo "$id"
}

assets() {  # name<TAB>id<TAB>url je Zeile
  api "$API/releases/$1/assets?per_page=100" \
    | python3 -c 'import json,sys; [print(a["name"], a["id"], a["url"], sep="\t") for a in json.load(sys.stdin)]'
}

push() {
  local rid stamp
  rid=$(release_id)
  stamp=$(date -u +%Y%m%d-%H%M)
  echo "== Packe $DIR"
  tar -C "$DIR" -cf - . | zstd -q -T0 -3 \
    | split -b 1900m -d -a 2 - "$WORK/munggi-data-$stamp.tar.zst.part-"
  (cd "$WORK" && sha256sum munggi-data-"$stamp".tar.zst.part-* > "manifest-$stamp.txt")
  for f in "$WORK"/munggi-data-"$stamp".tar.zst.part-* "$WORK/manifest-$stamp.txt"; do
    echo "== Lade $(basename "$f") ($(du -h "$f" | cut -f1))"
    curl -fsS --retry 4 "${AUTH[@]}" -H "Content-Type: application/octet-stream" \
      -X POST -T "$f" "https://uploads.github.com/repos/$DATA_REPO/releases/$rid/assets?name=$(basename "$f")" >/dev/null
    rm -f "$f"
  done
  # Ältere Stände löschen, den vorherigen als Rückfall behalten
  local keep
  keep=$(assets "$rid" | cut -f1 | grep '^manifest-' | sed 's/manifest-//; s/\.txt//' | sort -r | head -2 | paste -sd'|')
  assets "$rid" | while IFS=$'\t' read -r name id _; do
    if ! echo "$name" | grep -Eq "($keep)"; then
      api -X DELETE "$API/releases/assets/$id" && echo "== Gelöscht: $name"
    fi
  done
}

pull() {
  local rid manifest stamp
  rid=$(release_id)
  manifest=$(assets "$rid" | cut -f1 | grep '^manifest-' | sort -r | head -1)
  [ -n "$manifest" ] || { echo "Kein Datenstand gefunden" >&2; exit 1; }
  stamp=${manifest#manifest-}
  stamp=${stamp%.txt}
  echo "== Datenstand $stamp"
  assets "$rid" | grep -E "^(munggi-data-$stamp|$manifest)" | while IFS=$'\t' read -r name _ url; do
    curl -fsSL --retry 4 "${AUTH[@]}" -H "Accept: application/octet-stream" -o "$WORK/$name" "$url"
  done
  (cd "$WORK" && sha256sum -c --quiet "$manifest")
  mkdir -p "$DIR"
  cat "$WORK"/munggi-data-"$stamp".tar.zst.part-* | zstd -q -d -T0 | tar -C "$DIR" -xf -
  rm -f "$WORK"/munggi-data-"$stamp".tar.zst.part-* "$WORK/$manifest"
  du -sh "$DIR"
}

"$CMD"
