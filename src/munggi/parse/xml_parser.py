"""SHAB-Export-XML -> flache Datensätze.

Der Parser ist namespace-agnostisch und robust gegen fehlende Felder, weil sich die
Schemas je Rubrik (HR01, HR02, HR03, KK01 ...) unterscheiden. Alle Ja/Nein-Felder unter
``transaction/*/changements`` werden automatisch zu Spalten ``chg_<pfad>``, damit neue
Änderungstypen im Schema ohne Codeänderung als Feature verfügbar sind.
"""

from __future__ import annotations

import re
from typing import Any

from lxml import etree

UID_RE = re.compile(r"CHE-\d{3}\.\d{3}\.\d{3}")
_PARSER = etree.XMLParser(recover=True, huge_tree=True, resolve_entities=False, no_network=True)


def _local(tag: Any) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def _find(node: etree._Element | None, path: str) -> etree._Element | None:
    """Pfad aus lokalen Namen (``a/b/c``), ohne Namespaces."""
    for part in path.split("/"):
        if node is None:
            return None
        node = next((c for c in node if _local(c.tag) == part), None)
    return node


def _text(node: etree._Element | None, path: str) -> str | None:
    el = _find(node, path)
    if el is None or el.text is None:
        return None
    t = el.text.strip()
    return t or None


def _float(v: str | None) -> float | None:
    try:
        return float(v) if v is not None else None
    except ValueError:
        return None


def _bool(v: str | None) -> bool | None:
    return None if v is None else v.strip().lower() == "true"


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def _flatten_flags(node: etree._Element, prefix: str, out: dict[str, Any]) -> None:
    for child in node:
        name = _local(child.tag)
        if not name:
            continue
        key = f"{prefix}_{_snake(name)}"
        if len(child):
            _flatten_flags(child, key, out)
        elif child.text is not None and child.text.strip().lower() in {"true", "false"}:
            out[key] = _bool(child.text)


def _first_uid(root: etree._Element) -> str | None:
    for el in root.iter():
        if _local(el.tag) == "uid" and el.text and UID_RE.fullmatch(el.text.strip()):
            return el.text.strip()
    m = UID_RE.search(etree.tostring(root, method="text", encoding="unicode"))
    return m.group(0) if m else None


def parse_publication(xml: str | bytes) -> dict[str, Any]:
    """Eine Meldung (beliebige Rubrik) -> Datensatz. Fehlt ein Feld, ist es ``None``."""
    data = xml.encode("utf-8") if isinstance(xml, str) else xml
    root = etree.fromstring(data, _PARSER)
    meta = _find(root, "meta")
    content = _find(root, "content")
    commons = _find(content, "commonsNew")
    if commons is None:
        commons = _find(content, "commonsActual")
    company = _find(commons, "company")
    address = _find(company, "address")

    rec: dict[str, Any] = {
        "id": _text(meta, "id"),
        "rubric": _text(meta, "rubric"),
        "sub_rubric": _text(meta, "subRubric"),
        "pub_date": _text(meta, "publicationDate"),
        "language": _text(meta, "language"),
        "canton": _text(meta, "cantons"),
        "title_de": _text(meta, "title/de"),
        "journal_date": _text(content, "journalDate"),
        "uid": _first_uid(root),
        "company_name": _text(company, "name"),
        "seat": _text(company, "seat"),
        "legal_form": _text(company, "legalForm"),
        "zip": _text(address, "swissZipCode"),
        "town": _text(address, "town"),
        "street": _text(address, "street"),
        "house_number": _text(address, "houseNumber"),
        "no_address": _bool(_text(company, "noAddress")),
        "last_fosc_date": _text(content, "lastFosc/lastFoscDate"),
        "purpose": _text(commons, "purpose"),
        "capital_nominal": _float(_text(commons, "capital/nominal")),
        "capital_paid": _float(_text(commons, "capital/paid")),
        "capital_currency": _text(commons, "capital/currency"),
        "opting_out": _bool(_text(commons, "revision/optingOut")),
        "publication_text": _text(content, "publicationText"),
    }

    # Vorher/Nachher-Kapital, damit Erhöhungen und Herabsetzungen direkt sichtbar sind
    old = _find(content, "commonsActual")
    rec["capital_nominal_before"] = _float(_text(old, "capital/nominal"))

    # Art der Transaktion (z. B. update, new, delete) und alle Änderungs-Flags
    tx = _find(content, "transaction")
    if tx is not None and len(tx):
        kind = tx[0]
        rec["tx_type"] = _local(kind.tag)
        changes = _find(kind, "changements")
        if changes is not None:
            _flatten_flags(changes, "chg", rec)
    else:
        rec["tx_type"] = None
    return rec
