"""Zweckbeschreibung als Text verstehen: mehrsprachige Einbettung, Zweck-Profil und -Gruppen.

Die Branche aus Stichworten (``panel.SECTORS``) erkennt nur wenige, deutschsprachige Muster.
Hier wird der Anfang jedes Zwecks (dort steht die Haupttätigkeit) mit einem mehrsprachigen
Satzmodell eingebettet, sodass «Betrieb eines Restaurants», «exploitation d'un restaurant» und
«gestione di un ristorante» nahe beieinander liegen. Daraus entstehen

* ``purpose_pc0`` … ``purpose_pc{N-1}``: die wichtigsten Achsen (PCA) des Zweck-Raums,
* ``purpose_group``: eine von ``N_GROUPS`` Zweck-Gruppen (k-Means), mit typischen Begriffen
  als lesbarer Bezeichnung für die Begründungen.

Die Einbettungen werden je Zweck-Schlüssel zwischengespeichert; neue Läufe rechnen nur neue
Zwecke. Ohne ``sentence-transformers`` wird ein TF-IDF-Modell auf Zeichenfolgen verwendet
(schnell, aber ohne Übersetzung zwischen den Sprachen).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

log = logging.getLogger(__name__)

HEAD_CHARS = 200
N_COMPONENTS = 8
N_GROUPS = 48
MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

# Wörter, die in fast jedem Zweck stehen und keine Tätigkeit beschreiben
_STOP = set(  # noqa: SIM905
    [
        "die",
        "der",
        "das",
        "und",
        "von",
        "im",
        "in",
        "mit",
        "sowie",
        "aller",
        "art",
        "insbesondere",
        "den",
        "des",
        "zu",
        "für",
        "eines",
        "einer",
        "ein",
        "eine",
        "auf",
        "an",
        "als",
        "oder",
        "alle",
        "sämtliche",
        "weitere",
        "damit",
        "zusammenhängende",
        "gesellschaft",
        "zweck",
        "bezweckt",
        "erbringung",
        "durchführung",
        "betrieb",
        "betreiben",
        "handel",
        "dienstleistungen",
        "bereich",
        "bereichen",
        "la",
        "le",
        "les",
        "de",
        "des",
        "du",
        "et",
        "en",
        "dans",
        "tous",
        "toutes",
        "ainsi",
        "que",
        "pour",
        "une",
        "un",
        "société",
        "but",
        "il",
        "lo",
        "gli",
        "di",
        "e",
        "in",
        "per",
        "una",
        "un",
        "società",
        "scopo",
        "della",
        "delle",
        "dei",
        "nel",
    ]
)


def purpose_head(arr) -> pd.Series:
    """Normierter Anfang des Zwecks (pyarrow-Array) als Text."""
    head = pc.utf8_lower(pc.utf8_slice_codeunits(arr, 0, HEAD_CHARS))
    return pd.Series(head.to_pandas(), dtype="string")


def purpose_key(head: pd.Series) -> pd.Series:
    """Stabiler 64-Bit-Schlüssel je Zweck-Anfang (fehlend: -1)."""
    key = pd.util.hash_array(head.fillna("").to_numpy(dtype=object), categorize=True)
    out = pd.Series(key.view("int64"), index=head.index)
    return out.where(head.notna() & (head.str.len() > 0), -1)


def _embed_transformer(texts: list[str], batch_size: int = 256) -> np.ndarray:
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(MODEL_NAME, device="cpu")
    return model.encode(
        texts, batch_size=batch_size, show_progress_bar=True, normalize_embeddings=True
    ).astype("float32")


def _embed_tfidf(texts: list[str]) -> np.ndarray:
    from sklearn.decomposition import TruncatedSVD
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.preprocessing import normalize

    x = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=5, max_features=200_000)
    m = x.fit_transform(texts)
    z = TruncatedSVD(n_components=min(64, m.shape[1] - 1), random_state=0).fit_transform(m)
    return normalize(z).astype("float32")


def _has_transformer() -> bool:
    try:
        import sentence_transformers  # noqa: F401
    except ImportError:
        return False
    return True


def _group_terms(texts: pd.Series, groups: np.ndarray, top: int = 3) -> dict[int, str]:
    """Typische Wörter je Gruppe: häufig in der Gruppe, selten insgesamt."""
    words = texts.str.findall(r"[a-zà-ÿ]{4,}").map(lambda w: set(w) - _STOP)
    df = pd.DataFrame({"g": groups, "w": words}).explode("w").dropna()
    total = df["w"].value_counts()
    out = {}
    for g, part in df.groupby("g"):
        cnt = part["w"].value_counts()
        cnt = cnt[cnt >= 5]
        score = (cnt / len(part)) * np.log(total.sum() / total[cnt.index])
        out[int(g)] = ", ".join(score.sort_values(ascending=False).head(top).index)
    return out


def build_purpose_table(
    hr_path: Path, out_dir: Path, backend: str = "auto", seed: int = 0
) -> pd.DataFrame:
    """Einbettung aller Zweck-Anfänge, Zweck-Profil (PCA) und Zweck-Gruppen (k-Means)."""
    from sklearn.cluster import MiniBatchKMeans
    from sklearn.decomposition import PCA

    heads = []
    pf = pq.ParquetFile(hr_path)
    for batch in pf.iter_batches(batch_size=200_000, columns=["purpose"]):
        heads.append(purpose_head(batch["purpose"]))
    head = pd.concat(heads, ignore_index=True).dropna()
    head = head[head.str.len() > 0].drop_duplicates()
    keys = purpose_key(head)
    log.info("Zwecke: %d verschiedene", len(head))

    used = "transformer" if backend != "tfidf" and _has_transformer() else "tfidf"
    if used == "tfidf":
        # TF-IDF wird jedes Mal auf allen Zwecken neu gelernt (wenige Minuten)
        log.warning("Zweck-Einbettung mit TF-IDF (ohne sentence-transformers)")
        emb = _embed_tfidf(head.tolist())
    else:
        # Satzmodell: Einbettungen je Zweck zwischenspeichern, nur neue Zwecke rechnen
        cache_path = out_dir / "purpose_embeddings.npz"
        c_keys, c_emb = np.array([], dtype="int64"), np.zeros((0, 0), dtype="float32")
        if cache_path.exists():
            z = np.load(cache_path)
            c_keys, c_emb = z["keys"], z["emb"]
        new = ~np.isin(keys.to_numpy(), c_keys)
        if new.any():
            log.info("Neue Zwecke einbetten: %d", int(new.sum()))
            e_new = _embed_transformer(head[new].tolist())
            c_keys = np.concatenate([c_keys, keys.to_numpy()[new]])
            c_emb = np.vstack([c_emb, e_new]) if len(c_emb) else e_new
            out_dir.mkdir(parents=True, exist_ok=True)
            np.savez(cache_path, keys=c_keys, emb=c_emb)
        pos = pd.Series(np.arange(len(c_keys)), index=c_keys)
        emb = c_emb[pos.reindex(keys.to_numpy()).to_numpy()]

    n_pc = min(N_COMPONENTS, emb.shape[1], len(emb) - 1)
    pcs = PCA(n_components=n_pc, random_state=seed).fit_transform(emb).astype("float32")
    n_groups = min(N_GROUPS, max(2, len(emb) // 20))  # kleine Datenmengen (Tests)
    km = MiniBatchKMeans(n_clusters=n_groups, random_state=seed, batch_size=8192, n_init=3)
    groups = km.fit_predict(emb)
    terms = _group_terms(head.reset_index(drop=True), groups)

    table = pd.DataFrame({"purpose_key": keys.to_numpy(), "purpose_group": groups.astype("int16")})
    for i in range(n_pc):
        table[f"purpose_pc{i}"] = pcs[:, i]
    out_dir.mkdir(parents=True, exist_ok=True)
    table.to_parquet(out_dir / "purpose_table.parquet", index=False)
    (out_dir / "purpose_groups.json").write_text(
        json.dumps({"backend": used, "terms": terms}, ensure_ascii=False, indent=1)
    )
    log.info("Zweck-Tabelle: %d Zwecke, %d Gruppen (%s)", len(table), n_groups, used)
    return table


def load_group_terms(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    return {str(k): v for k, v in json.loads(path.read_text())["terms"].items()}
