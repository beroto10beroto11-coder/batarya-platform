"""Depolamalı GES için doğrusal programlama ile şarj/deşarj planı (HiGHS).

Amaç: Σ fiyat × (şebekeye veriş − şebekeden çekiş) − yıpranma maliyeti × deşarj
"""

import highspy
import numpy as np

from bess.optimize.result import DispatchResult, KEYS, Reserve, settle
from bess.params import PlantParams


def optimize(
    price: np.ndarray,
    pv: np.ndarray,
    p: PlantParams,
    decision_prices: np.ndarray | None = None,
    soc_start: float | None = None,
    soc_end_min: float | None = None,
    name: str = "Optimizasyon",
    reserve: Reserve | None = None,
    decision_reserve: Reserve | None = None,
    imb=None,
) -> DispatchResult:
    """Tek bir LP çözer.

    decision_prices: Karar için kullanılan fiyat (tahmin). Verilmezse gerçek fiyat
    kullanılır (mükemmel öngörü). Gelir her durumda gerçek `price` ile hesaplanır.
    """
    n = len(pv)
    dp = price if decision_prices is None else decision_prices
    E = p.energy_mwh
    lo, hi = p.soc_min * E, p.soc_max * E
    soc0 = p.soc_init * E if soc_start is None else soc_start

    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    inf = highspy.kHighsInf

    pv_grid = h.addVariables(n, lb=0, ub=inf)
    pv_ch = h.addVariables(n, lb=0, ub=inf)
    grid_ch = h.addVariables(n, lb=0, ub=(p.power_mw if p.grid_charging else 0.0))
    dis = h.addVariables(n, lb=0, ub=p.power_mw)
    curt = h.addVariables(n, lb=0, ub=inf)
    soc = h.addVariables(n, lb=lo, ub=hi)
    use_res = p.reserve_enabled and reserve is not None and p.power_mw >= p.reserve_min_power_mw
    drv = (decision_reserve or reserve) if use_res else None
    if use_res:
        drv = drv.scaled(p.reserve_price_factor)
    # Simetrik (yukarı+aşağı) ayrılan güç; tek tesis sistem ihtiyacının en fazla reserve_share'ini alır
    # Teknik kriter: rezerv ≤ enerji kapasitesi / oran
    pfk_ub = np.minimum(min(p.power_mw, E / p.pfk_ratio_h), p.reserve_share * reserve.pfk_qty) if use_res else np.zeros(n)
    sfk_ub = np.minimum(min(p.power_mw, E / p.sfk_ratio_h), p.reserve_share * reserve.sfk_qty) if use_res else np.zeros(n)
    r_p = [h.addVariable(lb=0, ub=float(pfk_ub[t])) for t in range(n)]
    r_s = [h.addVariable(lb=0, ub=float(sfk_ub[t])) for t in range(n)]
    if use_res:
        # Aynı ünite aynı saatte PFK ve SFK'ya birlikte katılamaz (Teknik Kriterler): saatlik seçim
        for t in range(n):
            y = h.addVariable(lb=0, ub=1, type=highspy.HighsVarType.kInteger)
            h.addConstr(r_p[t] <= float(pfk_ub[t]) * y)
            h.addConstr(r_s[t] <= float(sfk_ub[t]) * (1 - y))

    for t in range(n):
        res = r_p[t] + r_s[t]
        h.addConstr(pv_grid[t] + pv_ch[t] + curt[t] == float(pv[t]))
        h.addConstr(pv_ch[t] + grid_ch[t] + res <= p.power_mw)   # aşağı yönlü pay
        h.addConstr(dis[t] + res <= p.power_mw)                   # yukarı yönlü pay
        h.addConstr(pv_grid[t] + dis[t] + res <= p.grid_mw)
        if use_res:
            band = p.pfk_duration_h * r_p[t] + p.sfk_duration_h * r_s[t]
            h.addConstr(soc[t] - band >= lo)   # yukarı yön için enerji payı
            h.addConstr(soc[t] + band <= hi)   # aşağı yön için boşluk
        h.addConstr(grid_ch[t] <= p.grid_mw)
        prev = soc[t - 1] if t > 0 else soc0
        h.addConstr(soc[t] - p.eff_ch * (pv_ch[t] + grid_ch[t]) + (1.0 / p.eff_dis) * dis[t] == prev)
    if soc_end_min is not None:
        h.addConstr(soc[n - 1] >= min(soc_end_min, hi))

    obj = sum(
        float(dp[t]) * (pv_grid[t] + dis[t] - grid_ch[t]) - p.deg_cost_tl_per_mwh * dis[t]
        + (float(drv.pfk[t]) * r_p[t] + float(drv.sfk[t]) * r_s[t] if use_res else 0)
        # Küçük ceza: eşit fiyatta gereksiz kırpma ve eşzamanlı şarj/deşarjı önler
        - 1e-3 * (curt[t] + pv_ch[t] + grid_ch[t])
        for t in range(n)
    )
    h.maximize(obj)
    status = h.getModelStatus()
    if status != highspy.HighsModelStatus.kOptimal:
        raise RuntimeError(f"LP çözülemedi: {status}")

    sol = np.asarray(h.getSolution().col_value)
    series = {k: np.clip(sol[i * n:(i + 1) * n], 0, None) for i, k in enumerate(KEYS)}
    return settle(name, series, price, p, reserve, imb=imb)


def rolling_optimize(
    price: np.ndarray,
    pv: np.ndarray,
    p: PlantParams,
    forecast: np.ndarray,
    name: str = "Optimizasyon (tahminli)",
    reserve: Reserve | None = None,
    reserve_forecast: Reserve | None = None,
    pv_plan: np.ndarray | None = None,
    imb=None,
) -> DispatchResult:
    """Gün öncesi piyasa gibi: her gün için ertesi günün planı tahmini fiyatla yapılır.

    pv_plan verilirse plan bu üretim tahminiyle (KGÜP) yapılır, sonra gerçek üretimle saat saat
    oynatılır; batarya sapmayı kapatır, kalanı dengesizliğe gider.
    """
    from bess.optimize.imbalance import realize

    n = len(pv)
    plan_pv = pv if pv_plan is None else pv_plan
    parts = {k: [] for k in KEYS}
    parts["export_plan"] = []
    soc = p.soc_init * p.energy_mwh
    for d in range(0, n, 24):
        sl = slice(d, min(d + 24, n))
        r = optimize(price[sl], plan_pv[sl], p, decision_prices=forecast[sl], soc_start=soc,
                     soc_end_min=p.soc_init * p.energy_mwh,
                     reserve=reserve.slice(sl) if reserve is not None else None,
                     decision_reserve=reserve_forecast.slice(sl) if reserve_forecast is not None else None)
        real = realize(r.series, pv[sl], plan_pv[sl], p, soc)
        for k in parts:
            parts[k].append(real[k])
        soc = float(real["soc"][-1])
    series = {k: np.concatenate(v) for k, v in parts.items()}
    return settle(name, series, price, p, reserve, imb=imb)
