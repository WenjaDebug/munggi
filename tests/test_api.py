import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")


def test_api_demo(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("MUNGGI_DEMO", "1")
    from munggi.app import api

    api.bestand.cache_clear()
    c = TestClient(api.app)
    assert c.get("/health").json()["demo"] is True
    hit = c.get("/search", params={"q": "Alpen"}).json()[0]
    f = c.get(f"/firms/{hit['uid']}").json()
    assert f["rating"] in "ABCDEFG" and len(f["history"]) == 8 and len(f["reasons"]) == 3
    assert c.get("/firms/CHE-000.999.999").status_code == 404
    body = {
        "positions": [{"uid": hit["uid"], "amount": 1000}, {"uid": "CHE-000.999.999", "amount": 5}]
    }
    p = c.post("/portfolio", json=body).json()
    assert p["total_amount"] == 1000 and 0 < p["expected_loss"] < 1000
    assert p["not_found"] == ["CHE-000.999.999"]
