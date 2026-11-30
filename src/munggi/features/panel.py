"""Firmen-Panel: pro Firma und Quartal ein Zeitpunkt mit Merkmalen und Konkurs-Label.

Idee
----
Jede Firma (UID) bekommt für jedes Quartalsende ab ihrer ersten Meldung bis kurz vor ihrem
Konkurs eine Zeile («Schnappschuss»). Die Merkmale beschreiben nur, was bis zu diesem
Zeitpunkt öffentlich bekannt war. Das Label sagt, ob die Firma innerhalb der folgenden
``horizon_days`` Tage in Konkurs ging. So ist ausgeschlossen, dass Informationen aus der
Zukunft ins Modell fliessen.

Konkurs-Ereignis = frühestes von
  * HR-Mutation «Auflösung infolge Konkurs» (``chg_status_changed_bankruptcy_dissolution``)
  * Konkurs-Publikation mit UID der Firma (``KK_BANKRUPT``: vorläufige Konkursanzeige,
    Schuldenruf, Einstellung mangels Aktiven, Kollokationsplan, Schluss des Verfahrens)
"""

from __future__ import annotations

import contextlib
import ctypes
import logging
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from munggi.features.people import (
    active_persons,
    bankruptcy_exposure,
    firm_edges,
    mandates_at_entry,
    person_links,
    service_links,
)
from munggi.features.purpose import load_group_terms, purpose_head, purpose_key

log = logging.getLogger(__name__)
# Spalten werden bewusst einzeln angehängt statt mit concat: Das spart beim grossen Panel eine
# vollständige Kopie im Arbeitsspeicher. Die Warnung zur Fragmentierung ist deshalb erwartet.
warnings.filterwarnings("ignore", category=pd.errors.PerformanceWarning, module=__name__)

BANKRUPT_FLAG = "chg_status_changed_bankruptcy_dissolution"
DELETION = "HR03"  # Unterrubrik «Löschung»
NEW_ENTRY = "HR01"  # Unterrubrik «Neueintragung»
DORMANT_DAYS = 3 * 365  # so lange ohne Meldung gilt eine Firma als «still»
SHORT_HORIZONS = (3, 6)  # Monate, zusätzlich zum Haupthorizont von 12 Monaten
# Weitere Konkurs-Schritte: Die Firma ist danach «durch» und wird nicht mehr bewertet.
ENDED_FLAGS = [
    "chg_status_changed_bankruptcy_dismissal",
    "chg_status_changed_bankruptcy_revocation",
    "chg_status_changed_bankruptcy_cancellation",
    "chg_status_changed_bankruptcy_summary",
]
# KK-Rubriken, die eine eröffnete Konkursmeldung belegen (die früheste zählt)
KK_BANKRUPT = ["KK01", "KK02", "KK03", "KK04", "KK06"]
# Einstellung des Konkursverfahrens mangels Aktiven: Es ist nicht einmal genug da, um das
# Verfahren zu bezahlen. Ungesicherte Gläubiger gehen leer aus.
KK_NO_ASSETS = "KK03"
NO_ASSETS_DAYS = 270
# SB-Rubriken: Zahlungsbefehl, Pfändung, Konkursandrohung (letzte Stufe vor dem Konkurs)
SB_KINDS = {"sb_pay": "SB02", "sb_seize": "SB04", "sb_threat": "SB07"}
# Ereigniszähler (je Quartal) -> Kurzname. Daraus entstehen r4_/r8_-Merkmale.
EVENT_FLAGS = {
    "name": "chg_name_changed",
    "seat": "chg_seat_changed",
    "address": "chg_address_changed",
    "purpose": "chg_purpose_changed",
    "cap_nominal": "chg_capital_changed_nominal",
    "cap_paid": "chg_capital_changed_paid",
    "cap_other": "chg_capital_changed_other",
    "legal_status": "chg_legal_status_changed",
    "liq_731b": "chg_status_changed_liquidation_dissolution_or731b",
    "liq_normal": "chg_status_changed_liquidation_dissolution_non_exceptional",
    "suspension": "chg_status_changed_suspension",
    "reentry": "chg_status_changed_reentry",
}
# Warnsignale im Meldungstext (de/fr/it). Jede Meldung -> Ja/Nein pro Signal.
TEXT_FLAGS = {
    "persons_out": r"Ausgeschiedene Personen|Personne\(s\) et signature\(s\) radi|Personne radi"
    r"|Persone dimissionarie|Persone e firme cancellate",
    "persons_in": r"Eingetragene Personen|Inscription ou modification de personne"
    r"|Personne inscrite|Nouvelle personne inscrite|Persone iscritte",
    "auditor": r"Revisionsstelle|organe de r[ée]vision|ufficio di revisione",
    "opting_out_new": r"Verzicht auf (?:die |eine )?eingeschr[äa]nkte Revision"
    r"|eingeschr[äa]nkte Revision verzichtet|renonc\w* [àa] (?:un )?contr[ôo]le restreint"
    r"|rinunci\w*[^.]{0,15}revisione limitata",
    "co_address": r"\bc/o\b|Domizil|domicile chez|presso",
    "liquidator": r"Liquidator|liquidat(?:eur|rice)|liquidator",
    "in_liquidation": r"in Liquidation|en liquidation|in liquidazione",
    "management": r"Gesch[äa]ftsf[üu]hr|Verwaltungsrat|g[ée]rant|administrat(?:eur|rice)|gerente"
    r"|amministrat",
    # Finanzielle Schieflage ausdrücklich erwähnt (Überschuldung, Sanierung, Nachlass, ...)
    "distress": r"[ÜU]berschuld|Art\. ?725|Kapitalverlust|Sanierung|Rangr[üu]cktritt|Nachlass"
    r"|Konkursaufschub|surendett|ajournement de la faillite|assainissement|concordat"
    r"|sovraindebit|risanament|concordato|differimento del fallimento",
    # Qualifizierte Gründung oder Kapitalerhöhung: Sacheinlage, Sachübernahme
    "in_kind": r"Sacheinlage|Sach[üu]bernahme|apport en nature|reprise de biens"
    r"|conferimento in natura|assunzione di beni",
    # Liberierung durch Verrechnung: Schulden werden in Kapital umgewandelt (oft Sanierung)
    "offset": r"durch Verrechnung|Verrechnungsliberierung|par compensation"
    r"|mediante compensazione",
    # Revisionsstelle tritt zurück (steht im Abschnitt der ausgeschiedenen Personen)
    "auditor_out": r"(?:Ausgeschiedene Person|Gelöschte Person|radi[ée]e|dimissionari|cancellat)"
    r"[^:]{0,60}:[^:]{0,400}?(?:Revisionsstelle|organe de r[ée]vision|ufficio di revisione)",
}
# Grobe Branche aus dem Zweck (erste passende Regel gewinnt). Konkursquoten unterscheiden sich
# zwischen Branchen stark (Gastro, Bau, Reinigung, Transport hoch; Holdings tief).
SECTORS = {
    "gastro": r"Restaurant|Gastronomie|\bBar\b|Caf[eé]|Take-?away|Imbiss|Catering|Pizzeria"
    r"|restauration|ristorante|Kebab",
    "bau": r"Hochbau|Tiefbau|Bauunternehm|Baugesch|Gipser|Maler|Plattenleg|Bodenbel|Fassaden"
    r"|Umbau|Renovation|construction|b[âa]timent|r[ée]novation|costruzion|edil",
    "reinigung": r"Reinigung|Hauswartung|nettoyage|pulizi",
    "transport": r"Transport|Logistik|Kurier|Umz[üu]g|Taxi|d[ée]m[ée]nagement|trasport",
    "auto": r"Garage|Autohandel|Fahrzeug|Occasion|automobil|v[ée]hicule|carrosserie",
    "beauty": r"Coiffeur|Kosmetik|Beauty|Nagelstudio|Massage|coiffure|parrucchier|estetic",
    "it": r"Software|Informatik|informatique|informatica|Webdesign|digital",
    "immo": r"Immobilien|Liegenschaft|immobili",
    "holding": r"Beteiligung|Holding|participations|partecipazion|Verm[öo]gensverwaltung",
    "beratung": r"Beratung|Treuhand|Consulting|conseil|fiduciaire|consulenza",
    "handel": r"Handel|Import|Export|commerce|commercio|Vertrieb",
}
# Verweis auf die vorherige Meldung: «(SHAB Nr. 61 vom 29.03.2021, …)», «(No. FOSC 102 du …)»,
# bei Sitzverlegungen auch nur «(vom 05.05.2021, Publ. …)» / «(du …)» / «(del …)».
PREV_PUB_RE = (
    r"\((?:(?:No|Nr|N°)\.?\s*)?(?:SHAB|FOSC|FUSC|vom |du |del )"
    r"[^)]*?(?P<d>\d{2})\.(?P<m>\d{2})\.(?P<y>\d{4})"
)
# Stammdaten-Texte: als Kategorie (Modell) bzw. als Text (Anzeige) ins Panel
CATEGORY_STATIC = {"legal_form", "canton", "sector", "purpose_group"}
TEXT_STATIC = CATEGORY_STATIC | {"company_name", "seat"}
STATIC_COLS = [
    "legal_form",
    "canton",
    "capital_nominal",
    "capital_paid",
    "opting_out",
    "no_address",
]


@dataclass
class Events:
    hr: pd.DataFrame
    sb: pd.DataFrame
    kk: pd.DataFrame
    data_end: pd.Timestamp
    # (uid, pub_date, person): anonyme Personen-Schlüssel je Meldung, siehe ``people.py``
    people: pd.DataFrame | None = None
    # Zweck-Profil und Zweck-Gruppe je Zweck-Schlüssel, siehe ``purpose.py`` (optional)
    purpose: pd.DataFrame | None = None
    # Löschdatum je UID (Rubrik HR03), sofern danach keine weitere Meldung der Firma folgt
    deleted: pd.Series | None = None
    # (uid, pub_date, kind, key): Revisionsstelle ("aud") und Domizilgeber ("co") je Meldung
    services: pd.DataFrame | None = None


def _text_features(text) -> dict:
    """Signal-Flags und Datum der vorherigen SHAB-Meldung aus dem Meldungstext."""
    out = {
        f"txt_{k}": pc.match_substring_regex(text, rx, ignore_case=True).fill_null(False)
        for k, rx in TEXT_FLAGS.items()
    }
    m = pc.extract_regex(text, PREV_PUB_RE)
    parts = [m.field(f).cast("string") for f in ("y", "m", "d")]
    date_str = pc.binary_join_element_wise(*parts, "-")
    out["prev_pub_date"] = pc.strptime(date_str, format="%Y-%m-%d", unit="s", error_is_null=True)
    return out


def load_events(interim_dir: Path, batch_size: int = 100_000) -> Events:
    """Liest die Tabellen blockweise; grosse Textspalten werden sofort zu Merkmalen verdichtet."""
    path = interim_dir / "publications_HR.parquet"
    pf = pq.ParquetFile(path)
    names = pf.schema_arrow.names
    wanted = ["uid", "pub_date", "sub_rubric", "company_name", "seat", "street", "house_number"]
    wanted += ["zip"]
    wanted += [*STATIC_COLS, "last_fosc_date", "capital_nominal_before"]
    wanted += [BANKRUPT_FLAG, *ENDED_FLAGS]
    wanted += list(EVENT_FLAGS.values())
    cols = [c for c in dict.fromkeys(wanted) if c in names]
    extra = [c for c in ("purpose", "publication_text") if c in names]
    parts, links, services = [], [], []
    for batch in pf.iter_batches(batch_size=batch_size, columns=[*cols, *extra]):
        df = batch.select(cols).to_pandas()
        if "purpose" in extra:
            df["purpose_len"] = (
                pc.utf8_length(batch["purpose"]).cast("float32").to_numpy(zero_copy_only=False)
            )
            # Nur der Anfang des Zwecks: Dort steht die Haupttätigkeit, später folgen
            # Standardklauseln («kann Liegenschaften erwerben, Beteiligungen eingehen ...»).
            head = pc.utf8_slice_codeunits(batch["purpose"], 0, 120)
            masks = [
                pc.match_substring_regex(head, rx, ignore_case=True)
                .fill_null(False)
                .to_numpy(zero_copy_only=False)
                for rx in SECTORS.values()
            ]
            df["sector"] = np.select(masks, list(SECTORS), default="andere")
            df["purpose_key"] = purpose_key(purpose_head(batch["purpose"])).to_numpy()
        if "publication_text" in extra:
            for name, arr in _text_features(batch["publication_text"]).items():
                df[name] = arr.to_pandas()
            texts = batch["publication_text"].to_pylist()
            links.append(person_links(df["uid"], df["pub_date"], texts))
            services.append(service_links(df["uid"], df["pub_date"], texts))
        parts.append(df)
    hr = pd.concat(parts, ignore_index=True)
    del parts
    hr = hr.loc[hr["uid"].notna() & hr["pub_date"].notna()].reset_index(drop=True)
    # Ja/Nein-Spalten mit Lücken kommen als «object» an (8 Byte je Wert statt 1)
    for col in hr.columns:
        if hr[col].dtype == object and col.startswith(("chg_", "txt_", "flag_")):
            hr[col] = hr[col].fillna(False).astype(bool)
    data_end = hr["pub_date"].max()
    # Löschungen (HR03) sind kein Ereignis der laufenden Firma, sondern ihr Ende. Folgt nach der
    # Löschung noch eine Meldung (Wiedereintragung), gilt die Firma weiter als bestehend.
    deleted = None
    if "sub_rubric" in hr:
        is_del = (hr["sub_rubric"] == DELETION).to_numpy()
        last_other = hr.loc[~is_del].groupby("uid")["pub_date"].max()
        last_del = hr.loc[is_del].groupby("uid")["pub_date"].max()
        revived = last_other.reindex(last_del.index) > last_del
        deleted = last_del[~revived.fillna(False).to_numpy()]
        hr = hr.loc[~is_del].reset_index(drop=True)
        hr["is_new"] = (hr.pop("sub_rubric") == NEW_ENTRY).to_numpy()
        log.info("Löschungen: %d Firmen", len(deleted))
    if "street" in hr and "zip" in hr:
        # Adresse als Schlüssel: Strasse + Hausnummer + PLZ (ohne Hausnummer: nur Strasse + PLZ)
        street = hr["street"].astype("string").str.lower().str.strip()
        if "house_number" in hr:
            num = hr["house_number"].astype("string").str.lower().str.replace(" ", "")
            street = street + " " + num.fillna("")
        addr = street.str.strip() + "|" + hr["zip"].astype("string")
        hr["addr"] = pd.factorize(addr, use_na_sentinel=True)[0].astype("int64")
        hr = hr.drop(columns=[c for c in ("street", "zip", "house_number") if c in hr])
    if "seat" in hr:
        seat_key = hr["seat"].astype("string").str.lower().str.strip()
        hr["seat_id"] = pd.factorize(seat_key, use_na_sentinel=True)[0].astype("int64")
    if "capital_nominal_before" in hr:
        before, now = hr.pop("capital_nominal_before"), hr["capital_nominal"]
        hr["flag_cap_down"] = (now < before).fillna(False)
        hr["flag_cap_up"] = (now > before).fillna(False)
    if "no_address" in hr:
        hr["no_address"] = hr["no_address"].astype("float32")
    if "last_fosc_date" in hr:
        # Strukturierte Angabe zur Vormeldung; der Verweis im Text dient als Ersatz
        lf = pd.to_datetime(hr.pop("last_fosc_date"), errors="coerce")
        if "prev_pub_date" in hr:
            hr["prev_pub_date"] = lf.fillna(pd.to_datetime(hr["prev_pub_date"], errors="coerce"))
        else:
            hr["prev_pub_date"] = lf
    if "prev_pub_date" in hr:
        # Tippfehler im Text («06.02.0023») ergeben unmögliche Jahre: verwerfen statt abstürzen
        prev = pd.to_datetime(hr["prev_pub_date"], errors="coerce")
        year = prev.dt.year
        prev = prev.where((year >= 1880) & (year <= 2100))
        hr["prev_pub_date"] = prev.astype("datetime64[ns]")
        gap = (hr["pub_date"].astype("datetime64[ns]") - hr["prev_pub_date"]).dt.days
        hr["gap_prev_days"] = gap.where(gap >= 0).astype("float32")

    def small(name: str) -> pd.DataFrame:
        p = interim_dir / f"publications_{name}.parquet"
        if not p.exists():
            return pd.DataFrame(columns=["uid", "pub_date", "sub_rubric"])
        df = pq.read_table(p, columns=["uid", "pub_date", "sub_rubric"]).to_pandas()
        return df[df["uid"].notna() & df["pub_date"].notna()].copy()

    people = pd.concat(links, ignore_index=True) if links else None
    if people is not None:
        people = people[people["pub_date"].notna()]
        n_pers = people["person"].nunique()
        log.info("Personen-Verknüpfungen: %d (%d Personen)", len(people), n_pers)
    purpose = None
    table = interim_dir / "purpose_table.parquet"
    if table.exists():
        purpose = pd.read_parquet(table)
        terms = load_group_terms(interim_dir / "purpose_groups.json")
        purpose["purpose_group"] = purpose["purpose_group"].astype(str).map(terms).fillna("andere")
    release_memory()
    return Events(
        hr=hr,
        sb=small("SB"),
        kk=small("KK"),
        data_end=data_end,
        people=people,
        purpose=purpose,
        deleted=deleted,
        services=pd.concat(services, ignore_index=True) if services else None,
    )


def write_parquet_chunked(df: pd.DataFrame, path: Path, rows: int = 1_000_000) -> None:
    """Schreibt in Blöcken: ``to_parquet`` würde die ganze Tabelle einmal nach Arrow kopieren."""
    writer = None
    try:
        for start in range(0, len(df), rows):
            table = pa.Table.from_pandas(df.iloc[start : start + rows], preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(path, table.schema)
            writer.write_table(table)
    finally:
        if writer is not None:
            writer.close()


def _quarter_index(dates: pd.Series, base_year: int) -> pd.Series:
    return ((dates.dt.year - base_year) * 4 + (dates.dt.month - 1) // 3).astype("int32")


def _quarter_end(k: np.ndarray, base_year: int) -> pd.DatetimeIndex:
    periods = pd.PeriodIndex(
        [pd.Period(year=base_year + int(i) // 4, quarter=int(i) % 4 + 1, freq="Q") for i in k]
    )
    return periods.end_time.normalize()


def _exposure_counts(exp: pd.DataFrame, name: str, base_year: int) -> pd.Series:
    """Neu «exponierte» Personen je (Firma, Quartal) aus ``bankruptcy_exposure``."""
    e = exp.dropna(subset=["exposed_from"])
    k = _quarter_index(pd.to_datetime(e["exposed_from"]), base_year)
    return e.assign(k=k).groupby(["c", "k"]).size().rename(name)


def release_memory() -> None:
    """Gibt freigewordenen Speicher an das System zurück (Arrow-Pool und glibc)."""
    pa.default_memory_pool().release_unused()
    with contextlib.suppress(OSError):  # ohne glibc (macOS, Windows) nichts tun
        ctypes.CDLL("libc.so.6").malloc_trim(0)


def _compact(a: np.ndarray) -> np.ndarray:
    """Ganzzahlige Zähler als int16 (halber Speicher gegenüber float32), sonst float32."""
    a = np.asarray(a)
    if a.size == 0:
        return a.astype("float32")
    lo, hi = np.nanmin(a), np.nanmax(a)
    in_range = np.isfinite(lo) and np.isfinite(hi) and lo >= -32768 and hi <= 32767
    if in_range and not np.isnan(a).any() and np.array_equal(a, np.trunc(a)):
        return a.astype("int16")
    return a.astype("float32")


def _grid_key(c, k) -> np.ndarray:
    """Eindeutiger Schlüssel aus Firma und Quartal (Quartal < 4096)."""
    return np.asarray(c, dtype="int64") * 4096 + np.asarray(k, dtype="int64")


def _attach(grid: pd.DataFrame, right: pd.DataFrame | pd.Series, fill: float | None = 0.0) -> None:
    """Hängt Werte je (Firma, Quartal) an das Gitter, ohne es zu kopieren (anders als ``merge``).

    ``right`` hat einen Index oder Spalten ``c`` und ``k`` mit eindeutigen Paaren; jede weitere
    Spalte wird als float32 übernommen, fehlende Paare erhalten ``fill``.
    """
    if isinstance(right, pd.Series):
        right = right.to_frame()
    if not {"c", "k"} <= set(right.columns):
        right = right.reset_index()
    pos = pd.Index(_grid_key(right["c"], right["k"])).get_indexer(
        _grid_key(grid["c"].to_numpy(), grid["k"].to_numpy())
    )
    hit = pos >= 0
    for col in right.columns:
        if col in ("c", "k"):
            continue
        vals = right[col].to_numpy("float32")
        out = np.full(len(grid), np.nan if fill is None else fill, dtype="float32")
        out[hit] = vals[pos[hit]]
        grid[col] = out if fill is None else _compact(out)


def _ck_frame(src: pd.DataFrame | pd.Series) -> pd.DataFrame:
    """Quelle mit Spalten ``c`` und ``k`` (statt Index)."""
    if isinstance(src, pd.Series):
        src = src.to_frame()
    if not {"c", "k"} <= set(src.columns):
        src = src.reset_index()
    return src


class _Windows:
    """Fenster-Summen (1, 4 und 8 Quartale) direkt aus spärlichen Zählern je (Firma, Quartal).

    Statt jede Zählerspalte erst über das ganze Gitter (13 Mio. Zeilen) auszubreiten und dann
    aufzusummieren, wird jeder Zähler um 0 bis 7 Quartale verschoben auf die behaltenen Zeilen
    addiert. Gezählt wird nur, was im Bewertungszeitraum der Firma liegt (wie im Gitter).
    """

    R1 = ("n_ev", "n_sb", "n_persons_out")

    def __init__(self, grid: pd.DataFrame, first_q: pd.Series, end_q: pd.Series, k_min: int):
        self.k_min = k_min
        self.index = pd.Index(_grid_key(grid["c"].to_numpy(), grid["k"].to_numpy()))
        self.n = len(self.index)
        n_firms = int(first_q.index.max()) + 1 if len(first_q) else 0
        self.lo = np.full(n_firms, np.iinfo("int32").max, dtype="int64")
        self.lo[first_q.index.to_numpy()] = first_q.to_numpy()
        self.hi = np.full(n_firms, -1, dtype="int64")
        self.hi[end_q.index.to_numpy()] = end_q.to_numpy()
        self.cols: dict[str, np.ndarray] = {}

    def _valid(self, c: np.ndarray, k: np.ndarray) -> np.ndarray:
        """Liegt (Firma, Quartal) im Bewertungszeitraum der Firma (erste Meldung bis Ende)?"""
        ok = (c >= 0) & (c < len(self.lo))
        ok[ok] = (k[ok] >= self.lo[c[ok]]) & (k[ok] <= self.hi[c[ok]])
        return ok

    def clamp(self, src: pd.DataFrame | pd.Series, how: str) -> pd.DataFrame:
        """Werte vor dem ersten Panel-Quartal auf dieses verschieben und zusammenfassen.

        So tragen Bestände (Summe), laufende Maxima und zuletzt bekannte Werte die
        Vorgeschichte mit, ohne dass das Gitter Zeilen vor ``min_snapshot`` braucht.
        """
        src = _ck_frame(src)
        c, k = src["c"].to_numpy("int64"), src["k"].to_numpy("int64")
        src = src[self._valid(c, k)]
        src = src.assign(k=np.maximum(src["k"].to_numpy("int64"), self.k_min))
        return src.groupby(["c", "k"], sort=True).agg(how).reset_index()

    def add(self, src: pd.DataFrame | pd.Series, cols: list[str]) -> None:
        src = _ck_frame(src)
        c, k = src["c"].to_numpy("int64"), src["k"].to_numpy("int64")
        ok = self._valid(c, k)
        c, k = c[ok], k[ok]
        pos = [self.index.get_indexer(_grid_key(c, k + d)) for d in range(8)]
        for col in cols:
            vals = src[col].to_numpy("float32")[ok]
            acc = np.zeros(self.n, dtype="float32")
            r1 = None
            for d, p in enumerate(pos):
                hit = p >= 0
                acc[p[hit]] += vals[hit]  # (Firma, Quartal) ist je Quelle eindeutig
                if d == 0 and col in self.R1:
                    r1 = _compact(acc)
                if d == 3:
                    self.cols[f"r4_{col[2:]}"] = _compact(acc)
            self.cols[f"r8_{col[2:]}"] = _compact(acc)
            if r1 is not None:
                self.cols[f"r1_{col[2:]}"] = r1


def _location_features(
    grid: pd.DataFrame,
    hr: pd.DataFrame,
    bankrupt_date: pd.Series,
    base_year: int,
    key: str,
    prefix: str,
    win: _Windows,
) -> pd.DataFrame:
    """Bestand an Firmen und Konkursen am aktuellen Ort (Adresse oder Gemeinde), je Quartal.

    Ein Konkurs zählt für den Ort erst ab dem Konkursquartal und nur, wenn die Firma vorher
    dort eingetragen war. Die eigene Firma ist im Panel nur vor ihrem Konkurs enthalten.
    """
    a = hr.loc[hr[key] >= 0, ["c", "q", key]].rename(columns={key: "addr"})
    fa = a.groupby(["addr", "c"], as_index=False)["q"].min()
    bq = _quarter_index(bankrupt_date.reset_index(drop=True), base_year)
    bq.index = bankrupt_date.index
    fa["bq"] = fa["c"].map(bq)
    firms = fa.groupby(["addr", "q"]).size().rename("n_addr_firms")
    br = fa[fa["bq"].notna() & (fa["q"] <= fa["bq"])]
    br = br.assign(k=br["bq"].astype("int32")).groupby(["addr", "k"]).size()
    tab = pd.concat(
        [firms.rename_axis(["addr", "k"]), br.rename("n_addr_bankrupt")], axis=1
    ).fillna(0)
    tab = tab.sort_index()
    tab = tab.groupby(level="addr").cumsum().astype("float32").reset_index()
    firms_col, bank_col = f"{prefix}_firms", f"{prefix}_bankrupt"
    tab = tab.rename(columns={"n_addr_firms": firms_col, "n_addr_bankrupt": bank_col})

    # aktuelle Adresse der Firma je Quartal (zuletzt bekannte)
    cur = a.groupby(["c", "q"])["addr"].last().rename_axis(["c", "k"])
    cur = win.clamp(cur, "last")
    # Nur Schlüsselspalten anfassen: Das Gitter selbst wird nicht kopiert
    g = pd.DataFrame({"c": grid["c"].to_numpy(), "k": grid["k"].to_numpy()})
    _attach(g, cur, fill=None)
    g["addr"] = g.groupby("c", sort=False)["addr"].ffill().fillna(-1).astype("int64")
    g["row"] = np.arange(len(g))
    g = g.sort_values("k", kind="stable")
    tab["k"] = tab["k"].astype("int32")
    g = pd.merge_asof(
        g[["k", "addr", "row"]], tab.sort_values("k"), on="k", by="addr", direction="backward"
    )
    g = g.sort_values("row")
    miss = g["addr"].to_numpy() < 0
    for col in (firms_col, bank_col):
        vals = g[col].to_numpy("float32").copy()
        vals[miss] = np.nan
        grid[col] = vals
    return grid


def _peer_wave(grid: pd.DataFrame, bdate: pd.Series) -> pd.DataFrame:
    """Konkurswelle im Umfeld: Konkurse der letzten 12 Monate in derselben Branche und demselben
    Kanton je Firma, relativ zur Quote aller Firmen im selben Quartal (1 = wie der Durchschnitt).

    Relativ statt absolut, damit das Merkmal nicht einfach das steigende Konkursniveau lernt.
    Gezählt werden nur Konkurse bis zum Bewertungszeitpunkt.
    """
    if not {"sector", "canton"} <= set(grid.columns):
        return grid
    last = grid.groupby("c", sort=False).tail(1)
    b = last.assign(bd=bdate.loc[last.index].to_numpy()).dropna(subset=["bd"])
    snaps = np.sort(grid["snapshot"].unique())
    rows = []
    for snap in snaps:
        win = b[(b["bd"] <= snap) & (b["bd"] > snap - np.timedelta64(365, "D"))]
        cnt = win.groupby(["sector", "canton"], observed=True).size().rename("peer_b")
        rows.append(cnt.reset_index().assign(snapshot=snap, all_b=len(win)))
    wave = pd.concat(rows, ignore_index=True)
    size = grid.groupby(["sector", "canton", "snapshot"], observed=True).size().rename("peer_n")
    total = grid.groupby("snapshot").size().rename("all_n")
    for col in ("sector", "canton"):
        wave[col] = wave[col].astype(grid[col].dtype)
    keys = grid[["sector", "canton", "snapshot"]]
    out = keys.merge(wave, on=["sector", "canton", "snapshot"], how="left")
    out = out.join(size, on=["sector", "canton", "snapshot"]).join(total, on="snapshot")
    all_b = out["snapshot"].map(wave.groupby("snapshot")["all_b"].first()).fillna(0)
    overall = (all_b / out["all_n"]).replace(0, np.nan)
    # geglättet, damit kleine Gruppen (5 Firmen, 1 Konkurs) keine Extremwerte liefern
    rate = (out["peer_b"].fillna(0) + 20 * overall) / (out["peer_n"] + 20)
    # ohne Konkurse im Fenster gibt es keine Welle: neutral 1
    grid["peer_wave"] = (rate / overall).fillna(1.0).to_numpy("float32")
    return grid


def build_panel(
    events: Events,
    horizon_days: int = 365,
    min_snapshot: str = "2021-07-01",
    consume: bool = False,
) -> pd.DataFrame:
    """Baut das Quartals-Panel. Siehe Modul-Doku für die Logik.

    ``min_snapshot``: erstes Quartal, das im Panel steht. Frühere Quartale fliessen nur in die
    gleitenden Fenster ein. Das Training beginnt mit dem Schnappschuss 2021-09-30 (Quartal ab
    2021-07-01); frühere Zeilen würden nur Speicher kosten (13 statt 10 Mio. Zeilen).

    ``consume``: gibt ``events.hr`` frei, damit die Meldungen nicht doppelt im Speicher liegen
    (für den Lauf über alle Daten; Tests verwenden dieselben Ereignisse mehrmals).
    """
    hr, sb, kk = events.hr.copy(deep=False), events.sb.copy(), events.kk.copy()
    if consume:
        events.hr = None
    data_end = events.data_end
    base_year = int(hr["pub_date"].dt.year.min())
    last_k = int(_quarter_index(pd.Series([data_end]), base_year).iloc[0])

    uids = pd.Index(hr["uid"].unique())
    hr["c"] = uids.get_indexer(hr["uid"]).astype("int32")
    hr["q"] = _quarter_index(hr["pub_date"], base_year)

    # --- Konkurs-Zeitpunkt und «durch»-Zeitpunkt je Firma ---------------------------------
    bd = hr.loc[hr[BANKRUPT_FLAG].fillna(False).astype(bool)].groupby("c")["pub_date"].min()
    kkb = kk[kk["sub_rubric"].isin(KK_BANKRUPT)].copy()
    kkb["c"] = uids.get_indexer(kkb["uid"])
    kkb = kkb[kkb["c"] >= 0].groupby("c")["pub_date"].min()
    bankrupt_date = pd.concat([bd, kkb], axis=1).min(axis=1)
    kna = kk[kk["sub_rubric"] == KK_NO_ASSETS].copy()
    kna["c"] = uids.get_indexer(kna["uid"])
    no_assets_date = kna[kna["c"] >= 0].groupby("c")["pub_date"].min()

    ended_cols = [c for c in ENDED_FLAGS if c in hr.columns]
    ended_mask = hr[ended_cols].fillna(False).astype(bool).any(axis=1) if ended_cols else None
    ended_date = (
        hr.loc[ended_mask].groupby("c")["pub_date"].min()
        if ended_cols
        else pd.Series(dtype="datetime64[ns]")
    )
    ends = [bankrupt_date, ended_date]
    if events.deleted is not None and len(events.deleted):
        # Gelöschte Firmen werden ab dem Löschquartal nicht mehr bewertet (kein Konkurs)
        dc = uids.get_indexer(events.deleted.index)
        ends.append(pd.Series(events.deleted.to_numpy()[dc >= 0], index=dc[dc >= 0]))
    stop_date = pd.concat(ends, axis=1).min(axis=1)

    first_q = hr.groupby("c")["q"].min()
    stop_q = _quarter_index(stop_date.reset_index(drop=True), base_year)
    stop_q.index = stop_date.index
    end_q = pd.Series(last_k, index=first_q.index, dtype="int32")
    has_stop = first_q.index.intersection(stop_q.index)
    end_q.loc[has_stop] = np.minimum(last_k, stop_q.loc[has_stop].to_numpy() - 1)

    # Das Panel beginnt bei ``min_snapshot``: Frühere Quartale fliessen nur als Vorgeschichte
    # ein (Fenster, Bestände, zuletzt bekannte Werte), siehe ``_Windows``.
    k_min = int(_quarter_index(pd.Series([pd.Timestamp(min_snapshot)]), base_year).iloc[0])
    first_k = np.maximum(first_q, k_min)
    n_rows = (end_q - first_k + 1).clip(lower=0).astype("int64")
    c_arr = np.repeat(first_q.index.to_numpy(), n_rows.to_numpy())
    start = np.repeat(first_k.to_numpy(), n_rows.to_numpy())
    offs = np.arange(n_rows.sum()) - np.repeat(
        np.cumsum(n_rows.to_numpy()) - n_rows.to_numpy(), n_rows.to_numpy()
    )
    grid = pd.DataFrame({"c": c_arr.astype("int32"), "k": (start + offs).astype("int32")})
    grid["first_q"] = np.repeat(first_q.to_numpy(), n_rows.to_numpy()).astype("int32")
    log.info("Panel-Gitter: %d Firmen, %d Zeilen", int(first_q.size), len(grid))
    release_memory()
    win = _Windows(grid, first_q, end_q, k_min)

    # Zweck-Profil früh anhängen: daraus entsteht auch «wie stark hat sich der Zweck geändert?»
    if events.purpose is not None and "purpose_key" in hr:
        # Spaltenweise statt ``merge``: spart eine vollständige Kopie aller Meldungen
        prof = events.purpose.drop_duplicates("purpose_key").set_index("purpose_key")
        pos = prof.index.get_indexer(hr["purpose_key"])
        hit = pos >= 0
        for col in prof.columns:
            vals = prof[col].to_numpy()
            if hit.all():
                hr[col] = vals[pos]
            else:
                out = pd.Series(vals[np.where(hit, pos, 0)], index=hr.index)
                hr[col] = out.where(hit)
        del prof, pos, hit

    # --- Ereigniszähler je Firma und Quartal ----------------------------------------------
    hr["n_ev"] = 1
    flag_cols = {short: col for short, col in EVENT_FLAGS.items() if col in hr.columns}
    flag_cols.update({k: f"txt_{k}" for k in TEXT_FLAGS if f"txt_{k}" in hr.columns})
    # Muster «Firmenbestattung»: Sitzverlegung zusammen mit neuem Namen oder neuen Personen
    hr = hr.sort_values(["c", "pub_date"], kind="stable")
    seat = hr.get(EVENT_FLAGS["seat"], pd.Series(False, hr.index)).fillna(False).astype(bool)
    name = hr.get(EVENT_FLAGS["name"], pd.Series(False, hr.index)).fillna(False).astype(bool)
    pout = hr.get("txt_persons_out", pd.Series(False, hr.index)).fillna(False).astype(bool)
    hr["flag_shell"] = seat & (name | pout)
    prev_canton = hr.groupby("c")["canton"].shift()
    hr["flag_canton_move"] = prev_canton.notna() & (hr["canton"] != prev_canton)
    flag_cols.update({"shell": "flag_shell", "canton_move": "flag_canton_move"})
    # Mantel-Muster: In derselben Meldung neuer Name, neuer Zweck und neue Personen; besonders
    # auffällig, wenn die Firma davor jahrelang still war («geweckter» Mantel).
    purp = hr.get(EVENT_FLAGS["purpose"], pd.Series(False, hr.index)).fillna(False).astype(bool)
    pin = hr.get("txt_persons_in", pd.Series(False, hr.index)).fillna(False).astype(bool)
    hr["flag_mantle"] = name & purp & pin
    flag_cols["mantle"] = "flag_mantle"
    if "gap_prev_days" in hr:
        hr["flag_wake"] = (hr["gap_prev_days"] > DORMANT_DAYS) & (name | purp | pin | seat)
        flag_cols["wake"] = "flag_wake"
    pcs = [c for c in hr.columns if c.startswith("purpose_pc")]
    extra_sums = []
    if pcs:
        # Abstand des neuen Zwecks zum vorherigen im Zweck-Raum (0 = unverändert)
        diff = hr[pcs] - hr.groupby("c", sort=False)[pcs].shift()
        hr["n_purpose_shift"] = np.sqrt((diff**2).sum(axis=1, min_count=len(pcs))).fillna(0)
        extra_sums.append("n_purpose_shift")
    flag_cols.update({k: f"flag_{k}" for k in ("cap_down", "cap_up") if f"flag_{k}" in hr})
    for short, col in flag_cols.items():
        hr[f"n_{short}"] = hr[col].fillna(False).astype(bool).astype("int8")
    agg_cols = ["n_ev", *[f"n_{s}" for s in flag_cols], *extra_sums]
    buckets = hr.groupby(["c", "q"])[agg_cols].sum().astype("float32").reset_index()
    buckets = buckets.rename(columns={"q": "k"})
    win.add(buckets, agg_cols)
    # Quartal des letzten Ereignisses (auch vor ``min_snapshot``) für «Quartale seit Ereignis»
    evk = win.clamp(buckets[["c", "k"]].assign(_last_ev_k=buckets["k"]), "max")
    _attach(grid, evk, fill=None)
    last_ev = grid.pop("_last_ev_k").groupby(grid["c"].to_numpy(), sort=False).ffill()
    last_ev = last_ev.to_numpy("float32")
    del buckets, evk

    # Betreibungen/Zahlungsbefehle (SB) mit Firmen-UID
    sb["c"] = uids.get_indexer(sb["uid"])
    sb = sb[sb["c"] >= 0]
    sb["k"] = _quarter_index(sb["pub_date"], base_year)
    sb["n_sb"] = 1
    sb_cols = ["n_sb"]
    for short, code in SB_KINDS.items():
        sb[f"n_{short}"] = (sb["sub_rubric"] == code).astype("int8")
        sb_cols.append(f"n_{short}")
    sbk = sb.groupby(["c", "k"])[sb_cols].sum().astype("float32").reset_index()
    win.add(sbk, sb_cols)
    agg_cols += sb_cols

    # Personen mit Konkurs-Erfahrung: Wie viele Personen dieser Firma waren (bis zum
    # Schnappschuss) bei einer *anderen* Firma, die bereits in Konkurs ging?
    person_cols = []
    if events.people is not None and len(events.people):
        lk = events.people.copy()
        lk["c"] = uids.get_indexer(lk["uid"])
        lk = lk[lk["c"] >= 0]
        base = lk[["c", "pub_date", "person"]]
        exp = bankruptcy_exposure(base, bankrupt_date)
        exp["k_known"] = _quarter_index(exp["pub_date"], base_year)
        known = exp.groupby(["c", "k_known"]).size().rename("n_persons_known")
        series = [known, _exposure_counts(exp, "n_persons_bankrupt", base_year)]
        # dasselbe für Auflösungen nach Art. 731b OR (Organisationsmangel) anderer Firmen
        col731 = EVENT_FLAGS["liq_731b"]
        if col731 in hr:
            d731 = hr.loc[hr[col731].fillna(False).astype(bool)].groupby("c")["pub_date"].min()
            exp731 = bankruptcy_exposure(base, d731)
            series.append(_exposure_counts(exp731, "n_persons_731b", base_year))
        for ser in series:
            ser.index = ser.index.set_names(["c", "k"])
            _attach(grid, win.clamp(ser, "sum"))
            person_cols.append(ser.name)
        # höchste Mandatszahl einer Person beim Eintritt (Bestand, laufendes Maximum)
        man = mandates_at_entry(base)
        man["k"] = _quarter_index(man["pub_date"], base_year)
        mq = man.groupby(["c", "k"])["mandates"].max().astype("float32").rename("mandates_new")
        _attach(grid, win.clamp(mq, "max"), fill=None)
        grid["max_mandates"] = grid.groupby("c", sort=False)["mandates_new"].cummax()
        grid["max_mandates"] = grid.groupby("c", sort=False)["max_mandates"].ffill()
        del grid["mandates_new"]
        # Netzwerk: Was passiert gerade bei den *anderen* Firmen derselben Personen?
        # Ereignisse zählen ab dem Quartal, in dem sowohl das Ereignis als auch die
        # Verbindung öffentlich sind; als Fenster (12/24 Monate) wie die eigenen Ereignisse.
        edges = firm_edges(base)
        edges["ek"] = _quarter_index(edges["edge_date"], base_year)

        def _ev(dates: pd.Series) -> pd.DataFrame:  # (c2, q2) je Ereignis, Index = Firma
            q = _quarter_index(dates.reset_index(drop=True), base_year).to_numpy()
            return pd.DataFrame({"c2": dates.index.to_numpy(), "q2": q}).drop_duplicates()

        net_events = {"net_bankrupt": _ev(bankrupt_date)}
        dis_cols = [EVENT_FLAGS[k] for k in ("liq_731b", "liq_normal") if EVENT_FLAGS[k] in hr]
        if dis_cols:
            dis = hr[dis_cols].fillna(False).astype(bool).any(axis=1)
            net_events["net_dissolved"] = _ev(hr.loc[dis].groupby("c")["pub_date"].min())
        thr = sb[sb["sub_rubric"] == SB_KINDS["sb_threat"]]
        net_events["net_threat"] = _ev(thr.set_index("c")["pub_date"])
        for name, ev in net_events.items():
            m = edges.merge(ev, on="c2")
            m["k"] = np.maximum(m["ek"], m["q2"]).astype("int32")
            cnt = m.groupby(["c", "k"]).size().astype("float32").rename(f"n_{name}")
            win.add(cnt, [f"n_{name}"])
            agg_cols.append(f"n_{name}")
        links_new = edges.groupby(["c", "ek"]).size().astype("float32").rename("n_net_firms")
        links_new.index = links_new.index.set_names(["c", "k"])
        _attach(grid, win.clamp(links_new, "sum"))
        person_cols.append("n_net_firms")
        # Bestand aktiver Personen: Eintritte minus endgültige Austritte
        if "out" in lk:
            ap = active_persons(lk[["c", "pub_date", "person", "out"]])
            ap["k"] = _quarter_index(ap["pub_date"], base_year)
            ap = ap.groupby(["c", "k"])["delta"].sum().astype("float32").rename("n_persons_active")
            _attach(grid, win.clamp(ap, "sum"))
            person_cols.append("n_persons_active")
        # ausscheidende Personen je Quartal (Anzahl, nicht nur «ja/nein»)
        if "out" in lk:
            lk["k"] = _quarter_index(lk["pub_date"], base_year)
            po = lk[lk["out"]].groupby(["c", "k"]).size().astype("float32")
            win.add(po.rename("n_people_out"), ["n_people_out"])
            agg_cols.append("n_people_out")

    # --- Dienstleister: Wie oft gingen Kunden derselben Revisionsstelle bzw. desselben
    # Domizilgebers in Konkurs? Gleiche Logik wie bei der Adresse (nur Wissen bis zum Quartal).
    if events.services is not None and len(events.services):
        sv = events.services.copy()
        sv["c"] = uids.get_indexer(sv["uid"])
        sv = sv[sv["c"] >= 0]
        sv["q"] = _quarter_index(sv["pub_date"], base_year)
        for kind in ("aud", "co"):
            part = sv[sv["kind"] == kind].sort_values("pub_date", kind="stable")
            if part.empty:
                continue
            part = part.assign(sid=pd.factorize(part["key"])[0].astype("int64"))
            grid = _location_features(grid, part, bankrupt_date, base_year, "sid", kind, win)
            grid[f"{kind}_rate"] = (grid[f"{kind}_bankrupt"] / grid[f"{kind}_firms"]).astype(
                "float32"
            )

    # --- Adresse: Wie viele Firmen sind hier eingetragen, wie viele davon gingen in Konkurs? --
    if "addr" in hr:
        grid = _location_features(grid, hr, bankrupt_date, base_year, "addr", "addr", win)
    # --- Sitzgemeinde: Konkursquote der Gemeinde bis zum Schnappschuss ---------------------
    if "seat_id" in hr:
        grid = _location_features(grid, hr, bankrupt_date, base_year, "seat_id", "seat", win)
        grid["seat_rate"] = (grid["seat_bankrupt"] / grid["seat_firms"]).astype("float32")

    # --- Kumulierte und gleitende Summen --------------------------------------------------
    # Das Gitter ist nach (Firma, Quartal) aufgebaut und wurde seither nicht umsortiert
    assert pd.Index(_grid_key(grid["c"], grid["k"])).is_monotonic_increasing
    firm = grid["c"].to_numpy()
    # Nur Fenster (1, 4 und 8 Quartale), siehe ``_Windows``. Gesamtsummen seit Datenbeginn
    # wachsen mit der Beobachtungszeit und werden nicht gespeichert.
    new: dict[str, np.ndarray] = {"_last_ev_k": last_ev}
    new.update(win.cols)
    del win, last_ev
    for col in person_cols:  # Bestand, kein Ereignis: nur kumuliert
        new[col[2:]] = _compact(grid[col].groupby(firm, sort=False).cumsum().to_numpy())
        del grid[col]
    del firm
    columns = {c: grid.pop(c).to_numpy() for c in list(grid.columns)}
    del grid
    columns.update(new)
    del new
    grid = pd.DataFrame(columns, copy=False)
    del columns
    if "persons_bankrupt" in grid:
        grid["share_persons_bankrupt"] = (
            grid["persons_bankrupt"] / grid["persons_known"].replace(0, np.nan)
        ).astype("float32")

    # --- Zuletzt bekannte Stammdaten -------------------------------------------------------
    purpose_cols = [c for c in hr.columns if c.startswith(("purpose_pc", "purpose_group"))]
    static = [
        c
        for c in [
            *STATIC_COLS,
            "purpose_len",
            *purpose_cols,
            "sector",
            "gap_prev_days",
            "company_name",
            "seat",
        ]
        if c in hr.columns
    ]
    hr_sorted = hr[["c", "q", "pub_date", *static]].sort_values("pub_date", kind="stable")
    # Stammdaten von vor ``min_snapshot`` gelten ab dem ersten behaltenen Quartal
    hr_sorted = hr_sorted.assign(k=np.maximum(hr_sorted["q"].to_numpy(), k_min))
    last = hr_sorted.groupby(["c", "k"])[static].last()
    del hr_sorted
    pos = pd.Index(
        _grid_key(last.index.get_level_values(0), last.index.get_level_values(1))
    ).get_indexer(_grid_key(grid["c"].to_numpy(), grid["k"].to_numpy()))
    hit = pos >= 0
    firm = grid["c"].to_numpy()
    # Spalte für Spalte: zuletzt bekannter Wert im Quartal, danach fortgeschrieben. Texte
    # laufen als Codes mit, damit nie Millionen Python-Strings entstehen.
    for col in static:
        text = col in TEXT_STATIC
        if text:
            codes, uniques = pd.factorize(last[col], sort=True)
            vals = np.where(codes >= 0, codes, np.nan)
        else:
            vals = last[col].astype("float64").to_numpy()
        out = np.full(len(grid), np.nan)
        out[hit] = vals[pos[hit]]
        out = pd.Series(out).groupby(firm, sort=False).ffill().to_numpy()
        if text:
            cat = pd.Categorical.from_codes(np.nan_to_num(out, nan=-1).astype("int32"), uniques)
            grid[col] = cat if col in CATEGORY_STATIC else pd.array(cat.astype(object), "str")
        else:
            # Kapital als float64 (Beträge), alles übrige reicht als float32
            wide = col.startswith("capital_")
            grid[col] = out.astype("float64" if wide else "float32")
    del last, pos, hit, firm
    grid["uid"] = uids.take(grid["c"].to_numpy())

    # --- Abgeleitete Merkmale --------------------------------------------------------------
    grid["age_q"] = (grid["k"] - grid["first_q"]).astype("int16")
    grid["seen_at_start"] = (grid["first_q"] == 0).astype("int8")
    since = grid["k"] - grid.pop("_last_ev_k")
    grid["q_since_event"] = since.clip(upper=6).astype("float32")
    grid["log_capital"] = np.log1p(grid["capital_nominal"].astype("float32"))
    grid["paid_ratio"] = (grid["capital_paid"] / grid["capital_nominal"].replace(0, np.nan)).astype(
        "float32"
    )
    grid["opting_out"] = grid["opting_out"].astype("float32")
    if "purpose_len" in grid:
        # gerundet, damit die exakte Länge nicht als «Fingerabdruck» einer Firma dient
        grid["purpose_len"] = (grid["purpose_len"] // 25 * 25).astype("float32")
    for col in [c for c in ("legal_form", "canton", "sector", "purpose_group") if c in grid]:
        grid[col] = grid[col].astype("category")

    # --- Zeitpunkt und Label ---------------------------------------------------------------
    uk = np.sort(grid["k"].unique())
    qend = pd.Series(_quarter_end(uk, base_year), index=uk)
    grid["snapshot"] = np.minimum(
        grid["k"].map(qend).to_numpy(), np.datetime64(data_end.normalize())
    )
    # reindex statt map: map scheitert in pandas an leeren Datums-Serien
    bdate = pd.Series(
        pd.to_datetime(bankrupt_date.reindex(grid["c"].to_numpy()).to_numpy()), index=grid.index
    )
    horizon = pd.Timedelta(days=horizon_days)
    grid["y"] = ((bdate > grid["snapshot"]) & (bdate <= grid["snapshot"] + horizon)).astype("int8")
    # Kürzere Horizonte: Konkurs innert 3 bzw. 6 Monaten (für «wie bald?»)
    for months in SHORT_HORIZONS:
        h = pd.Timedelta(days=round(months * 365 / 12))
        grid[f"y_{months}m"] = (
            (bdate > grid["snapshot"]) & (bdate <= grid["snapshot"] + h)
        ).astype("int8")
    # Ausgang des Konkurses: mangels Aktiven eingestellt (nur für Zeilen mit y = 1 von Belang)
    nadate = pd.Series(
        pd.to_datetime(no_assets_date.reindex(grid["c"].to_numpy()).to_numpy()), index=grid.index
    )
    outcome = pd.Timedelta(days=NO_ASSETS_DAYS)
    grid["y_noassets"] = (
        (grid["y"] == 1) & (nadate >= bdate) & (nadate <= bdate + outcome)
    ).astype("int8")
    grid["noassets_known"] = (grid["y"] == 1) & (bdate + outcome <= data_end)
    # Nur Zeitpunkte mit vollständig beobachtetem Fenster. Frühe Konkurse aus noch offenen
    # Fenstern mitzunehmen würde nur Positive ergänzen und die Rate verzerren.
    grid["label_known"] = grid["snapshot"] + horizon <= data_end
    grid["is_latest"] = grid["k"] == last_k
    # Seit wann ist die Firma im SHAB nachweisbar (auch vor 2023, über die Referenz im Text)?
    first_seen = hr.groupby("c")["pub_date"].min()
    if "prev_pub_date" in hr:
        first_seen = pd.concat([first_seen, hr.groupby("c")["prev_pub_date"].min()], axis=1).min(
            axis=1
        )
    known = grid["snapshot"] - grid["c"].map(first_seen)
    grid["known_years"] = (known.dt.days / 365.25).astype("float32")
    # Exaktes Alter, wenn die Neueintragung in den Daten liegt (sonst unbekannt)
    if "is_new" in hr:
        founded = hr.loc[hr["is_new"]].groupby("c")["pub_date"].min()
        fdate = pd.Series(
            pd.to_datetime(founded.reindex(grid["c"].to_numpy()).to_numpy()), index=grid.index
        )
        grid["age_years"] = ((grid["snapshot"] - fdate).dt.days / 365.25).astype("float32")
    grid = _peer_wave(grid, bdate)
    del grid["first_q"]  # statt ``drop``: keine Kopie des ganzen Panels
    return grid


# Bewusst ohne kumulierte Zähler seit Datenbeginn: Die wachsen mit der Beobachtungszeit und
# würden das Modell den Zeitraum statt das Risiko lernen lassen.
_WINDOWED = [
    *EVENT_FLAGS,
    *TEXT_FLAGS,
    *("shell", "canton_move", "cap_down", "cap_up", "people_out"),
    *("mantle", "wake", "purpose_shift"),
]
FEATURES = [
    "q_since_event",
    "known_years",
    "gap_prev_days",
    "r1_ev",
    "r4_ev",
    "r8_ev",
    "r1_persons_out",
    *[f"{p}_{s}" for s in _WINDOWED for p in ("r4", "r8")],
    "r1_sb",
    "r4_sb",
    "r8_sb",
    "r4_sb_pay",
    "r8_sb_pay",
    "r4_sb_seize",
    "r8_sb_seize",
    "r4_sb_threat",
    "r8_sb_threat",
    "addr_firms",
    "addr_bankrupt",
    "seat_firms",
    "seat_bankrupt",
    "seat_rate",
    "persons_known",
    "persons_bankrupt",
    "share_persons_bankrupt",
    "persons_731b",
    "max_mandates",
    "persons_active",
    "age_years",
    "peer_wave",
    *[f"{k}_{m}" for k in ("aud", "co") for m in ("firms", "bankrupt", "rate")],
    *[f"{p}_net_{e}" for e in ("bankrupt", "dissolved", "threat") for p in ("r4", "r8")],
    "no_address",
    "log_capital",
    "paid_ratio",
    "opting_out",
    "purpose_len",
    "purpose_group",
    *[f"purpose_pc{i}" for i in range(8)],
    "legal_form",
    "canton",
    "sector",
]


def feature_columns(panel: pd.DataFrame) -> list[str]:
    return [c for c in FEATURES if c in panel.columns]


DISSOLVING_COLS = ["r8_liq_731b", "r8_liq_normal", "r8_in_liquidation"]


def dissolving(df: pd.DataFrame) -> pd.Series:
    """Firma ist bereits aufgelöst oder in Liquidation (Meldung in den letzten 24 Monaten).

    Bei solchen Firmen ist ein Konkursverfahren oft nur noch Formsache (z. B. Liquidation nach
    Art. 731b OR durch das Konkursamt). Für ein Frühwarnsystem interessant sind vor allem die
    übrigen, noch aktiven Firmen; deshalb werden beide Gruppen getrennt ausgewertet.
    """
    cols = [c for c in DISSOLVING_COLS if c in df]
    if not cols:
        return pd.Series(False, index=df.index)
    return (df[cols].fillna(0) > 0).any(axis=1)
