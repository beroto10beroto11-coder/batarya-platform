"""Senaryo çalıştırma: veri -> stratejiler -> gelir + sağlık projeksiyonu."""

from __future__ import annotations

import logging

from dataclasses import replace
from datetime import date, timedelta

import numpy as np

from bess.data.epias import get_prices, get_reserve, naive_forecast
from bess.data.generation import PLANT_NAME, get_plan_profile, get_plant_profile
from bess.data.pvgis import get_pv_profile, get_temperature
from bess import finance, sources
from bess.health.aging import project_soh
from bess.health.anomaly import detect_anomalies, rack_relative
from bess.health.energy import rack_energy
from bess.health.loaders import FIELD_URL, available_systems, load_field_system
from bess.health.safety import build_alerts, rack_scores
from bess.health.telemetry import generate_telemetry
from bess.health.warranty import check as warranty_check
from bess.optimize.baseline import no_battery, rule_based
from bess.optimize.dispatch import optimize, rolling_optimize
from bess.optimize.imbalance import HYBRID, SOLAR, realize, unit_prices
from bess.optimize.result import settle
from bess.optimize.result import DispatchResult, Reserve
from bess.params import PlantParams, ScenarioIn

log = logging.getLogger(__name__)
HISTORY_DAYS = 7
TRADEOFF_COSTS = [0, 250, 500, 750, 1000, 1500, 2000, 3000]


def _dates(scn: ScenarioIn) -> tuple[date, date]:
    days = max(1, min(scn.days, 366))
    if scn.start:
        start = date.fromisoformat(scn.start)
    else:
        start = date.today() - timedelta(days=days)
    return start, start + timedelta(days=days - 1)


def load_inputs(scn: ScenarioIn) -> dict:
    start, end = _dates(scn)
    prices, price_src = get_prices(start - timedelta(days=HISTORY_DAYS), end)
    forecast = naive_forecast(prices["ptf"], HISTORY_DAYS)
    prices = prices.loc[str(start):]
    forecast = forecast.loc[prices.index]
    pv_cf, pv_src = None, "pvgis"
    if scn.pv_source == "santral":
        try:
            pv_cf, pv_src = get_plant_profile(prices.index), "santral"
        except Exception as exc:
            log.warning("Santral üretimi alınamadı (%s), PVGIS kullanılıyor", exc)
    if pv_cf is None:
        pv_cf, pv_src = get_pv_profile(prices.index, scn.lat, scn.lon)
    reserve = reserve_fc = None
    res_df, res_src = get_reserve(start - timedelta(days=HISTORY_DAYS), end)
    if res_df is not None:
        fc = {k: naive_forecast(res_df[k], HISTORY_DAYS).reindex(prices.index).to_numpy() for k in ("pfk", "sfk")}
        res_df = res_df.reindex(prices.index).ffill().bfill()
        reserve = Reserve(res_df["pfk"].to_numpy(), res_df["sfk"].to_numpy(),
                          res_df["pfk_qty"].to_numpy(), res_df["sfk_qty"].to_numpy())
        # Kapasite fiyatları da gün öncesinde bilinmez: aynı saf tahmin, ihtiyaç miktarı ise ilan edilir
        reserve_fc = Reserve(fc["pfk"], fc["sfk"], reserve.pfk_qty, reserve.sfk_qty)
    pv_plan, plan_src = None, "yok"
    if pv_src == "santral":
        try:
            pv_plan, plan_src = get_plan_profile(prices.index) * scn.pv_mw, "epias"
        except Exception as exc:
            log.warning("KGÜP alınamadı (%s), dengesizlik hesaplanmıyor", exc)
    imb = unit_prices(prices.index, prices["ptf"].to_numpy(), prices["smf"].to_numpy()) if pv_plan is not None else None
    temp, temp_src = get_temperature(prices.index, scn.lat, scn.lon)
    return {
        "start": start, "end": end, "index": prices.index, "temp": temp,
        "ptf": prices["ptf"].to_numpy(), "smf": prices["smf"].to_numpy(),
        "forecast": forecast.to_numpy(), "pv": pv_cf * scn.pv_mw, "pv_plan": pv_plan, "imb": imb,
        "reserve": reserve, "reserve_forecast": reserve_fc,
        "sources": {"prices": price_src, "pv": pv_src, "reserve": res_src, "temperature": temp_src, "kgup": plan_src,
                    "pv_plant": PLANT_NAME if pv_src == "santral" else None},
    }


def _main_strategy(inp: dict, p: PlantParams, forecast_mode: bool) -> DispatchResult:
    if forecast_mode:
        return rolling_optimize(inp["ptf"], inp["pv"], p, inp["forecast"],
                                reserve=inp["reserve"], reserve_forecast=inp["reserve_forecast"],
                                pv_plan=inp["pv_plan"], imb=inp["imb"])
    return _perfect(inp, p, "Optimizasyon (mükemmel öngörü)")


def _perfect(inp: dict, p: PlantParams, name: str = "Teorik üst sınır (mükemmel öngörü)") -> DispatchResult:
    """Fiyatı ve üretimi önceden bilen gün gün plan: ulaşılabilecek üst sınır."""
    return rolling_optimize(inp["ptf"], inp["pv"], p, inp["ptf"], name=name,
                            reserve=inp["reserve"], imb=inp["imb"])


def _plan_pv(inp: dict) -> np.ndarray:
    return inp["pv"] if inp["pv_plan"] is None else inp["pv_plan"]


def _baseline(inp: dict, p: PlantParams) -> DispatchResult:
    """Bataryasız santral: KGÜP'e göre satar, sapma dengesizliğe gider."""
    plan = no_battery(inp["ptf"], _plan_pv(inp), p).series
    real = realize(plan, inp["pv"], _plan_pv(inp), p, p.soc_init * p.energy_mwh, balance=False)
    r = settle("Bataryasız", real, inp["ptf"], p, imb=inp["imb"], category=SOLAR)
    r.deg_cost = 0.0
    return r


def _rule(inp: dict, p: PlantParams) -> DispatchResult:
    plan = rule_based(inp["ptf"], _plan_pv(inp), p, start_hour=int(inp["index"][0].hour)).series
    real = realize(plan, inp["pv"], _plan_pv(inp), p, p.soc_init * p.energy_mwh)
    return settle("Basit kural", real, inp["ptf"], p, imb=inp["imb"], category=HYBRID)


def _summary(r: DispatchResult, base: DispatchResult, p: PlantParams, hours: int, temp=None) -> dict:
    s = r.series
    has_batt = s["dis"].sum() > 0 or s["pv_ch"].sum() > 0
    soh = project_soh(s["soc"] / p.energy_mwh, hours, years=20, temp_c=temp, energy_mwh=p.energy_mwh,
                      discharged_mwh=float(s["dis"].sum())) if has_batt else None
    scale = 8760 / hours
    return {
        "name": r.name,
        "revenue_tl": round(r.revenue),
        "deg_cost_tl": round(r.deg_cost),
        "net_tl": round(r.net),
        "uplift_tl": round(r.revenue - base.revenue),
        "uplift_pct": round(100 * (r.revenue - base.revenue) / base.revenue, 1) if base.revenue else None,
        "annual_uplift_tl": round((r.revenue - base.revenue) * scale),
        "net_uplift_tl": round(r.net - base.net),
        "annual_net_uplift_tl": round((r.net - base.net) * scale),
        "discharged_mwh": round(float(s["dis"].sum()), 1),
        "grid_charged_mwh": round(float(s["grid_ch"].sum()), 1),
        "curtailed_mwh": round(float(s["curt"].sum()), 1),
        "health": soh,
    }


def simulate(scn: ScenarioIn) -> dict:
    inp = load_inputs(scn)
    p = scn.plant()
    price, pv = inp["ptf"], inp["pv"]
    hours = len(price)

    base = _baseline(inp, p)
    rule = _rule(inp, p)
    perfect = _perfect(inp, p)
    strategies = [base, rule]
    main = _main_strategy(inp, p, True) if scn.forecast_mode else perfect
    if scn.forecast_mode:
        strategies.append(main)
    strategies.append(perfect)
    daily = finance.daily_uplift(main, base, price, p, inp["reserve"])

    def series(r: DispatchResult) -> dict:
        s = r.series
        return {
            "charge": np.round(s["pv_ch"] + s["grid_ch"], 3).tolist(),
            "grid_charge": np.round(s["grid_ch"], 3).tolist(),
            "discharge": np.round(s["dis"], 3).tolist(),
            "soc_pct": np.round(100 * s["soc"] / p.energy_mwh, 2).tolist(),
            "curtail": np.round(s["curt"], 3).tolist(),
            "reserve": np.round(s["res"], 3).tolist(),
            "reserve_pfk": np.round(s["res_pfk"], 3).tolist(),
            "reserve_sfk": np.round(s["res_sfk"], 3).tolist(),
        }

    return {
        "period": {"start": inp["start"].isoformat(), "end": inp["end"].isoformat(), "hours": hours},
        "sources": inp["sources"],
        "inputs": (rows := sources.registry(scn, inp)),
        "inputs_summary": sources.summary(rows),
        "params": {**p.to_dict(), "forecast_mode": scn.forecast_mode, "lat": scn.lat, "lon": scn.lon},
        "time": [t.isoformat() for t in inp["index"]],
        "ptf": np.round(price, 2).tolist(),
        "ptf_forecast": np.round(inp["forecast"], 2).tolist(),
        "smf": np.round(inp["smf"], 2).tolist(),
        "pv": np.round(pv, 3).tolist(),
        "pv_plan": None if inp["pv_plan"] is None else np.round(inp["pv_plan"], 3).tolist(),
        "pfk_price": None if inp["reserve"] is None else np.round(inp["reserve"].pfk, 1).tolist(),
        "sfk_price": None if inp["reserve"] is None else np.round(inp["reserve"].sfk, 1).tolist(),
        "strategies": [{**_summary(r, base, p, hours, inp["temp"]), "series": series(r)} for r in strategies],
        "main_strategy": main.name,
        "settlement": {r.name: {k: round(v) for k, v in r.extra.items() if k != "hourly"} for r in strategies},
        "kpis": finance.kpis(main, perfect, base, price, p),
        "daily_net_uplift": np.round(daily).tolist(),
        "revenue_models": finance.revenue_models(daily) if len(daily) else None,
    }


FIELD_DAYS = 90


def _field_racks(tels, per_rack_mwh: float) -> list[dict]:
    """Saha verisinde kapasite tahmini yapılmaz (OCV eğrisi hücreye özgü kalibrasyon ister);
    yerine ölçülen gerilim dağılımı raporlanır."""
    out = []
    for tel in tels:
        rest = np.abs(tel.c_rate) < 0.02
        spread = np.ptp(tel.voltage, axis=1) * 1000
        top = rest & (tel.soc > 0.95)
        low = tel.soc < 0.3
        weakest = int(np.bincount(np.argmin(tel.voltage[low], axis=1), minlength=len(tel.cells)).argmax()) if low.any() else 0
        out.append({
            "rack": tel.cells[0].split("-")[0], "usable_mwh": per_rack_mwh, "recoverable_mwh": 0.0,
            "fade_mwh": 0.0, "soc_spread_pct": 0.0, "min_capacity_pct": None,
            "rest_spread_mv": round(float(np.median(spread[rest])) if rest.any() else float(np.median(spread)), 1),
            "top_spread_mv": round(float(np.median(spread[top])), 1) if top.any() else None,
            "weakest_cell": tel.cells[weakest], "hours": int(len(tel.hours)),
        })
    return out


def _cell_view(tel, flags: dict) -> tuple[list, dict]:
    v_med = np.median(tel.voltage, axis=1)
    t_med = np.median(tel.temp, axis=1)
    t_rack = rack_relative(tel.temp, tel.cells)
    cells = [{
        "cell": cid,
        "temp_delta": round(float(np.mean(t_rack[:, i])), 2),
        "v_delta_mv": round(float(np.mean(np.abs(tel.voltage[:, i] - v_med))) * 1000, 1),
        "flag": flags.get(cid),
    } for i, cid in enumerate(tel.cells)]
    traces = {
        cid: {
            "voltage_delta_mv": np.round((tel.voltage[:, i] - v_med) * 1000, 1).tolist(),
            "temp_delta": np.round(tel.temp[:, i] - t_med, 2).tolist(),
        }
        for i, cid in enumerate(tel.cells) if cid in flags
    }
    return cells, traces


def health_report(scn: ScenarioIn, seed: int = 42, days: int = 14, data: str = "sentetik") -> dict:
    """Saha sağlığı: anomaliler, kullanılabilir enerji, güvenlik skoru, alarmlar, garanti."""
    inp = load_inputs(scn)
    p = scn.plant()
    hours = len(inp["ptf"])
    base = _baseline(inp, p)
    main = _main_strategy(inp, p, scn.forecast_mode)
    proj = project_soh(main.series["soc"] / p.energy_mwh, hours, years=25, temp_c=inp["temp"])
    # 1 MWh kapasitenin yıllık brüt piyasa değeri (kayıp enerjinin TL karşılığı için)
    value = max((main.revenue - base.revenue) * 8760 / hours / p.energy_mwh, 0.0)

    if data == "saha" and available_systems():
        tels = [load_field_system(n, max_days=FIELD_DAYS) for n in available_systems()]
        anomalies = sorted((a for t in tels for a in detect_anomalies(t)), key=lambda a: -a["score"])
        flags = {a["cell"]: a["type"] for a in anomalies}
        per_rack = p.energy_mwh / len(tels)
        racks = _field_racks(tels, per_rack)
        energy = {"racks": racks, "estimated": False, "total": {
            "nominal_mwh": round(p.energy_mwh, 1), "usable_mwh": round(p.energy_mwh, 2),
            "recoverable_mwh": 0.0, "fade_mwh": 0.0}}
        cells, traces = [], {}
        for t in tels:
            c, tr = _cell_view(t, flags)
            cells += c
            traces.update(tr)
        tel = max(tels, key=lambda t: float(t.temp.mean()))
        source = "saha"
    else:
        tel = generate_telemetry(days=days, seed=seed)
        tels = [tel]
        anomalies = detect_anomalies(tel)
        energy = rack_energy(tel, p.energy_mwh)
        energy["estimated"] = True
        cells, traces = _cell_view(tel, {a["cell"]: a["type"] for a in anomalies})
        source = "sentetik"
    scores = rack_scores(anomalies, energy)
    alerts = build_alerts(anomalies, energy, value)
    warranty = warranty_check(main.series, p.energy_mwh, p.power_mw, hours, tel, proj["eol_year"])
    return {
        "source": source,
        "source_url": FIELD_URL if source == "saha" else None,
        "racks": len(energy["racks"]), "cells_per_rack": len(cells) // len(energy["racks"]),
        "hours": int(max(len(t.hours) for t in tels)),
        "value_tl_per_mwh_year": round(value),
        "anomalies": anomalies, "cells": cells, "traces": traces,
        "energy": energy, "rack_scores": scores,
        "site_score": round(min(s["score"] for s in scores)),
        "alerts": alerts, "warranty": warranty,
    }


SIZING_DURATIONS = [0.5, 1.0, 2.0, 4.0]


def sizing(scn: ScenarioIn, capex: dict) -> dict:
    """Sanal batarya: aynı güçte farklı sürelerde batarya için gelir ve yatırım getirisi."""
    capex_tl_per_mwh = capex["tl_per_mwh"]
    inp = load_inputs(scn)
    p0 = scn.plant()
    hours = len(inp["ptf"])
    base = _baseline(inp, p0)
    rows = []
    for d in SIZING_DURATIONS:
        p = replace(p0, energy_mwh=p0.power_mw * d)
        r = _main_strategy(inp, p, scn.forecast_mode)
        # Nakit akışı brüt ek gelirdir: yıpranma, yatırım bedeli ve ömür üzerinden zaten sayılır
        annual = (r.revenue - base.revenue) * 8760 / hours
        proj = project_soh(r.series["soc"] / p.energy_mwh, hours, years=25, temp_c=inp["temp"])
        life = proj["eol_year"] or 20
        rows.append({
            "duration_h": d, "energy_mwh": p.energy_mwh,
            "annual_revenue_tl": round(annual),
            "tl_per_mwh_year": round(annual / p.energy_mwh),
            "cycles_per_day": round(float(r.series["dis"].sum()) / p.energy_mwh / (hours / 24), 2),
            "eol_year": proj["eol_year"],
            **finance.investment(annual, p.energy_mwh, capex_tl_per_mwh, life),
        })
    return {"capex_tl_per_mwh": capex_tl_per_mwh, "capex": capex, "rows": rows, "sources": inp["sources"]}


def tradeoff(scn: ScenarioIn) -> dict:
    """Yıpranma maliyeti arttıkça gelir ve batarya ömrü nasıl değişiyor?"""
    inp = load_inputs(scn)
    p0 = scn.plant()
    hours = len(inp["ptf"])
    base = _baseline(inp, p0)
    points = []
    for c in sorted(set(TRADEOFF_COSTS) | {round(p0.deg_cost_tl_per_mwh)}):
        p = replace(p0, deg_cost_tl_per_mwh=float(c))
        r = _main_strategy(inp, p, scn.forecast_mode)
        h = project_soh(r.series["soc"] / p.energy_mwh, hours, years=25, temp_c=inp["temp"],
                        energy_mwh=p.energy_mwh,
                        discharged_mwh=float(r.series["dis"].sum()))
        points.append({
            "deg_cost": c,
            "annual_uplift_tl": round((r.revenue - base.revenue) * 8760 / hours),
            "efc_per_year": h["efc_per_year"],
            "eol_year": h["eol_year"],
        })
    return {"points": points, "sources": inp["sources"]}
