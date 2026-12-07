"""FastAPI uygulaması. Çalıştırma: uvicorn api:app --reload (backend klasöründen)."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from bess import capex as capex_mod, tasks
from bess.params import ScenarioIn
from bess.service import health_report, simulate, sizing, tradeoff

app = FastAPI(title="Batarya Platformu", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"],
                   allow_headers=["*"])


@app.get("/api/scenario/default")
def default_scenario() -> ScenarioIn:
    return ScenarioIn()


@app.post("/api/simulate")
def api_simulate(scn: ScenarioIn) -> dict:
    return simulate(scn)


@app.post("/api/tradeoff")
def api_tradeoff(scn: ScenarioIn) -> dict:
    return tradeoff(scn)


@app.post("/api/health")
def api_health(scn: ScenarioIn, seed: int = 42, data: str = "sentetik") -> dict:
    report = health_report(scn, seed=seed, data=data)
    if report["source"] == "sentetik":   # görev panosu yalnız demo sahası için
        report["tasks"] = tasks.sync_from_alerts(report["alerts"])
    return report


class SizingIn(BaseModel):
    scenario: ScenarioIn = ScenarioIn()
    capex_preset: str = capex_mod.DEFAULT_PRESET
    capex_usd_per_kwh: float | None = None   # verilirse ön ayar yerine bu kullanılır


@app.get("/api/capex/presets")
def api_capex_presets() -> dict:
    return {"default": capex_mod.DEFAULT_PRESET, "presets": capex_mod.PRESETS}


@app.post("/api/sizing")
def api_sizing(body: SizingIn) -> dict:
    if body.capex_preset not in capex_mod.PRESETS:
        raise HTTPException(400, f"Geçersiz ön ayar; seçenekler: {list(capex_mod.PRESETS)}")
    return sizing(body.scenario, capex_mod.capex(body.capex_preset, body.capex_usd_per_kwh))


class TaskPatch(BaseModel):
    status: str | None = None
    owner: str | None = None
    note: str | None = None


@app.get("/api/tasks")
def api_tasks() -> dict:
    return {"statuses": tasks.STATUSES, "tasks": tasks._load()}


@app.patch("/api/tasks/{task_id}")
def api_task_update(task_id: str, body: TaskPatch) -> dict:
    try:
        return tasks.update(task_id, body.status, body.owner, body.note)
    except KeyError:
        raise HTTPException(404, "Görev bulunamadı")
    except ValueError:
        raise HTTPException(400, f"Geçersiz durum; seçenekler: {tasks.STATUSES}")


dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="ui")
