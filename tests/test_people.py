"""Personen-Schlüssel und Konkurs-Erfahrung ohne Blick in die Zukunft."""

from __future__ import annotations

import pandas as pd

from munggi.features.people import bankruptcy_exposure, person_keys

DE = (
    "Muster GmbH, in Bern, CHE-000.222.333, Gesellschaft mit beschränkter Haftung (SHAB Nr. 1 "
    "vom 03.01.2023, Publ. 1005). Ausgeschiedene Personen und erloschene Unterschriften: "
    "Meier, Hans, von Thun, in Bern, Geschäftsführer, mit Einzelunterschrift. Eingetragene "
    "Personen neu oder mutierend: Beta AG (CHE-000.888.777), in Zug, Gesellschafterin; "
    "Gamma S.à r.l. (B 00001), in Luxembourg (LU), Gesellschafterin; Keller, Anna Maria, "
    "deutsche Staatsangehörige, in Basel, Geschäftsführerin, mit Einzelunterschrift "
    "[bisher: in Zürich]."
)
FR = (
    "Delta SA, à Monthey, CHE-000.000.602, succursale (FOSC du 30.05.2023, Publ. 1). Siège "
    "principal à: Obergerlafingen. Personne(s) et signature(s) radiée(s): Meier, Hans, von Thun, "
    "à Monthey, directeur, avec procuration individuelle."
)


def test_person_keys_natural_persons_only():
    keys = person_keys(DE)
    assert len(keys) == 2  # Meier und Keller, keine Firmen
    assert person_keys(FR)[0] == keys[0]  # gleiche Person, anderer Wohnort, andere Sprache
    assert all(len(k) == 16 and "meier" not in k for k in keys)
    assert person_keys(None) == [] and person_keys("Keine Personen hier.") == []


def test_exposure_only_from_other_firms_and_after_bankruptcy():
    t = pd.Timestamp
    links = pd.DataFrame(
        {
            "c": [0, 1, 2, 3],
            "pub_date": [t("2023-01-10"), t("2023-03-01"), t("2024-06-01"), t("2023-01-05")],
            "person": ["p", "p", "q", "p"],
        }
    )
    # Firma 0 geht im Juni 2023 in Konkurs; Firma 3 erst 2025 (bei p bekannt seit 2023)
    bankrupt = pd.Series({0: t("2023-06-15"), 3: t("2025-01-20")})
    exp = bankruptcy_exposure(links, bankrupt).set_index(["c", "person"])["exposed_from"]
    assert exp[(1, "p")] == t("2023-06-15")  # ab dem Konkurs der anderen Firma, nicht früher
    assert exp[(0, "p")] == t("2025-01-20")  # eigene Firma zählt nicht, erst Firma 3
    assert exp[(3, "p")] == t("2023-06-15")
    assert pd.isna(exp[(2, "q")])
