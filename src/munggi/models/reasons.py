"""Begründungen in ganzen Sätzen.

Aus «Meldungen mit Eintritten 24 Mt.: 0» wird «In den letzten 24 Monaten keine neuen Personen
eingetragen». Jedes Merkmal hat eine Formulierung für «keins» und für eine Anzahl; unbekannte
Merkmale fallen auf «Bezeichnung: Wert» zurück.
"""

from __future__ import annotations

import math

import numpy as np

# Ereignis-Zähler: (Einzahl, Mehrzahl, Satz für «keins»)
_EVENTS: dict[str, tuple[str, str, str]] = {
    "ev": ("Handelsregister-Meldung", "Handelsregister-Meldungen", "keine Handelsregister-Meldung"),
    "name": ("Namensänderung", "Namensänderungen", "keine Namensänderung"),
    "seat": ("Sitzverlegung", "Sitzverlegungen", "keine Sitzverlegung"),
    "address": ("Adressänderung", "Adressänderungen", "keine Adressänderung"),
    "purpose": ("Zweckänderung", "Zweckänderungen", "keine Zweckänderung"),
    "cap_nominal": ("Kapitaländerung", "Kapitaländerungen", "keine Kapitaländerung"),
    "cap_paid": ("Liberierung", "Liberierungen", "keine Liberierung"),
    "cap_other": ("andere Kapitaländerung", "andere Kapitaländerungen", "keine Kapitaländerung"),
    "cap_down": ("Kapitalherabsetzung", "Kapitalherabsetzungen", "keine Kapitalherabsetzung"),
    "cap_up": ("Kapitalerhöhung", "Kapitalerhöhungen", "keine Kapitalerhöhung"),
    "legal_status": ("Rechtsformwechsel", "Rechtsformwechsel", "kein Rechtsformwechsel"),
    "liq_731b": (
        "Auflösung wegen Organisationsmangel (Art. 731b OR)",
        "Auflösungen wegen Organisationsmangel (Art. 731b OR)",
        "keine Auflösung nach Art. 731b OR",
    ),
    "liq_normal": ("Liquidationsbeschluss", "Liquidationsbeschlüsse", "kein Liquidationsbeschluss"),
    "in_liquidation": (
        "Meldung «in Liquidation»",
        "Meldungen «in Liquidation»",
        "keine Meldung «in Liquidation»",
    ),
    "suspension": ("Einstellung", "Einstellungen", "keine Einstellung"),
    "reentry": ("Wiedereintragung", "Wiedereintragungen", "keine Wiedereintragung"),
    "persons_out": (
        "Meldung mit Austritten",
        "Meldungen mit Austritten",
        "keine Personen ausgetreten",
    ),
    "people_out": ("ausgetretene Person", "ausgetretene Personen", "keine Personen ausgetreten"),
    "persons_in": (
        "Meldung mit neuen Personen",
        "Meldungen mit neuen Personen",
        "keine neuen Personen eingetragen",
    ),
    "management": (
        "Wechsel in der Leitung",
        "Wechsel in der Leitung",
        "kein Wechsel in der Leitung",
    ),
    "auditor": (
        "Meldung zur Revisionsstelle",
        "Meldungen zur Revisionsstelle",
        "keine Änderung bei der Revisionsstelle",
    ),
    "auditor_out": (
        "Rücktritt der Revisionsstelle",
        "Rücktritte der Revisionsstelle",
        "kein Rücktritt der Revisionsstelle",
    ),
    "opting_out_new": (
        "Verzicht auf die Revision",
        "Verzichte auf die Revision",
        "kein neuer Verzicht auf die Revision",
    ),
    "co_address": (
        "Meldung mit c/o- oder Domiziladresse",
        "Meldungen mit c/o- oder Domiziladresse",
        "keine c/o- oder Domiziladresse",
    ),
    "liquidator": ("Meldung mit Liquidator", "Meldungen mit Liquidator", "kein Liquidator genannt"),
    "shell": (
        "Sitzverlegung mit Namens- oder Personenwechsel",
        "Sitzverlegungen mit Namens- oder Personenwechsel",
        "keine Sitzverlegung mit Namens- oder Personenwechsel",
    ),
    "canton_move": ("Wechsel in einen anderen Kanton", "Kantonswechsel", "kein Kantonswechsel"),
    "distress": (
        "Hinweis auf Überschuldung oder Sanierung",
        "Hinweise auf Überschuldung oder Sanierung",
        "kein Hinweis auf Überschuldung oder Sanierung",
    ),
    "net_bankrupt": (
        "verbundene Firma (gleiche Personen) in Konkurs",
        "verbundene Firmen (gleiche Personen) in Konkurs",
        "keine verbundene Firma in Konkurs",
    ),
    "net_dissolved": (
        "verbundene Firma aufgelöst oder in Liquidation",
        "verbundene Firmen aufgelöst oder in Liquidation",
        "keine verbundene Firma aufgelöst",
    ),
    "net_threat": (
        "Konkursandrohung bei einer verbundenen Firma",
        "Konkursandrohungen bei verbundenen Firmen",
        "keine Konkursandrohung bei verbundenen Firmen",
    ),
    "in_kind": (
        "Meldung mit Sacheinlage oder Sachübernahme",
        "Meldungen mit Sacheinlage oder Sachübernahme",
        "keine Sacheinlage oder Sachübernahme",
    ),
    "offset": (
        "Kapitaleinlage durch Verrechnung von Schulden",
        "Kapitaleinlagen durch Verrechnung von Schulden",
        "keine Kapitaleinlage durch Verrechnung",
    ),
    "mantle": (
        "Meldung mit gleichzeitig neuem Namen, neuem Zweck und neuen Personen",
        "Meldungen mit gleichzeitig neuem Namen, neuem Zweck und neuen Personen",
        "kein gleichzeitiger Wechsel von Name, Zweck und Personen",
    ),
    "wake": (
        "Umbau nach über drei Jahren ohne Meldung",
        "Umbauten nach über drei Jahren ohne Meldung",
        "kein Umbau nach langer Stille",
    ),
    "sb": ("Betreibungsmeldung", "Betreibungsmeldungen", "keine Betreibungsmeldung"),
    "sb_pay": ("Zahlungsbefehl", "Zahlungsbefehle", "kein Zahlungsbefehl"),
    "sb_seize": ("Pfändung", "Pfändungen", "keine Pfändung"),
    "sb_threat": ("Konkursandrohung", "Konkursandrohungen", "keine Konkursandrohung"),
}
_PERIOD = {
    "r1": "im letzten Quartal",
    "r4": "in den letzten 12 Monaten",
    "r8": "in den letzten 24 Monaten",
}

LEGAL_FORMS = {
    "0101": "Einzelunternehmen",
    "0103": "Kollektivgesellschaft",
    "0104": "Kommanditgesellschaft",
    "0106": "Aktiengesellschaft",
    "0107": "GmbH",
    "0108": "Genossenschaft",
    "0109": "Verein",
    "0110": "Stiftung",
    "0111": "Zweigniederlassung einer ausländischen Firma",
    "0151": "Zweigniederlassung",
    "0117": "Institut des öffentlichen Rechts",
}
SECTORS = {
    "gastro": "Gastronomie und Hotellerie",
    "bau": "Bau und Handwerk",
    "reinigung": "Reinigung und Hauswartung",
    "transport": "Transport und Logistik",
    "auto": "Autogewerbe",
    "beauty": "Kosmetik und Coiffeur",
    "it": "Informatik",
    "immo": "Immobilien",
    "holding": "Beteiligungen (Holding)",
    "beratung": "Beratung",
    "handel": "Handel",
    "andere": "übrige Branchen",
}


def _chf(v: float) -> str:
    return f"CHF {v:,.0f}".replace(",", "'")


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _count(n: int, one: str, many: str) -> str:
    return f"1 {one}" if n == 1 else f"{n} {many}"


def sentence(feature: str, value, label: str | None = None) -> str:
    """Ein Merkmal mit seinem Wert als verständlicher Satzteil."""
    if value is None or (isinstance(value, float | np.floating) and math.isnan(value)):
        if feature.startswith("addr_"):
            return "Keine Strassenadresse im Handelsregister"
        if feature.startswith("aud_"):
            return "Keine Revisionsstelle bekannt"
        if feature.startswith("co_"):
            return "Keine c/o-Adresse"
        if feature == "age_years":
            return "Gründung vor Datenbeginn"
        return f"{label or feature}: unbekannt"
    if not isinstance(value, int | float | np.number):
        s = str(value)
        if feature == "legal_form":
            return f"Rechtsform {LEGAL_FORMS.get(s.zfill(4), s)}"
        if feature == "canton":
            return f"Sitz im Kanton {s}"
        if feature == "sector":
            return f"Branche {SECTORS.get(s, s)}"
        if feature == "purpose_group":
            return f"Zweck ähnlich wie bei Firmen mit «{s}»"
        return f"{label or feature}: {s}"

    v = float(value)
    n = int(round(v))
    prefix, _, key = feature.partition("_")
    if prefix in _PERIOD and key in _EVENTS:
        one, many, none = _EVENTS[key]
        if n == 0:
            return _cap(f"{_PERIOD[prefix]} {none}")
        return f"{_count(n, one, many)} {_PERIOD[prefix]}"

    if feature == "no_address":
        return "Keine eigene Geschäftsadresse" if v >= 0.5 else "Eigene Geschäftsadresse"
    if feature == "opting_out":
        return "Ohne Revisionsstelle (Opting-out)" if v >= 0.5 else "Mit Revisionsstelle"
    if feature == "addr_bankrupt":
        if n == 0:
            return "An derselben Adresse bisher kein Konkurs"
        return f"An derselben Adresse gingen bereits {_count(n, 'Firma', 'Firmen')} in Konkurs"
    if feature == "addr_firms":
        return f"{_count(n, 'Firma', 'Firmen')} an derselben Adresse gemeldet"
    if feature == "seat_bankrupt":
        return f"{_count(n, 'Konkurs', 'Konkurse')} in der Sitzgemeinde"
    if feature == "seat_firms":
        return f"{_count(n, 'Firma', 'Firmen')} in der Sitzgemeinde"
    if feature == "seat_rate":
        return f"Konkursquote der Sitzgemeinde {v:.1%}"
    if feature == "share_persons_bankrupt":
        if v <= 0:
            return "Keine Person der Firma war bei einem früheren Firmenkonkurs dabei"
        return f"{v * 100:.0f} % der Personen waren schon bei einer Firma, die in Konkurs ging"
    if feature == "persons_bankrupt":
        if n == 0:
            return "Keine Person mit früherem Firmenkonkurs"
        return f"{_count(n, 'Person', 'Personen')} mit früherem Firmenkonkurs"
    if feature == "persons_731b":
        if n == 0:
            return "Keine Person mit früherer Zwangsauflösung einer Firma"
        return (
            f"{_count(n, 'Person war', 'Personen waren')} bei einer Firma, die wegen "
            "Organisationsmangel aufgelöst wurde"
        )
    if feature == "net_firms":
        if n == 0:
            return "Keine über Personen verbundenen Firmen"
        return f"Über die Personen mit {_count(n, 'anderen Firma', 'anderen Firmen')} verbunden"
    if feature.endswith("_purpose_shift"):
        if v < 0.05:
            return _cap(f"{_PERIOD[prefix]} Zweck unverändert")
        return f"Zweck {_PERIOD[prefix]} {'stark' if v > 0.5 else 'leicht'} geändert"
    if feature == "persons_active":
        if n <= 0:
            return "Keine aktive Person mehr eingetragen (seit Datenbeginn)"
        return f"{_count(n, 'aktive Person', 'aktive Personen')} eingetragen"
    if feature == "age_years":
        if v < 1:
            return "Vor weniger als einem Jahr gegründet"
        return f"Vor {v:.1f} Jahren gegründet".replace(".", ",")
    if feature == "peer_wave":
        if v >= 1.15:
            return f"In Branche und Kanton {v:.1f}-mal so viele Konkurse wie im Durchschnitt"
        if v <= 0.85:
            return "In Branche und Kanton weniger Konkurse als im Durchschnitt"
        return "Konkurse in Branche und Kanton im Durchschnitt"
    if feature in ("aud_rate", "co_rate", "aud_bankrupt", "co_bankrupt", "aud_firms", "co_firms"):
        who = "der Revisionsstelle" if feature.startswith("aud") else "des Domizilgebers"
        if feature.endswith("_rate"):
            return f"{v * 100:.0f} % der Kunden {who} gingen in Konkurs"
        if feature.endswith("_bankrupt"):
            return f"{_count(n, 'Kunde', 'Kunden')} {who} in Konkurs"
        return f"{_count(n, 'Kunde', 'Kunden')} {who} bekannt"
    if feature == "persons_known":
        return f"{_count(n, 'bekannte Person', 'bekannte Personen')} in der Firma"
    if feature == "max_mandates":
        if n <= 1:
            return "Keine Person mit weiteren Mandaten"
        return f"Eine Person ist bei {n} Firmen eingetragen"
    if feature == "log_capital":
        cap = math.expm1(v)
        note = {20_000: " (Mindestkapital GmbH)", 100_000: " (Mindestkapital AG)"}
        return f"Kapital {_chf(cap)}{note.get(int(round(cap)), '')}"
    if feature == "paid_ratio":
        return f"Kapital zu {v * 100:.0f} % einbezahlt"
    if feature == "known_years":
        if v < 1:
            return "Erst seit weniger als einem Jahr im Handelsamtsblatt"
        return f"Seit {v:.0f} Jahren im Handelsamtsblatt nachweisbar"
    if feature == "gap_prev_days":
        return f"{n:,} Tage seit der vorherigen Meldung".replace(",", "'")
    if feature == "q_since_event":
        if n == 0:
            return "Meldung im laufenden Quartal"
        return f"{_count(n, 'Quartal', 'Quartale')} seit der letzten Meldung"
    if feature.startswith("purpose_pc"):
        return "Inhalt der Zweckbeschreibung (Textmodell)"
    if feature == "purpose_len":
        return f"Zweckbeschreibung mit rund {n} Zeichen"
    return f"{label or feature}: {n if v == n else round(v, 2)}"
