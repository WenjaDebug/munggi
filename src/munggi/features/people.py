"""Personen-Verflechtungen als Firmensignal («Konkurs-Erfahrung» der Leitung).

Aus den Abschnitten «Eingetragene Personen …» / «Ausgeschiedene Personen …» (de/fr/it) wird
für jede Meldung die Liste der genannten natürlichen Personen gelesen. Gespeichert wird nur ein
Hash aus Name, Vorname und Heimatort/Nationalität, nie der Name selbst. Das Merkmal ist
anschliessend rein firmenbezogen: «Wie viele Personen dieser Firma waren schon bei einer anderen
Firma, die in Konkurs ging?» Es gibt keine Personenliste und keine Bewertung von Personen.
"""

from __future__ import annotations

import hashlib
import re

import pandas as pd

# Alle Abschnittstitel, die Personen auflisten (de/fr/it, viele Schreibvarianten):
# «Eingetragene Personen neu oder mutierend», «Gelöschte Person», «Personne radiée», …
_HEADER = r"(?:^|(?<=\.\s))[^.:;\[\]]{0,45}?\b(?:[Pp]ersone?n?|[Pp]ersonnes?)\b[^.:;\[\]]{0,45}?"
_SECTION = re.compile(rf"({_HEADER}):\s*(.+?)(?=\.\s+[A-ZÄÖÜÉ][^.;:]{{2,80}}:|\.?\s*$)", re.S)
# Abschnitte mit ausscheidenden Personen
_OUT = re.compile(r"Ausgeschieden|Gelöscht|radi[ée]|dimissionar|cancellat", re.I)
# Sitzangabe statt Heimatort: Das ist eine Firma ohne CHE-Nummer (z. B. ausländische Gesellschaft)
_SEAT = re.compile(r"^(?:in|à|a)\s")
_BRACKET = re.compile(r"\[[^\]]*\]|\([^)]*\)")


def person_keys(text: str | None) -> list[str]:
    """Anonyme Schlüssel aller natürlichen Personen, die in der Meldung vorkommen."""
    return [k for k, _ in person_entries(text)]


def person_entries(text: str | None) -> list[tuple[str, bool]]:
    """(Schlüssel, scheidet aus?) für jede natürliche Person der Meldung."""
    if not text:
        return []
    keys = []
    for header, section in _SECTION.findall(text):
        out = bool(_OUT.search(header))
        for entry in section.split(";"):
            if "CHE-" in entry:  # juristische Person (z. B. Gesellschafterin)
                continue
            parts = [p.strip().lower() for p in _BRACKET.sub("", entry).split(",")]
            if len(parts) < 3 or not parts[0] or not parts[1] or _SEAT.match(parts[1]):
                continue
            raw = "|".join(parts[:3])
            keys.append((hashlib.sha1(raw.encode()).hexdigest()[:16], out))
    return keys


def person_links(uids: pd.Series, dates: pd.Series, texts: pd.Series) -> pd.DataFrame:
    """Tabelle (uid, pub_date, person, out) für einen Block von Meldungen."""
    rows = [
        (u, d, k, o)
        for u, d, t in zip(uids, dates, texts, strict=True)
        if u is not None
        for k, o in person_entries(t)
    ]
    return pd.DataFrame(rows, columns=["uid", "pub_date", "person", "out"])


def bankruptcy_exposure(links: pd.DataFrame, bankrupt_date: pd.Series) -> pd.DataFrame:
    """Ab wann zählt eine Person einer Firma als «konkurserfahren»?

    Funktioniert für jedes Firmenereignis mit Datum (z. B. auch Auflösungen nach Art. 731b OR).

    ``links``: (c, pub_date, person) mit Firmen-Code ``c``.
    ``bankrupt_date``: Konkursdatum je Firmen-Code.
    Ergebnis: je (c, person) das Datum, ab dem die Person bei der Firma bekannt ist *und* eine
    andere Firma dieser Person bereits in Konkurs ist. Nur Ereignisse bis zu diesem Datum fliessen
    ein, damit kein Wissen aus der Zukunft entsteht.
    """
    first = links.groupby(["c", "person"], as_index=False)["pub_date"].min()
    # reindex statt map: map scheitert in pandas an leeren Datums-Serien
    first["bd"] = pd.to_datetime(bankrupt_date.reindex(first["c"].to_numpy()).to_numpy())
    # Je Person die zwei frühesten Konkurse, aber nur von Firmen, bei denen die Person *vor*
    # dem Konkurs eingetragen war (nicht z. B. später eingesetzte Liquidatoren).
    bd = first[first["pub_date"] < first["bd"]].sort_values(["bd", "c"], kind="stable")
    bd = bd.assign(r=bd.groupby("person").cumcount())
    if bd.empty:
        first["exposed_from"] = pd.NaT
        return first[["c", "person", "pub_date", "exposed_from"]]
    top = bd[bd["r"] < 2].set_index(["person", "r"])[["c", "bd"]].unstack("r")
    first["c1"] = first["person"].map(top[("c", 0)])
    first["b1"] = first["person"].map(top[("bd", 0)])
    first["b2"] = (
        first["person"].map(top[("bd", 1)]) if ("bd", 1) in top else pd.Series(pd.NaT, first.index)
    )
    # Konkurs einer *anderen* Firma: eigene Firma ausklammern
    other = first["b1"].where(first["c1"] != first["c"], first["b2"])
    first["exposed_from"] = pd.concat([first["pub_date"], other], axis=1).max(axis=1)
    first.loc[other.isna(), "exposed_from"] = pd.NaT
    return first[["c", "person", "pub_date", "exposed_from"]]


def mandates_at_entry(links: pd.DataFrame) -> pd.DataFrame:
    """Je (Firma, Person): bei wie vielen Firmen war die Person bekannt, als sie hier auftauchte?

    Viele gleichzeitige Mandate sind typisch für Domizil- und Strohmann-Konstrukte. Gezählt wird
    nur, was bis zum Eintrittsdatum öffentlich war.
    """
    first = links.groupby(["c", "person"], as_index=False)["pub_date"].min()
    first = first.sort_values(["person", "pub_date", "c"], kind="stable")
    first["mandates"] = first.groupby("person").cumcount() + 1
    return first[["c", "person", "pub_date", "mandates"]]


def firm_edges(links: pd.DataFrame, max_firms: int = 30) -> pd.DataFrame:
    """Verbindungen zwischen Firmen über gemeinsame Personen: (c, c2, edge_date).

    ``edge_date`` ist der Zeitpunkt, ab dem beide Einträge öffentlich waren. Personen mit sehr
    vielen Mandaten (Treuhänder, Berufs-Verwaltungsräte) verbinden Hunderte Firmen, die sonst
    nichts gemeinsam haben; sie werden ab ``max_firms`` Firmen nicht als Verbindung gezählt.
    """
    first = links.groupby(["c", "person"], as_index=False)["pub_date"].min()
    n = first.groupby("person")["c"].transform("size")
    first = first[(n >= 2) & (n <= max_firms)]
    pairs = first.merge(first, on="person", suffixes=("", "2"))
    pairs = pairs[pairs["c"] != pairs["c2"]]
    pairs["edge_date"] = pairs[["pub_date", "pub_date2"]].max(axis=1)
    return pairs.groupby(["c", "c2"], as_index=False)["edge_date"].min()


_AUDITOR = re.compile(r"Revisionsstelle|organe de r[ée]vision|ufficio di revisione", re.I)
_CHE = re.compile(r"CHE-\d{3}\.\d{3}\.\d{3}")
_CO = re.compile(r"\bc/o\s+([^,;:\]\)]{3,70})")


def service_entries(text: str | None) -> list[tuple[str, str]]:
    """Dienstleister einer Meldung: [("aud", UID der Revisionsstelle), ("co", Domizilgeber)].

    Revisionsstellen sind Firmen und stehen mit ihrer UID im Personen-Abschnitt; nur neu
    eingetragene oder mutierende zählen. Domizilgeber («c/o …») werden über ihren Namen
    erkannt und nur als Hash gespeichert (es kann eine Privatperson sein).
    """
    if not text:
        return []
    found = []
    for header, section in _SECTION.findall(text):
        if _OUT.search(header):
            continue
        for entry in section.split(";"):
            if _AUDITOR.search(entry) and (m := _CHE.search(entry)):
                found.append(("aud", m.group(0)))
    if m := _CO.search(text):
        name = re.sub(r"\s+", " ", m.group(1)).strip().lower()
        found.append(("co", hashlib.sha1(name.encode()).hexdigest()[:16]))
    return found


def service_links(uids: pd.Series, dates: pd.Series, texts: pd.Series) -> pd.DataFrame:
    """Tabelle (uid, pub_date, kind, key) der Dienstleister für einen Block von Meldungen."""
    rows = [
        (u, d, kind, key)
        for u, d, t in zip(uids, dates, texts, strict=True)
        if u is not None
        for kind, key in service_entries(t)
    ]
    return pd.DataFrame(rows, columns=["uid", "pub_date", "kind", "key"])


def active_persons(links: pd.DataFrame) -> pd.DataFrame:
    """Zu- und Abgänge je (Firma, Datum): +1 beim ersten Eintrag, −1 beim endgültigen Austritt.

    ``links``: (c, pub_date, person, out). Gezählt werden nur Personen, deren Eintritt in den
    Daten liegt; wer schon vor Datenbeginn eingetragen war, erscheint erst bei einer Mutation.
    """
    ins = links[~links["out"]].groupby(["c", "person"])["pub_date"].agg(["min", "max"])
    outs = links[links["out"]].groupby(["c", "person"])["pub_date"].max().rename("t_out")
    t = ins.join(outs, how="left")
    gone = t["t_out"] > t["max"]  # Austritt nach dem letzten Eintrag: nicht mehr aktiv
    plus = t.reset_index()[["c", "min"]].rename(columns={"min": "pub_date"}).assign(delta=1)
    minus = t[gone].reset_index()[["c", "t_out"]].rename(columns={"t_out": "pub_date"})
    return pd.concat([plus, minus.assign(delta=-1)], ignore_index=True)
