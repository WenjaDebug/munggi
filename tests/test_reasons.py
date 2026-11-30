import numpy as np

from munggi.models.reasons import sentence


def test_event_counts_read_like_sentences():
    expected = "In den letzten 24 Monaten keine neuen Personen eingetragen"
    assert sentence("r8_persons_in", 0) == expected
    assert sentence("r4_seat", 1) == "1 Sitzverlegung in den letzten 12 Monaten"
    assert sentence("r4_seat", 3.0) == "3 Sitzverlegungen in den letzten 12 Monaten"
    assert sentence("r4_sb_threat", np.int8(2)) == "2 Konkursandrohungen in den letzten 12 Monaten"
    assert sentence("r1_persons_out", 0) == "Im letzten Quartal keine Personen ausgetreten"


def test_firm_facts():
    assert sentence("log_capital", np.log1p(20_000)) == "Kapital CHF 20'000 (Mindestkapital GmbH)"
    assert sentence("no_address", 1.0) == "Keine eigene Geschäftsadresse"
    assert sentence("addr_bankrupt", 6) == "An derselben Adresse gingen bereits 6 Firmen in Konkurs"
    assert sentence("share_persons_bankrupt", 0.5).startswith("50 % der Personen")
    assert sentence("legal_form", "107") == "Rechtsform GmbH"
    assert sentence("sector", "bau") == "Branche Bau und Handwerk"
    assert sentence("known_years", 0.4) == "Erst seit weniger als einem Jahr im Handelsamtsblatt"
    assert sentence("seat_rate", float("nan"), "Konkursquote") == "Konkursquote: unbekannt"
    assert sentence("something_new", 2.5, "Neues Merkmal") == "Neues Merkmal: 2.5"


def test_purpose_reasons():
    assert sentence("purpose_group", "restaurant, gastronomie, bar") == (
        "Zweck ähnlich wie bei Firmen mit «restaurant, gastronomie, bar»"
    )
    assert sentence("purpose_pc3", 0.12) == "Inhalt der Zweckbeschreibung (Textmodell)"


def test_missing_address_reads_naturally():
    assert sentence("addr_bankrupt", float("nan")) == "Keine Strassenadresse im Handelsregister"
    assert sentence("seat_rate", np.float32("nan"), "Konkursquote") == "Konkursquote: unbekannt"
