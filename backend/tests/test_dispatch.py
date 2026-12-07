import numpy as np
import pytest

from bess.params import PlantParams
from bess.optimize.baseline import no_battery, rule_based
from bess.optimize.dispatch import optimize
from bess.optimize.result import Reserve

TOL = 1e-5


def _day(seed=0, days=3):
    rng = np.random.default_rng(seed)
    hours = np.arange(24 * days) % 24
    # Öğlen ucuz, akşam pahalı "ördek eğrisi"
    price = 2000 + 1300 * np.exp(-((hours - 20) ** 2) / 6) - 1500 * np.exp(-((hours - 13) ** 2) / 8)
    price = np.clip(price + rng.normal(0, 100, price.size), 0, 3400)
    pv = np.clip(50 * np.sin(np.pi * (hours - 6) / 13), 0, None) * (hours >= 6) * (hours <= 19)
    return price, pv


def _check_physics(res, p: PlantParams, pv):
    s = res.series
    # PV dağılımı: şebekeye + bataryaya + kırpma = üretim
    assert np.allclose(s["pv_grid"] + s["pv_ch"] + s["curt"], pv, atol=1e-4)
    ch = s["pv_ch"] + s["grid_ch"]
    assert (ch <= p.power_mw + TOL).all()
    assert (s["dis"] <= p.power_mw + TOL).all()
    assert (s["pv_grid"] + s["dis"] <= p.grid_mw + TOL).all()
    lo, hi = p.soc_min * p.energy_mwh, p.soc_max * p.energy_mwh
    assert (s["soc"] >= lo - TOL).all() and (s["soc"] <= hi + TOL).all()
    # SoC denklemi
    prev = np.concatenate([[p.soc_init * p.energy_mwh], s["soc"][:-1]])
    expected = prev + p.eff_ch * ch - s["dis"] / p.eff_dis
    assert np.allclose(s["soc"], expected, atol=1e-4)


@pytest.mark.parametrize("grid_charge", [True, False])
def test_optimizer_respects_physics(grid_charge):
    price, pv = _day()
    p = PlantParams(grid_charging=grid_charge)
    res = optimize(price, pv, p)
    _check_physics(res, p, pv)
    if not grid_charge:
        assert np.allclose(res.series["grid_ch"], 0, atol=TOL)


def test_rule_based_respects_physics():
    price, pv = _day()
    p = PlantParams()
    _check_physics(rule_based(price, pv, p), p, pv)


def test_optimizer_beats_rule_and_no_battery():
    price, pv = _day(seed=3)
    p = PlantParams(deg_cost_tl_per_mwh=0)
    opt = optimize(price, pv, p)
    assert opt.revenue >= rule_based(price, pv, p).revenue - 1
    assert opt.revenue >= no_battery(price, pv, p).revenue - 1


def test_higher_degradation_cost_means_fewer_cycles():
    price, pv = _day(seed=5)
    cheap = optimize(price, pv, PlantParams(deg_cost_tl_per_mwh=0))
    dear = optimize(price, pv, PlantParams(deg_cost_tl_per_mwh=2500))
    assert dear.series["dis"].sum() <= cheap.series["dis"].sum() + TOL


def test_forecast_mode_settles_at_actual_prices():
    price, pv = _day(seed=1)
    forecast = np.roll(price, 24)
    p = PlantParams()
    res = optimize(price, pv, p, decision_prices=forecast)
    s = res.series
    expected = float(np.sum(price * (s["pv_grid"] + s["dis"] - s["grid_ch"])))
    assert res.revenue == pytest.approx(expected, rel=1e-6)
    assert res.revenue <= optimize(price, pv, p).revenue + 1


def _reserve(n, seed=2):
    rng = np.random.default_rng(seed)
    return Reserve(pfk=rng.uniform(500, 2500, n), sfk=rng.uniform(800, 4000, n),
                   pfk_qty=np.full(n, 400.0), sfk_qty=np.full(n, 1000.0))


def test_reserve_stacking_respects_headroom_market_share_and_adds_revenue():
    price, pv = _day(seed=2)
    rv = _reserve(len(price))
    p = PlantParams(reserve_share=0.05)
    r = optimize(price, pv, p, reserve=rv)
    s = r.series
    ch = s["pv_ch"] + s["grid_ch"]
    res = s["res_pfk"] + s["res_sfk"]
    assert np.allclose(s["res"], res)
    assert (s["dis"] + res <= p.power_mw + TOL).all()
    assert (ch + res <= p.power_mw + TOL).all()
    assert (s["pv_grid"] + s["dis"] + res <= p.grid_mw + TOL).all()
    assert (s["res_pfk"] <= p.reserve_share * rv.pfk_qty + TOL).all()
    assert (s["res_sfk"] <= p.reserve_share * rv.sfk_qty + TOL).all()
    lo, hi = p.soc_min * p.energy_mwh, p.soc_max * p.energy_mwh
    band = p.pfk_duration_h * s["res_pfk"] + p.sfk_duration_h * s["res_sfk"]
    assert (s["soc"] - band >= lo - TOL).all()
    assert (s["soc"] + band <= hi + TOL).all()
    expected = float(np.sum(rv.pfk * s["res_pfk"] + rv.sfk * s["res_sfk"]))
    assert r.extra["reserve_tl"] == pytest.approx(expected, rel=1e-6)
    assert r.extra["reserve_tl"] > 0
    # Rezerv seçeneği eklemek net değeri düşüremez (rezerv 0 seçilebilir)
    assert r.net >= optimize(price, pv, p).net - 1


def test_reserve_price_factor_scales_revenue_and_disabled_reserve_is_zero():
    price, pv = _day(seed=4)
    rv = _reserve(len(price))
    full = optimize(price, pv, PlantParams(), reserve=rv)
    half = optimize(price, pv, PlantParams(reserve_price_factor=0.5), reserve=rv)
    assert half.extra["reserve_tl"] <= full.extra["reserve_tl"] + 1
    off = optimize(price, pv, PlantParams(reserve_enabled=False), reserve=rv)
    assert off.extra["reserve_tl"] == 0
    assert np.allclose(off.series["res"], 0)
