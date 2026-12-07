import numpy as np
import pytest
from fastapi.testclient import TestClient

from api import app
from bess import tasks
from bess.finance import investment, irr, revenue_models
from bess.health.energy import estimate_cells, rack_energy
from bess.health.telemetry import IMBALANCED_RACK, generate_telemetry

client = TestClient(app)
SCN = {"start": "2026-11-01", "days": 7}


@pytest.fixture(autouse=True)
def isolated_tasks(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "STORE", tmp_path / "tasks.json")


def test_capacity_estimate_matches_truth():
    tel = generate_telemetry(seed=3)
    est = estimate_cells(tel)
    assert np.median(np.abs(est["capacity"] - tel.capacity)) < 0.003


def test_imbalanced_rack_has_most_recoverable_energy():
    e = rack_energy(generate_telemetry(seed=11), 55.0)
    top = max(e["racks"], key=lambda r: r["recoverable_mwh"])
    assert top["rack"] in {IMBALANCED_RACK, "R5"}  # R5'te kendi deşarj eden hücre de dengesizlik yaratır
    t = e["total"]
    assert t["usable_mwh"] + t["recoverable_mwh"] + t["fade_mwh"] <= 55.0 + 0.1


def test_revenue_models_ordering():
    rng = np.random.default_rng(0)
    m = {x["name"]: x for x in revenue_models(rng.normal(30000, 20000, 60))["models"]}
    assert m["Tolling (sabit ücret)"]["p10"] == m["Tolling (sabit ücret)"]["p90"]
    floor = m["Tolling (sabit ücret)"]["p50"] * 0.65 / 0.80   # P50'nin %65'i
    assert m["Taban + paylaşım"]["p10"] >= floor - 1
    # Kötü bir yılda (sıfır gelir) bile taban ödenir; tam piyasada ödenmez
    bad = {x["name"]: x for x in revenue_models(np.full(60, -1000.0))["models"]}
    assert bad["Tam piyasa"]["p50"] < 0
    assert m["Tam piyasa"]["p90"] >= m["Taban + paylaşım"]["p90"]


def test_irr_and_payback():
    assert irr([-100, 60, 60]) == pytest.approx(0.1307, abs=1e-3)
    inv = investment(annual_net=2e6, energy_mwh=10, capex_tl_per_mwh=1e6, life_years=15, opex_share=0)
    assert 5 < inv["payback_years"] < 7


def test_health_endpoint_alerts_tasks_warranty():
    body = client.post("/api/health", json=SCN).json()
    levels = [a["level"] for a in body["alerts"]]
    assert levels[0] == "Kritik"
    assert {"Güvenlik", "Performans"} <= {a["category"] for a in body["alerts"]}
    assert len(body["tasks"]) == len(body["alerts"])
    assert any(i["status"] == "İhlal" for i in body["warranty"]["items"])  # sıcak hücre
    # Tekrar çağırınca görev çoğalmamalı
    again = client.post("/api/health", json=SCN).json()
    assert len(again["tasks"]) == len(body["tasks"])


def test_task_update_flow():
    client.post("/api/health", json=SCN)
    tid = client.get("/api/tasks").json()["tasks"][0]["id"]
    t = client.patch(f"/api/tasks/{tid}", json={"status": "Devam ediyor", "owner": "Saha ekibi"}).json()
    assert t["status"] == "Devam ediyor" and t["owner"] == "Saha ekibi"
    assert client.patch(f"/api/tasks/{tid}", json={"status": "uydurma"}).status_code == 400


def test_open_tasks_follow_current_alert_impact():
    alert = {"id": "termal:R1-C01", "asset": "R1-C01", "title": "Sıcak", "action": "Kontrol et",
             "level": "Yüksek", "category": "Güvenlik", "impact_tl_per_year": 1_000}
    other = {**alert, "id": "termal:R2-C01", "asset": "R2-C01"}
    t_open, t_closed = tasks.sync_from_alerts([alert, other])
    tasks.update(t_open["id"], status="Devam ediyor", owner="Saha ekibi")
    tasks.update(t_closed["id"], status="Kapandı")
    t_open, t_closed = tasks.sync_from_alerts([{**alert, "impact_tl_per_year": 70_000}, {**other, "impact_tl_per_year": 70_000}])
    assert t_open["impact_tl_per_year"] == 70_000            # açık kart güncel senaryoyu izler
    assert t_open["status"] == "Devam ediyor" and t_open["owner"] == "Saha ekibi"
    assert t_closed["impact_tl_per_year"] == 1_000           # kapanan kart kayıt olarak kalır


def test_sizing_and_kpis():
    rows = client.post("/api/sizing", json={"scenario": SCN, "capex_preset": "bnef_kuresel"}).json()["rows"]
    assert [r["duration_h"] for r in rows] == [0.5, 1.0, 2.0, 4.0]
    sim = client.post("/api/simulate", json=SCN).json()
    k = sim["kpis"]
    assert k["capture_rate_pct"] is None or k["capture_rate_pct"] <= 100.5
    assert any(m["market"].startswith("PFK") and m["tl"] > 0 for m in k["revenue_by_market"])
