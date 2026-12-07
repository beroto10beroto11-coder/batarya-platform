"""Performans KPI'ları, gelir modelleri (tam piyasa / tolling / taban garanti) ve boyutlandırma."""

from __future__ import annotations

import numpy as np

from bess.optimize.result import DispatchResult, Reserve, reserve_hourly
from bess.params import PlantParams

# Gelir modeli varsayımları (sözleşmeye göre değişir)
OPTIMIZER_FEE = 0.05      # Tam piyasa: optimizasyon ücreti, gelirin %5'i
TOLLING_SHARE = 0.80      # Tolling: beklenen (P50) gelirin %80'i sabit ödenir
FLOOR_SHARE = 0.65        # Taban: P50'nin %65'i garanti
FLOOR_UPSIDE = 0.70       # Tabanın üstündeki gelirin %70'i yatırımcıya
YEAR_SIGMA = 0.25         # Yıldan yıla fiyat seviyesi/oynaklık belirsizliği (log-normal varsayım)


def hourly_net(r: DispatchResult, price: np.ndarray, p: PlantParams, reserve: Reserve | None = None) -> np.ndarray:
    return r.extra["hourly"] - p.deg_cost_tl_per_mwh * r.series["dis"]


def daily_uplift(r: DispatchResult, base: DispatchResult, price: np.ndarray, p: PlantParams,
                 reserve: Reserve | None = None) -> np.ndarray:
    diff = hourly_net(r, price, p, reserve) - hourly_net(base, price, p, reserve)
    days = len(diff) // 24
    return diff[: days * 24].reshape(days, 24).sum(axis=1)


def kpis(main: DispatchResult, perfect: DispatchResult, base: DispatchResult, price: np.ndarray,
         p: PlantParams) -> dict:
    hours = len(price)
    s = main.series
    charged = float((s["pv_ch"] + s["grid_ch"]).sum())
    dis = float(s["dis"].sum())
    d_soc = float(s["soc"][-1] - p.soc_init * p.energy_mwh)
    rte = dis / (charged - d_soc / p.eff_ch) if charged > 1e-6 else None
    up_main = main.revenue - base.revenue
    up_perfect = perfect.revenue - base.revenue
    ch_mask = (s["pv_ch"] + s["grid_ch"]) > 1e-3
    dis_mask = s["dis"] > 1e-3
    buy = float(np.average(price[ch_mask], weights=(s["pv_ch"] + s["grid_ch"])[ch_mask])) if ch_mask.any() else None
    sell = float(np.average(price[dis_mask], weights=s["dis"][dis_mask])) if dis_mask.any() else None
    energy_up = main.extra.get("energy_tl", main.revenue) - base.extra.get("energy_tl", base.revenue)
    return {
        "capture_rate_pct": round(100 * up_main / up_perfect, 1) if up_perfect > 0 else None,
        "tl_per_mw_year": round((main.net - base.net) * 8760 / hours / p.power_mw),
        "cycles_per_day": round(dis / p.energy_mwh / (hours / 24), 2),
        "rte_pct": None if rte is None else round(100 * rte, 1),
        "avg_charge_price": None if buy is None else round(buy),
        "avg_discharge_price": None if sell is None else round(sell),
        "revenue_by_market": [
            {"market": "GÖP arbitrajı (enerji kaydırma)", "tl": round(energy_up)},
            {"market": "PFK/SFK rezervi (frekans)", "tl": round(main.extra.get("reserve_tl", 0.0))},
            {"market": "Dengesizlik maliyeti farkı", "tl": -round(main.extra.get("imbalance_cost_tl", 0.0) - base.extra.get("imbalance_cost_tl", 0.0))},
            {"market": "KÜPST farkı", "tl": -round(main.extra.get("kupst_tl", 0.0) - base.extra.get("kupst_tl", 0.0))},
            {"market": "Yıpranma maliyeti", "tl": -round(main.deg_cost)},
        ],
    }


def revenue_models(daily: np.ndarray, seed: int = 7, n: int = 4000) -> dict:
    """Günlük net katkıdan yeniden örnekleme ile yıllık dağılım ve sözleşme modelleri.

    Günleri bağımsız çekmek yıllık riski olduğundan küçük gösterir; bu yüzden her yıla bir
    piyasa rejimi çarpanı (log-normal, σ=YEAR_SIGMA) uygulanır.
    """
    rng = np.random.default_rng(seed)
    regime = rng.lognormal(-YEAR_SIGMA ** 2 / 2, YEAR_SIGMA, n)
    annual = rng.choice(daily, size=(n, 365), replace=True).sum(axis=1) * regime
    p50 = float(np.percentile(annual, 50))
    merchant = annual * (1 - OPTIMIZER_FEE)
    tolling = np.full(n, TOLLING_SHARE * max(p50, 0))
    floor = FLOOR_SHARE * max(p50, 0)
    floored = floor + FLOOR_UPSIDE * np.clip(annual * (1 - OPTIMIZER_FEE) - floor, 0, None)

    def pct(x):
        return {k: round(float(np.percentile(x, q))) for k, q in (("p10", 10), ("p50", 50), ("p90", 90))}

    return {
        "assumptions": {"year_sigma": YEAR_SIGMA, "optimizer_fee": OPTIMIZER_FEE, "tolling_share": TOLLING_SHARE,
                        "floor_share": FLOOR_SHARE, "floor_upside": FLOOR_UPSIDE},
        "models": [
            {"name": "Tam piyasa", "desc": "Tüm piyasa geliri yatırımcıda, optimizasyon ücreti %5.",
             "downside": "Yok", "upside": "Tam", "risk": "Yüksek", **pct(merchant)},
            {"name": "Taban + paylaşım", "desc": "P50'nin %65'i garanti, üstünün %70'i yatırımcıda.",
             "downside": "Var", "upside": "Kısmi", "risk": "Orta", **pct(floored)},
            {"name": "Tolling (sabit ücret)", "desc": "Optimizasyoncu P50'nin %80'ini sabit öder, piyasa riskini üstlenir.",
             "downside": "Tam", "upside": "Yok", "risk": "Düşük", **pct(tolling)},
        ],
    }


def irr(cashflows: list[float]) -> float | None:
    """İç verim oranı (ikiye bölme)."""
    def npv(r):
        return sum(c / (1 + r) ** i for i, c in enumerate(cashflows))
    lo, hi = -0.99, 5.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def investment(annual_net: float, energy_mwh: float, capex_tl_per_mwh: float, life_years: float,
               opex_share: float = 0.015) -> dict:
    capex = energy_mwh * capex_tl_per_mwh
    opex = capex * opex_share
    years = int(min(max(life_years, 1), 20))
    # Kapasite azaldıkça gelir de azalır: 1. yıl %100 -> ömür sonu ~%80
    flows = [-capex] + [(annual_net * (1 - 0.2 * (y - 1) / max(years, 1))) - opex for y in range(1, years + 1)]
    cum, payback = -capex, None
    for y, f in enumerate(flows[1:], start=1):
        if cum + f >= 0 and payback is None:
            payback = y - 1 + (-cum) / f if f > 0 else None
        cum += f
    r = irr(flows)
    return {
        "capex_tl": round(capex), "opex_tl_per_year": round(opex),
        "payback_years": None if payback is None else round(payback, 1),
        "irr_pct": None if r is None else round(100 * r, 1),
        "life_years": years,
    }
