from pathlib import Path

from munggi.parse.xml_parser import parse_publication

FIX = Path(__file__).parent / "fixtures"


def test_hr02_core_fields():
    rec = parse_publication((FIX / "hr02_bankruptcy_dismissal.xml").read_text("utf-8"))
    assert rec["id"] == "00000000-0000-4000-8000-000000000001"
    assert rec["rubric"] == "HR"
    assert rec["sub_rubric"] == "HR02"
    assert rec["pub_date"] == "2026-11-26"
    assert rec["canton"] == "NE"
    assert rec["uid"] == "CHE-000.000.287"
    assert rec["legal_form"] == "0107"
    assert rec["zip"] == "2300"
    assert rec["house_number"] == "1" and rec["no_address"] is False
    assert rec["last_fosc_date"] == "2026-09-10"
    assert rec["capital_nominal"] == 20000.0
    assert rec["capital_nominal_before"] == 20000.0
    assert rec["opting_out"] is False
    assert rec["purpose"].startswith("fourniture de services")
    assert "faillite" in rec["publication_text"]


def test_hr02_change_flags():
    rec = parse_publication((FIX / "hr02_bankruptcy_dismissal.xml").read_text("utf-8"))
    assert rec["tx_type"] == "update"
    assert rec["chg_status_changed_bankruptcy_dismissal"] is True
    assert rec["chg_status_changed_bankruptcy_dissolution"] is False
    assert rec["chg_status_changed_liquidation_dissolution_or731b"] is False
    assert rec["chg_seat_changed"] is False
    assert rec["chg_capital_changed_nominal"] is False


def test_uid_fallback_from_text():
    xml = (
        "<p><meta><id>x</id><rubric>KK</rubric></meta>"
        "<content><publicationText>Konkurs über die Muster AG, CHE-000.456.789</publicationText>"
        "</content></p>"
    )
    rec = parse_publication(xml)
    assert rec["uid"] == "CHE-000.456.789"
    assert rec["tx_type"] is None


def test_missing_fields_are_none():
    rec = parse_publication("<p><meta><id>y</id></meta></p>")
    assert rec["id"] == "y"
    assert rec["company_name"] is None
    assert rec["capital_nominal"] is None
