from fastapi.testclient import TestClient

from api import app

client = TestClient(app)


def test_simulate_returns_all_strategies():
    r = client.post("/api/simulate", json={"start": "2026-11-01", "days": 7})
    assert r.status_code == 200
    body = r.json()
    names = [s["name"] for s in body["strategies"]]
    assert names[0] == "Bataryasız" and len(names) == 4
    assert len(body["time"]) == len(body["ptf"]) == 7 * 24
    assert body["sources"]["prices"] in {"epias", "ornek"}


def test_health_flags_three_cells():
    body = client.post("/api/health", json={"start": "2026-11-01", "days": 7}).json()
    assert len(body["anomalies"]) == 3
    assert len(body["cells"]) == 8 * 24
    assert set(body["traces"]) == {a["cell"] for a in body["anomalies"]}


def test_tradeoff_cycles_decrease_with_cost():
    pts = client.post("/api/tradeoff", json={"start": "2026-11-01", "days": 7}).json()["points"]
    efc = [p["efc_per_year"] for p in pts]
    assert all(a >= b - 1 for a, b in zip(efc, efc[1:]))
