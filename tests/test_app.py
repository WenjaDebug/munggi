from pathlib import Path

import pytest

from munggi.app.data import demo_data, search, watchlist

APP = Path(__file__).parents[1] / "src" / "munggi" / "app" / "streamlit_app.py"


def test_demo_search_and_watchlist():
    b = demo_data(n=300)
    assert set(b.scores["rating"]) <= set("ABCDEFG")
    uid = b.scores["uid"].iloc[5]
    assert search(b.scores, uid.replace(".", "").replace("-", ""))["uid"].iloc[0] == uid
    assert len(search(b.scores, "beispiel")) > 0
    t = watchlist(b, [uid, "Gibt es nicht AG", ""])
    assert len(t) == 2 and (t["Firma"] == "nicht gefunden").sum() == 1
    assert t.loc[t["UID"] == uid, "Klasse"].iloc[0] == b.scores["rating"].iloc[5]


def test_app_renders_in_demo_mode(monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("MUNGGI_DEMO", "1")
    at = testing.AppTest.from_file(str(APP), default_timeout=60).run()
    assert not at.exception
    at.text_input[0].input("Alpen").run()
    assert not at.exception
    assert any("Warum diese Einstufung" in m.value for m in at.markdown)


def test_sole_proprietorships_are_never_shown_individually():
    from munggi.app.data import HIDDEN_NOTE, listed

    b = demo_data(n=50)
    uid, name = b.scores.loc[0, ["uid", "company_name"]]
    b.scores.loc[0, "legal_form"] = "0101"
    assert search(b.scores, uid).empty and search(b.scores, name).empty
    assert uid not in set(listed(b.scores)["uid"]) and len(listed(b.scores)) == 49
    t = watchlist(b, [uid])
    assert t.loc[0, "Firma"] == HIDDEN_NOTE and "Klasse" not in t


def test_portfolio_expected_loss_and_timeline(tmp_path):
    import pandas as pd

    from munggi.app.data import parse_entries, timeline
    from munggi.features.timeline import SHAB_URL, read_timeline, write_timeline

    b = demo_data(n=50)
    uid = b.scores["uid"].iloc[3]
    entries, amounts = parse_entries([f"{uid}; 10'000", "", "Muster AG"])
    assert entries == [uid, "Muster AG"] and amounts == {uid: 10000.0}
    t = watchlist(b, entries, amounts, loss_otherwise=1.0)
    row = t[t["UID"] == uid].iloc[0]
    assert abs(row["Erwarteter Verlust CHF"] - 10000 * b.scores["p_12m"].iloc[3]) < 1e-6
    assert len(timeline(b, uid)) >= 2

    interim = tmp_path / "interim"
    interim.mkdir()
    pd.DataFrame(
        {
            "id": ["a1", "a2"],
            "uid": ["CHE-1", "CHE-2"],
            "pub_date": pd.to_datetime(["2025-01-05", "2025-02-01"]),
            "sub_rubric": ["HR02", "HR03"],
            "chg_seat_changed": [True, False],
            "chg_purpose_changed": [True, False],
        }
    ).to_parquet(interim / "publications_HR.parquet")
    pd.DataFrame(
        {
            "id": ["k1"],
            "uid": ["CHE-1"],
            "pub_date": pd.to_datetime(["2025-06-01"]),
            "sub_rubric": ["KK03"],
        }
    ).to_parquet(interim / "publications_KK.parquet")
    assert write_timeline(interim, tmp_path / "timeline.parquet") == 3
    one = read_timeline(tmp_path / "timeline.parquet", "CHE-1")
    assert one["kind"].tolist() == ["Einstellung des Konkursverfahrens", "Mutation"]
    assert one["detail"].iloc[1] == "Sitz, Zweck" and SHAB_URL.startswith("https://www.shab.ch")


def test_firm_pdf():
    pytest.importorskip("reportlab")
    from munggi.app.data import timeline
    from munggi.app.pdf import firm_pdf

    b = demo_data(n=30)
    r = b.scores.iloc[0]
    pdf = firm_pdf(r, timeline(b, r["uid"]), b.as_of)
    assert pdf[:5] == b"%PDF-" and len(pdf) > 2000


def test_barometer_from_files_and_public_mode(tmp_path, monkeypatch):
    import pandas as pd

    from munggi.app import barometer as baro
    from munggi.models.report import latest_barometer

    b = demo_data(n=300)
    bm = baro.from_scores(b.scores, min_firms=1)
    assert bm.firms == 300 and 0 < bm.mean_risk < 1
    assert "Aktiengesellschaft" in set(baro.labelled(bm, "legal_form")["Gruppe"])
    assert baro.load(tmp_path) is None
    latest_barometer(b.scores, tmp_path)  # Gruppen unter 200 Firmen fallen weg
    pd.DataFrame(
        {"canton": ["ZH"], "firms": [300], "mean_p_12m": [0.02], "share_top5": [0.05]}
    ).to_csv(tmp_path / "barometer_today_canton.csv", index=False)
    baro.demo_trend().to_csv(tmp_path / "barometer_trend.csv", index=False)
    loaded = baro.load(tmp_path)
    assert loaded.firms == 300 and abs(loaded.mean_risk - 0.02) < 1e-9 and len(loaded.trend) == 14

    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("MUNGGI_PUBLIC", "1")
    monkeypatch.setenv("MUNGGI_BAROMETER_DIR", str(tmp_path))
    at = testing.AppTest.from_file(str(APP), default_timeout=60).run()
    assert not at.exception
    html = " ".join(m.value for m in at.markdown)
    assert all(f'id="{a}"' in html for a in ("firma", "portfolio", "barometer"))
    assert "Echte Durchschnittswerte" in html and "mg-hero" in html
    assert any("Warum diese Einstufung" in m.value for m in at.markdown)  # Beispiel vorgeladen


def test_public_app_with_published_files(monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    public = APP.parents[3] / "public"
    monkeypatch.setenv("MUNGGI_PUBLIC", "1")
    monkeypatch.setenv("MUNGGI_BAROMETER_DIR", str(public))
    at = testing.AppTest.from_file(str(APP), default_timeout=60).run()
    assert not at.exception
    if (public / "metrics.json").exists():
        assert any('id="methode"' in m.value for m in at.markdown)
        assert any("Konkurse im riskantesten Zehntel" in m.label for m in at.metric)
