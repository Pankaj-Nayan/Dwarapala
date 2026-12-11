from tests.demo_harness.test_watch_insights import client, _env, PIN


def test_simulator_uses_gateway_and_rate_limits(client):
    assert client.post("/demo/simulate", json={}).status_code == 401
    assert client.post("/demo/simulate", headers=PIN, json={"count": 21}).status_code == 422
    response = client.post("/demo/simulate", headers=PIN, json={"count": 2, "scenario": "clean"})
    assert response.status_code == 200
    assert all(item["verdict"] == "AUTHORIZED" for item in response.json()["results"])
    entries = client.get("/demo/feed").json()["entries"]
    assert len(entries) == 2 and all(item["simulated"] for item in entries)
    assert all(len(item["decision"]["checks"]) == 13 for item in client.get("/audit").json())
    assert client.post("/demo/simulate", headers=PIN, json={}).status_code == 429


def test_patterns_derive_from_recorded_attacks(client):
    assert client.get("/demo/patterns").json()["decisions"] == 0
    response = client.post("/demo/simulate", headers=PIN, json={"count": 2, "scenario": "attack"})
    assert all(item["verdict"] == "BLOCKED" for item in response.json()["results"])
    patterns = client.get("/demo/patterns").json()
    assert patterns["decisions"] == 2 and patterns["failed_checks"]
    assert sum(patterns["blocked_trend"].values()) == 2


def test_simulator_spreads_over_all_simulated_cities(client):
    from demo_harness import insights
    client.post("/demo/simulate", headers=PIN, json={"count": 12, "scenario": "clean"})
    cities = {e["city"] for e in client.get("/demo/feed").json()["entries"]}
    assert cities == set(insights.CITIES)
