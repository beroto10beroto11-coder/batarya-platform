"""Gerçekçilik katmanı: dengesizlik/KÜPST, rezerv kuralları, BLAST-Lite yaşlanma, kaynak kaydı."""

import numpy as np
import pandas as pd
import pytest

from bess.health.aging import project_soh
from bess.optimize.baseline import no_battery
from bess.optimize.dispatch import optimize
from bess.optimize.imbalance import HYBRID, SOLAR, Imbalance, imbalance_settlement, realize, unit_prices
from bess.optimize.result import Reserve, settle
from bess.params import PlantParams

TOL = 1e-5


def _flat_imb(n, pos=900.0, neg=3000.0, kupst=200.0, tol=0.05):
    return Imbalance(np.full(n, pos), np.full(n, neg), {SOLAR: np.full(n, kupst), HYBRID: np.full(n, kupst)},
                     {SOLAR: np.full(n, tol), HYBRID: np.full(n, tol)})


def test_imbalance_settlement_matches_hand_calculation():
    price = np.array([1000.0, 2000.0])
    s = {"export_plan": np.array([10.0, 20.0]), "imb": np.array([2.0, -5.0])}
    out = imbalance_settlement(s, price, _flat_imb(2), SOLAR)
    assert out["energy_tl"] == pytest.approx(1000 * 10 + 2000 * 20)
    assert out["imbalance_tl"] == pytest.approx(2 * 900 - 5 * 3000)
    # Tolerans: 0,5 ve 1 MWh → ceza miktarı 1,5 ve 4 MWh
    assert out["kupsm_mwh"] == pytest.approx(1.5 + 4.0)
    assert out["kupst_tl"] == pytest.approx(5.5 * 200)
    assert out["imbalance_cost_tl"] == pytest.approx((2 * 1000 - 2 * 900) + (-5 * 2000 + 5 * 3000))


def test_battery_absorbs_forecast_error():
    n = 24
    hours = np.arange(n)
    pv_plan = np.clip(40 * np.sin(np.pi * (hours - 6) / 13), 0, None)
    pv_act = pv_plan * 0.9   # bulutlu gün: tahminden %10 az
    p = PlantParams()
    plan = no_battery(np.full(n, 2000.0), pv_plan, p).series
    without = realize(plan, pv_act, pv_plan, p, p.soc_init * p.energy_mwh, balance=False)
    with_b = realize(plan, pv_act, pv_plan, p, p.soc_init * p.energy_mwh, balance=True)
    assert np.abs(with_b["imb"]).sum() < np.abs(without["imb"]).sum() * 0.5
    lo, hi = p.soc_min * p.energy_mwh, p.soc_max * p.energy_mwh
    assert (with_b["soc"] >= lo - TOL).all() and (with_b["soc"] <= hi + TOL).all()


def test_eptr2_unit_prices_follow_2026_rules():
    idx = pd.date_range("2026-11-10 12:00", periods=2, freq="h", tz="Europe/Istanbul")
    u = unit_prices(idx, np.array([1200.0, 1200.0]), np.array([2500.0, 2500.0]))
    assert (u.neg >= 2500).all() and (u.pos <= 1200).all()
    # Depolamalı santralin toleransı güneşten dar (EPDK 14907: %5 vs %8)
    assert (u.tol[HYBRID] < u.tol[SOLAR]).all()


def _reserve(n):
    rng = np.random.default_rng(1)
    return Reserve(rng.uniform(500, 2500, n), rng.uniform(800, 4000, n), np.full(n, 400.0), np.full(n, 1000.0))


def test_reserve_rules_exclusive_and_energy_ratio():
    n = 48
    hours = np.arange(n) % 24
    price = 2000 + 1000 * np.exp(-((hours - 20) ** 2) / 6)
    pv = np.clip(50 * np.sin(np.pi * (hours - 6) / 13), 0, None)
    p = PlantParams(reserve_share=0.5)
    s = optimize(price, pv, p, reserve=_reserve(n)).series
    assert ((s["res_pfk"] > TOL) & (s["res_sfk"] > TOL)).sum() == 0
    assert (s["res_pfk"] <= p.energy_mwh / p.pfk_ratio_h + TOL).all()
    assert (s["res_sfk"] <= p.energy_mwh / p.sfk_ratio_h + TOL).all()


def test_small_battery_cannot_join_reserve_market():
    n = 24
    p = PlantParams(power_mw=20, energy_mwh=22)
    r = optimize(np.full(n, 2000.0), np.zeros(n), p, reserve=_reserve(n))
    assert r.extra["reserve_tl"] == 0


def test_blast_soh_monotonic_and_heat_ages_resting_battery_faster():
    soc = np.tile(np.r_[np.linspace(0.1, 0.9, 6), np.linspace(0.9, 0.1, 6)], 2 * 365)
    busy = project_soh(soc, len(soc), 20)
    assert np.all(np.diff(busy["soh"]) <= 1e-12)
    rest = np.full(8760, 0.9)
    cool = project_soh(rest, len(rest), 20, temp_c=np.full(8760, 20.0))
    hot = project_soh(rest, len(rest), 20, temp_c=np.full(8760, 35.0))  # HVAC bandına kırpılır: 30 °C
    # Takvim yaşlanması sıcakta hızlanır (BLAST-Lite'ta döngü terimi ters yönde öğrenilmiştir)
    assert hot["soh"][10] < cool["soh"][10]


def test_every_input_is_labelled():
    from bess.params import ScenarioIn
    from bess.service import load_inputs
    from bess.sources import KINDS, registry

    scn = ScenarioIn(start="2026-11-01", days=3)
    rows = registry(scn, load_inputs(scn))
    assert rows and all(r["kind"] in KINDS and r["source"] for r in rows)
    assert all(r["url"] for r in rows if r["kind"] == "gercek")


def test_field_data_flags_dead_cell_if_downloaded():
    from bess.health.anomaly import detect_anomalies
    from bess.health.loaders import available_systems, load_field_system

    if 27 not in available_systems():
        pytest.skip("saha verisi indirilmemiş (scripts/fetch_field_data.py 27)")
    found = {a["cell"]: a["type"] for a in detect_anomalies(load_field_system(27, max_days=90))}
    assert found.get("S27-C7") == "gerilim_disi"
    # Sağlam hücrelerde alarm yok
    assert set(found) == {"S27-C7"}


def test_realtime_keeps_reserve_grid_headroom():
    n = 48
    hours = np.arange(n) % 24
    price = 2000 + 1000 * np.exp(-((hours - 20) ** 2) / 6)
    pv = np.clip(50 * np.sin(np.pi * (hours - 6) / 13), 0, None)
    p = PlantParams()
    from bess.optimize.dispatch import rolling_optimize
    r = rolling_optimize(price, pv, p, price, reserve=_reserve(n), imb=_flat_imb(n))
    s = r.series
    assert (s["pv_grid"] + s["dis"] + s["res"] <= p.grid_mw + TOL).all()
    # Üretim tahmini doğruysa plandan sapma olmamalı
    assert np.abs(s["imb"]).sum() < 1e-3
