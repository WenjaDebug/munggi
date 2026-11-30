import pandas as pd

from munggi.models.monitor import compare, summary, watch_alerts


def _s(rows):
    return pd.DataFrame(rows, columns=["uid", "company_name", "rating", "p_12m"])


def test_alerts_between_two_scorings(tmp_path):
    prev = _s(
        [
            ("CHE-000.111.111", "Stabil AG", "B", 0.008),
            ("CHE-000.222.222", "Abstieg GmbH", "D", 0.03),
            ("CHE-000.333.333", "Weg GmbH", "E", 0.06),
            ("CHE-000.444.444", "Besser AG", "F", 0.10),
        ]
    )
    new = _s(
        [
            ("CHE-000.111.111", "Stabil AG", "B", 0.009),
            ("CHE-000.222.222", "Abstieg GmbH", "F", 0.12),
            ("CHE-000.444.444", "Besser AG", "E", 0.07),
            ("CHE-000.555.555", "Neu GmbH", "G", 0.30),
        ]
    )
    a = compare(prev, new).set_index("uid")
    assert a.loc["CHE-000.222.222", "alarm"] == "neu in Klasse F/G"
    assert a.loc["CHE-000.333.333", "alarm"] == "nicht mehr bewertet"
    assert a.loc["CHE-000.333.333", "company_name"] == "Weg GmbH"
    assert a.loc["CHE-000.555.555", "alarm"] == "neu bewertet, hohes Risiko"
    assert "CHE-000.111.111" not in a.index and "CHE-000.444.444" not in a.index
    assert sum(summary(a.reset_index()).values()) == 3
    (tmp_path / "w.csv").write_text("uid\nCHE000222222\n")
    assert list(watch_alerts(a.reset_index(), tmp_path / "w.csv")["uid"]) == ["CHE-000.222.222"]


def test_validation_stability_and_lead_time():
    import numpy as np
    import pandas as pd

    from munggi.models.validation import ks_statistic, lead_time, psi, stability

    snaps = pd.to_datetime(["2025-03-31", "2025-06-30"])
    pred = pd.DataFrame(
        {
            "uid": ["a", "b", "c", "d"] * 2,
            "snapshot": np.repeat(snaps, 4),
            "p": [0.001, 0.03, 0.2, 0.006, 0.001, 0.2, 0.2, 0.006],
            "y": [0, 0, 1, 0, 0, 1, 1, 0],
            "y_6m": [0, 0, 1, 0, 0, 0, 1, 0],
            "y_3m": [0, 0, 0, 0, 0, 0, 1, 0],
        }
    )
    s = stability(pred)
    assert s["pairs"] == 4 and s["same_class"] == 0.75 and s["worse_by_two"] == 0.25
    assert s["migration"]["D"]["G"] == 1.0 and s["psi"] > 0
    assert psi(pd.Series(list("AABC")), pd.Series(list("AABC"))) == 0
    lt = {r["until_bankruptcy"]: r for r in lead_time(pred)}
    assert lt["0 bis 3 Monate"]["bankruptcies"] == 1 and lt["6 bis 12 Monate"]["bankruptcies"] == 1
    assert lt["3 bis 6 Monate"]["share_warn_class"] == 1.0
    assert ks_statistic(pred["y"].to_numpy(), pred["p"].to_numpy()) == 1.0


def test_alert_mail(monkeypatch):
    import pandas as pd

    from munggi.models.notify import build_mail, send_watch_alerts

    alerts = pd.DataFrame(
        {
            "uid": ["CHE-1"],
            "company_name": ["Muster AG"],
            "alarm": ["Klasse verschlechtert"],
            "rating_before": ["C"],
            "rating": ["E"],
            "reasons": ["2 Konkursandrohungen in den letzten 12 Monaten"],
        }
    )
    msg = build_mail(alerts, "2026-11-29", "munggi@example.ch", ["a@example.ch"])
    body = msg.get_content()
    assert (
        "Muster AG (CHE-1): Klasse verschlechtert, C → E" in body and "Konkursandrohungen" in body
    )
    assert build_mail(alerts.head(0), "2026-11-29", "x", ["y"]) is None
    monkeypatch.delenv("FR_SMTP_HOST", raising=False)
    assert send_watch_alerts(alerts, "2026-11-29") is False
