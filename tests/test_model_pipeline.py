"""Panel-Logik und Modell-Pipeline auf synthetischen Daten."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from munggi.features.panel import BANKRUPT_FLAG, EVENT_FLAGS, build_panel, load_events

FLAGS = [BANKRUPT_FLAG, *EVENT_FLAGS.values()]


def _hr_row(uid: str, date: str, **flags) -> dict:
    row = {
        "id": f"{uid}-{date}-{len(flags)}",
        "uid": uid,
        "pub_date": pd.Timestamp(date),
        "company_name": f"Firma {uid}",
        "seat": "Bern",
        "legal_form": "0106",
        "canton": "BE",
        "capital_nominal": 20000.0,
        "capital_paid": 20000.0,
        "opting_out": True,
        "purpose": "Handel mit Waren aller Art",
    }
    row.update({f: False for f in FLAGS})
    row.update(flags)
    return row


def _write(tmp_path, hr: list[dict], kk: list[dict] | None = None, sb: list[dict] | None = None):
    interim = tmp_path / "interim"
    interim.mkdir()
    pd.DataFrame(hr).to_parquet(interim / "publications_HR.parquet", index=False)
    empty = {
        "uid": pd.Series(dtype=str),
        "pub_date": pd.Series(dtype="datetime64[ns]"),
        "sub_rubric": pd.Series(dtype=str),
    }
    for name, rows in (("KK", kk), ("SB", sb)):
        df = pd.DataFrame(rows) if rows else pd.DataFrame(empty)
        df.to_parquet(interim / f"publications_{name}.parquet", index=False)
    return interim


def test_labels_and_no_future_leakage(tmp_path):
    hr = [
        _hr_row("CHE-A", "2023-02-10", chg_address_changed=True),
        _hr_row("CHE-A", "2023-08-01", chg_seat_changed=True),
        _hr_row("CHE-A", "2023-12-15", **{BANKRUPT_FLAG: True}),
        _hr_row("CHE-B", "2023-01-20"),
        _hr_row("CHE-B", "2025-06-30", chg_name_changed=True),
    ]
    sb = [{"uid": "CHE-A", "pub_date": pd.Timestamp("2023-07-10"), "sub_rubric": "SB02"}]
    panel = build_panel(load_events(_write(tmp_path, hr, sb=sb)))

    a = panel[panel["uid"] == "CHE-A"].set_index("k")
    # Konkurs im 4. Quartal 2023 (k=3): Schnappschüsse k=0..2, alle positiv, keiner danach
    assert list(a.index) == [0, 1, 2]
    assert a["y"].tolist() == [1, 1, 1]
    # Merkmale nur aus der Vergangenheit: Sitzwechsel (Aug.) erst ab k=2 sichtbar
    assert a.loc[1, "r4_seat"] == 0 and a.loc[2, "r4_seat"] == 1
    assert a.loc[1, "r4_sb_pay"] == 0 and a.loc[2, "r4_sb_pay"] == 1

    b = panel[panel["uid"] == "CHE-B"].set_index("k")
    assert b["y"].sum() == 0
    assert b.loc[b.index.max(), "is_latest"]
    # Ein Jahr vor Datenende ist das Label noch nicht vollständig beobachtet
    assert not b.loc[b.index.max(), "label_known"]


def _synthetic(tmp_path, n_firms: int = 1500, seed: int = 1):
    rng = np.random.default_rng(seed)
    months = pd.date_range("2023-01-01", "2026-11-01", freq="MS")
    hr, sb, kk = [], [], []
    for i in range(n_firms):
        uid = f"CHE-{i:06d}"
        risky = rng.random() < 0.15
        start = int(rng.integers(0, 24))
        end = len(months)
        if risky and rng.random() < 0.6:
            end = int(rng.integers(start + 6, len(months))) if start + 6 < len(months) else end
        for m in range(start, end):
            p_ev = 0.25 if risky else 0.06
            if rng.random() < p_ev:
                hr.append(
                    _hr_row(
                        uid,
                        str(months[m].date() + pd.Timedelta(days=5)),
                        chg_address_changed=bool(risky and rng.random() < 0.5),
                        chg_purpose_changed=bool(rng.random() < 0.1),
                    )
                )
            if risky and rng.random() < 0.15:
                sb.append(
                    {"uid": uid, "pub_date": months[m] + pd.Timedelta(days=9), "sub_rubric": "SB02"}
                )
        if end < len(months):
            hr.append(
                _hr_row(
                    uid, str(months[end].date() + pd.Timedelta(days=12)), **{BANKRUPT_FLAG: True}
                )
            )
            if i % 2 == 0:  # jeder zweite Konkurs wird mangels Aktiven eingestellt
                day = months[end] + pd.Timedelta(days=50)
                kk.append({"uid": uid, "pub_date": day, "sub_rubric": "KK03"})
        elif not any(r["uid"] == uid for r in hr[-3:]):
            hr.append(_hr_row(uid, str(months[start].date() + pd.Timedelta(days=3))))
    return _write(tmp_path, hr, kk=kk, sb=sb)


@pytest.mark.filterwarnings("ignore")
def test_training_pipeline_end_to_end(tmp_path):
    pytest.importorskip("lightgbm")
    from munggi.models.train import TrainConfig, fit_final, score_latest, train_and_evaluate

    panel = build_panel(load_events(_synthetic(tmp_path)))
    cfg = TrainConfig(neg_frac=0.5)
    cfg.lgb_params.update(num_leaves=7, min_child_samples=20)
    res = train_and_evaluate(panel, tmp_path / "models", cfg)
    assert res["test_lightgbm"]["roc_auc"] > 0.7
    assert (tmp_path / "models" / "evaluation.png").exists()

    booster = fit_final(panel, tmp_path / "models", res["best_iteration"], cfg)
    scores = score_latest(panel, booster, cfg.neg_frac)
    assert len(scores) == panel["is_latest"].sum()
    assert scores["p_12m"].between(0, 1).all()
    assert scores["reasons"].str.len().gt(0).all()


def test_persons_with_bankruptcy_experience(tmp_path):
    def txt(firm: str) -> str:
        return (
            f"{firm} GmbH, in Bern, CHE-1 (SHAB vom 01.01.2022, Publ. 1). Eingetragene Personen "
            "neu oder mutierend: Meier, Hans, von Thun, in Bern, Geschäftsführer."
        )

    hr = [
        _hr_row("CHE-A", "2023-02-10", publication_text=txt("A")),
        _hr_row("CHE-A", "2023-08-20", **{BANKRUPT_FLAG: True}, publication_text="Konkurs."),
        _hr_row("CHE-B", "2023-03-15", publication_text=txt("B")),
        _hr_row("CHE-B", "2024-05-01", publication_text="Adresse neu."),
    ]
    panel = build_panel(load_events(_write(tmp_path, hr)))
    b = panel[panel["uid"] == "CHE-B"].set_index("k")
    assert b.loc[0, "persons_known"] == 1
    # A geht im 3. Quartal 2023 (k=2) in Konkurs: bei B erst ab dann sichtbar
    assert b.loc[1, "persons_bankrupt"] == 0 and b.loc[2, "persons_bankrupt"] == 1
    assert b.loc[2, "share_persons_bankrupt"] == 1
    a = panel[panel["uid"] == "CHE-A"]
    assert a["persons_bankrupt"].sum() == 0  # eigener Konkurs zählt nicht


def test_address_and_enforcement_signals(tmp_path):
    addr = {"street": "Bahnhofstrasse", "zip": "8000"}
    hr = [
        _hr_row("CHE-X", "2023-02-01", **addr),
        _hr_row("CHE-Y", "2023-03-01", **addr),
        _hr_row("CHE-Y", "2024-09-01", street="Seeweg", zip="6000"),
    ]
    # X: vorläufige Konkursanzeige (KK01) im Mai 2023 zählt als Konkurs
    kk = [{"uid": "CHE-X", "pub_date": pd.Timestamp("2023-05-10"), "sub_rubric": "KK01"}]
    sb = [{"uid": "CHE-Y", "pub_date": pd.Timestamp("2024-02-10"), "sub_rubric": "SB07"}]
    panel = build_panel(load_events(_write(tmp_path, hr, kk=kk, sb=sb)))
    x = panel[panel["uid"] == "CHE-X"].set_index("k")
    assert list(x.index) == [0] and x.loc[0, "y"] == 1
    y = panel[panel["uid"] == "CHE-Y"].set_index("k")
    assert y.loc[0, "addr_firms"] == 2 and y.loc[0, "addr_bankrupt"] == 0
    assert y.loc[1, "addr_bankrupt"] == 1  # erst ab dem Konkursquartal von X
    assert y.loc[6, "addr_firms"] == 1 and y.loc[6, "addr_bankrupt"] == 0  # neue Adresse
    assert y.loc[4, "r4_sb_threat"] == 1 and y.loc[3, "r4_sb_threat"] == 0


@pytest.mark.filterwarnings("ignore")
def test_full_evaluation_report(tmp_path):
    pytest.importorskip("lightgbm")
    from munggi.models.report import full_evaluation, latest_barometer, summary_lines
    from munggi.models.train import TrainConfig, fit_final, score_latest

    panel = build_panel(load_events(_synthetic(tmp_path, n_firms=800)))
    cfg = TrainConfig(neg_frac=0.5)
    cfg.lgb_params.update(num_leaves=7, min_child_samples=20)
    out = full_evaluation(panel, tmp_path / "models", cfg)
    res = out["result"]
    assert len(res["search"]) >= 2 and 0 <= res["backtest"]["roc_auc"] <= 1
    assert res["test_lightgbm"]["roc_auc"] > 0.6
    assert {r["without"] for r in res["ablation"]} >= {"Betreibungen (SB)", "Meldungstexte"}
    assert res["economics"]["rows"][0]["caught"] >= 0
    assert res["test_active"]["n"] > 0 and res["dissolving"]["share_of_rows"] >= 0
    assert (tmp_path / "models" / "ablation.png").exists()
    assert len(summary_lines(res)) > 3
    v = res["validation"]
    assert abs(v["discrimination"]["gini"] - (2 * res["test_lightgbm"]["roc_auc"] - 1)) < 1e-9
    assert 0 <= v["discrimination"]["ks"] <= 1 and v["calibration"]
    assert {r["light"] for r in v["calibration"]} <= {"grün", "gelb", "rot"}
    assert "Validierung wie bei einem Bank-Rating" in (tmp_path / "models/REPORT.md").read_text()
    booster = fit_final(panel, tmp_path / "models", res["best_iteration"], out["config"])
    assert [h["months"] for h in res["horizons"]] == [3, 6]
    short = {
        h["months"]: fit_final(
            panel, tmp_path / "models", h["best_iteration"], out["config"], f"y_{h['months']}m"
        )
        for h in res["horizons"]
    }
    scores = score_latest(panel, booster, 0.5, short_boosters=short)
    assert set(scores["rating"]) <= set("ABCDEFG") and "calibration_shift" in scores.attrs
    # kürzerer Horizont ist nie riskanter als der längere
    assert (scores["p_3m"] <= scores["p_6m"] + 1e-12).all()
    assert (scores["p_6m"] <= scores["p_12m"] + 1e-12).all()
    assert "Wie bald?" in (tmp_path / "models" / "REPORT.md").read_text()
    assert scores["reasons"].str.len().gt(0).all()
    latest_barometer(scores, tmp_path / "models")
    assert (tmp_path / "models" / "rating.png").exists()


def test_open_label_windows_are_excluded(tmp_path):
    hr = [
        _hr_row("CHE-A", "2023-01-10"),
        _hr_row("CHE-A", "2026-03-01", **{BANKRUPT_FLAG: True}),
        _hr_row("CHE-B", "2023-01-10"),
        _hr_row("CHE-B", "2026-06-30"),
    ]
    panel = build_panel(load_events(_write(tmp_path, hr)))
    # Datenende 30.6.2026: Fenster ab Q3 2025 sind offen, auch wenn A dort positiv ist
    late = panel[panel["snapshot"] > pd.Timestamp("2025-06-30")]
    assert not late["label_known"].any()


def test_impossible_reference_year_is_ignored(tmp_path):
    hr = [
        _hr_row(
            "CHE-A", "2023-03-01", publication_text="A AG (SHAB Nr. 1 vom 06.02.0023, Publ. 1)."
        ),
        _hr_row(
            "CHE-A", "2023-09-01", publication_text="A AG (SHAB Nr. 2 vom 01.03.2023, Publ. 2)."
        ),
    ]
    events = load_events(_write(tmp_path, hr))
    assert events.hr["prev_pub_date"].isna().sum() == 1
    assert events.hr["gap_prev_days"].max() == 184


def test_new_signals_network_location_capital(tmp_path):
    def txt(firm: str, section: str = "Eingetragene Personen neu oder mutierend") -> str:
        return (
            f"{firm} GmbH, in Bern, CHE-1 (SHAB vom 01.01.2022, Publ. 1). {section}: "
            "Meier, Hans, von Thun, in Bern, Geschäftsführer."
        )

    base = {"street": "Hauptstrasse", "zip": "3000", "seat": "Bern"}
    hr = [
        # A: aufgelöst nach Art. 731b, Meier war vorher dabei
        _hr_row("CHE-A", "2023-02-01", house_number="1", publication_text=txt("A"), **base),
        _hr_row(
            "CHE-A",
            "2023-05-01",
            house_number="1",
            chg_status_changed_liquidation_dissolution_or731b=True,
            **base,
        ),
        # B: gleiche Strasse, andere Hausnummer; Meier tritt ein, später aus; Kapitalschnitt
        _hr_row("CHE-B", "2023-03-01", house_number="7", publication_text=txt("B"), **base),
        _hr_row(
            "CHE-B",
            "2023-11-01",
            house_number="7",
            capital_nominal=10000.0,
            capital_nominal_before=20000.0,
            publication_text=txt("B", "Ausgeschiedene Personen und erloschene Unterschriften"),
            **base,
        ),
        _hr_row("CHE-C", "2023-01-15", house_number="1", **base),
    ]
    kk = [{"uid": "CHE-C", "pub_date": pd.Timestamp("2023-08-10"), "sub_rubric": "KK01"}]
    panel = build_panel(load_events(_write(tmp_path, hr, kk=kk)))
    b = panel[panel["uid"] == "CHE-B"].set_index("k")
    # Hausnummer trennt die Adressen: B (Nr. 7) ist allein, der Konkurs von C (Nr. 1) zählt nicht
    assert b.loc[3, "addr_firms"] == 1 and b.loc[3, "addr_bankrupt"] == 0
    # gleiche Gemeinde: C zählt ab Q3 2023 zur Sitzgemeinde
    assert b.loc[1, "seat_bankrupt"] == 0 and b.loc[2, "seat_bankrupt"] == 1
    assert b.loc[2, "seat_rate"] == pytest.approx(1 / 3)
    # Meier war bei A (731b ab Q2 2023): bei B ab Q2 sichtbar; Mandate beim Eintritt in B: 2
    assert b.loc[0, "persons_731b"] == 0 and b.loc[1, "persons_731b"] == 1
    assert b.loc[0, "max_mandates"] == 2
    # Kapitalherabsetzung und Austritt im 4. Quartal
    assert b.loc[3, "r4_cap_down"] == 1 and b.loc[2, "r4_cap_down"] == 0
    assert b.loc[3, "r4_people_out"] == 1
    # Netzwerk: B ist über Meier mit A verbunden; A wird in Q2 aufgelöst
    assert b.loc[0, "net_firms"] == 1
    assert b.loc[0, "r4_net_dissolved"] == 0 and b.loc[1, "r4_net_dissolved"] == 1
    assert b.loc[3, "r4_net_bankrupt"] == 0  # C ist nicht über Personen verbunden


def test_rating_scale_and_calibration_shift():
    from munggi.models.scoring import apply_shift, rating, rating_table, shift_to_rate

    p = np.array([0.001, 0.007, 0.015, 0.03, 0.06, 0.12, 0.5])
    assert "".join(rating(p)) == "ABCDEFG"
    shift = shift_to_rate(p, 0.2)
    assert apply_shift(p, shift).mean() == pytest.approx(0.2, abs=1e-6)
    assert (np.diff(apply_shift(p, shift)) > 0).all()  # Reihenfolge bleibt erhalten
    rt = rating_table(np.array([0, 0, 0, 0, 1, 1, 1]), p)
    assert list(rt["rating"]) == list("ABCDEFG") and rt["share_firms"].sum() == pytest.approx(1)


def test_purpose_embedding_feeds_panel(tmp_path):
    pytest.importorskip("sklearn")
    from munggi.features.purpose import N_COMPONENTS, build_purpose_table

    words = {
        "gastro": ["Betrieb eines Restaurants", "Exploitation d'un restaurant", "Bar und Café"],
        "bau": ["Ausführung von Bauarbeiten", "Gipser- und Malerarbeiten", "travaux de maçonnerie"],
        "it": ["Entwicklung von Software", "Informatikdienstleistungen", "sviluppo di software"],
    }
    hr = []
    for i in range(300):
        group = list(words)[i % 3]
        purpose = f"{words[group][i % 3]} Nr. {i % 7} sowie verwandte Tätigkeiten"
        hr.append(_hr_row(f"CHE-{i:04d}", "2023-02-01", purpose=purpose))
        hr.append(_hr_row(f"CHE-{i:04d}", "2024-02-01", purpose=purpose))
    interim = _write(tmp_path, hr)
    table = build_purpose_table(interim / "publications_HR.parquet", interim, backend="tfidf")
    assert table["purpose_key"].is_unique and table["purpose_group"].nunique() > 1
    panel = build_panel(load_events(interim))
    assert panel["purpose_group"].notna().all() and str(panel["purpose_group"].dtype) == "category"
    assert all(f"purpose_pc{i}" in panel for i in range(N_COMPONENTS))


def test_deleted_firms_leave_the_panel(tmp_path):
    hr = [
        _hr_row("CHE-A", "2023-01-10", sub_rubric="HR02"),
        _hr_row("CHE-A", "2024-05-02", sub_rubric="HR03"),  # ordentlich gelöscht
        _hr_row("CHE-B", "2023-01-10", sub_rubric="HR02"),
        _hr_row("CHE-B", "2024-05-02", sub_rubric="HR03"),
        _hr_row("CHE-B", "2024-09-01", sub_rubric="HR02"),  # wieder eingetragen
        _hr_row("CHE-C", "2023-01-10", sub_rubric="HR01"),
        _hr_row("CHE-C", "2026-06-30", sub_rubric="HR02"),
    ]
    panel = build_panel(load_events(_write(tmp_path, hr)))
    a = panel[panel["uid"] == "CHE-A"]
    # A wird bis zum Quartal vor der Löschung bewertet, nie als Konkurs und heute nicht mehr
    assert a["snapshot"].max() == pd.Timestamp("2024-03-31")
    assert a["y"].sum() == 0 and not a["is_latest"].any()
    assert panel.loc[panel["uid"] == "CHE-B", "is_latest"].any()
    assert panel.loc[panel["uid"] == "CHE-C", "is_latest"].any()


def test_founding_mantle_services_and_peer_wave(tmp_path):
    def txt(firm: str, extra: str = "") -> str:
        return (
            f"{firm} GmbH, in Bern, CHE-1 (SHAB vom 01.01.2022, Publ. 1). {extra}"
            "Eingetragene Personen neu oder mutierend: Meier, Hans, von Thun, in Bern, "
            "Geschäftsführer; Revisio AG (CHE-000.999.999), in Bern, Revisionsstelle."
        )

    out = "Ausgeschiedene Personen und erloschene Unterschriften: Meier, Hans, von Thun, in Bern."
    hr = [
        # A: Kundin derselben Revisionsstelle, geht in Konkurs
        _hr_row("CHE-A", "2023-01-10", sub_rubric="HR02", publication_text=txt("A")),
        _hr_row("CHE-A", "2023-08-10", sub_rubric="HR02", **{BANKRUPT_FLAG: True}),
        # B: neu gegründet, gleiche Revisionsstelle, c/o-Adresse; später Mantel-Muster
        _hr_row(
            "CHE-B",
            "2023-02-01",
            sub_rubric="HR01",
            publication_text=txt("B", "Domizil neu: c/o Treuhand Muster AG, Gasse 1, 3000 Bern. "),
        ),
        _hr_row(
            "CHE-B",
            "2024-02-01",
            sub_rubric="HR02",
            chg_name_changed=True,
            chg_purpose_changed=True,
            publication_text=txt("B"),
        ),
        _hr_row("CHE-B", "2024-08-01", sub_rubric="HR02", publication_text=f"B GmbH. {out}"),
        _hr_row("CHE-B", "2026-06-30", sub_rubric="HR02"),
    ]
    panel = build_panel(load_events(_write(tmp_path, hr)))
    b = panel[panel["uid"] == "CHE-B"].set_index("snapshot")
    assert b.loc["2023-12-31", "age_years"] == pytest.approx(0.91, abs=0.02)
    # Revisionsstelle: 2 Kunden, ab Q3 2023 einer davon in Konkurs
    assert b.loc["2023-03-31", "aud_bankrupt"] == 0 and b.loc["2023-09-30", "aud_rate"] == 0.5
    assert b.loc["2023-03-31", "co_firms"] == 1
    assert b.loc["2024-03-31", "r4_mantle"] == 1 and b.loc["2023-12-31", "r4_mantle"] == 0
    # Meier: aktiv ab Eintritt, nach dem Austritt niemand mehr
    assert b.loc["2024-06-30", "persons_active"] == 1 and b.loc["2024-09-30", "persons_active"] == 0
    assert b["peer_wave"].notna().all() and (b["peer_wave"] > 0).all()
    # A hat keine Neueintragung in den Daten: Alter unbekannt
    assert panel.loc[panel["uid"] == "CHE-A", "age_years"].isna().all()


@pytest.mark.filterwarnings("ignore")
def test_loss_model_no_assets(tmp_path):
    pytest.importorskip("lightgbm")
    from munggi.models.loss import evaluate, fit_final_loss, loss_rate
    from munggi.models.train import TrainConfig, fit_final, score_latest

    panel = build_panel(load_events(_synthetic(tmp_path)))
    pos = panel[panel["y"] == 1]
    assert 0.3 < pos.loc[pos["noassets_known"], "y_noassets"].mean() < 0.7
    assert (panel.loc[panel["y"] == 0, "y_noassets"] == 0).all()
    cfg = TrainConfig(neg_frac=0.5)
    cfg.lgb_params.update(num_leaves=7, min_child_samples=20)
    res = evaluate(panel, cfg)
    assert 0 <= res["roc_auc"] <= 1 and len(res["terciles"]) == 3
    loss = fit_final_loss(panel, tmp_path, res["best_iteration"], cfg)
    assert (tmp_path / "model_final_noassets.txt").exists()
    booster = fit_final(panel, tmp_path, 30, cfg)
    scores = score_latest(panel, booster, cfg.neg_frac, loss_booster=loss)
    assert scores["p_noassets"].between(0, 1).all()
    assert loss_rate(1.0) == 1.0 and abs(loss_rate(0.0, 0.8) - 0.8) < 1e-12


def test_panel_min_snapshot_keeps_history(tmp_path):
    # Spätere Quartale dürfen sich nicht ändern, wenn frühe Zeilen weggelassen werden.
    events = load_events(_synthetic(tmp_path, n_firms=300))
    full = build_panel(events)
    cut = build_panel(events, min_snapshot="2023-09-01")
    assert cut["snapshot"].min() >= pd.Timestamp("2023-09-01")
    ref = full[full["snapshot"] >= cut["snapshot"].min()]
    key = ["uid", "snapshot"]
    ref = ref.sort_values(key).reset_index(drop=True)
    cut = cut.sort_values(key).reset_index(drop=True)
    for col in ("r8_ev", "q_since_event", "capital_nominal", "legal_form", "y", "peer_wave"):
        pd.testing.assert_series_equal(ref[col], cut[col], check_names=False)
