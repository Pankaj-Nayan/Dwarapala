from tests.demo_harness.test_watch_insights import client, _env, PIN


def test_qr_history_requires_pin_and_records_malformed_payload(client):
    assert client.get("/demo/qr/history").status_code == 401
    response = client.post("/demo/check", headers=PIN, json={"kind": "qr", "value": "upi://[invalid"})
    assert response.status_code == 200
    assert response.json()["level"] == "red"
    assert response.json()["parsed"] is None
    history = client.get("/demo/qr/history", headers=PIN).json()
    assert history["count"] == 1
    assert history["scam_types"] == {"Not a UPI payment QR": 1}


def test_qr_fields_history_and_aggregation(client):
    for _ in range(2):
        response = client.post("/demo/check", headers=PIN, json={"kind": "qr", "value": "upi://pay?pa=refund.desk7@mockupi&pn=Refund&am=100"})
        assert response.status_code == 200
        assert len(response.json()["parsed"]["fields"]) == 3
    history = client.get("/demo/qr/history?limit=1", headers=PIN).json()
    assert history["count"] == 2 and len(history["entries"]) == 1
    assert max(history["scam_types"].values()) == 2
    assert history["entries"][0]["payee"] == "refund.desk7@mockupi"
    assert history["entries"][0]["amount_paise"] == 10000
