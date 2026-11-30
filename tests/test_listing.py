from datetime import date

from munggi.ingest.listing import meta_to_row, month_windows


def test_month_windows_cover_range_without_gaps():
    w = month_windows(date(2024, 1, 15), date(2024, 3, 10))
    assert w == [
        (date(2024, 1, 15), date(2024, 1, 31)),
        (date(2024, 2, 1), date(2024, 2, 29)),
        (date(2024, 3, 1), date(2024, 3, 10)),
    ]


def test_meta_to_row():
    item = {
        "meta": {
            "id": "abc",
            "rubric": "KK",
            "subRubric": "KK01",
            "publicationDate": "2026-11-26T00:00:00.000Z",
            "language": "de",
            "cantons": ["BS"],
            "title": {"de": "Vorläufige Konkursanzeige Muster GmbH", "fr": "Avis"},
            "registrationOffice": {"displayName": "Konkursamt Basel-Stadt"},
            "publicationNumber": "KK01-0000073915",
        }
    }
    row = meta_to_row(item)
    assert row["pub_date"] == "2026-11-26"
    assert row["cantons"] == "BS"
    assert row["title_de"].startswith("Vorläufige")
    assert row["office"] == "Konkursamt Basel-Stadt"
