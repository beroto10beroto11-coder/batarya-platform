"""Gerçek zamanlı dengeleme, dengesizlik ve KÜPST uzlaştırması (2026 kuralları).

Akış:
1. Gün öncesinde plan, santralin kendi üretim tahmini (KGÜP) ile yapılır.
2. Gerçek üretim plandan saparsa batarya, plana ayrılmamış gücü ve enerjisiyle sapmayı
   kapatmaya çalışır (rezerv için ayrılan pay ve enerji bandı korunur).
3. Kapatılamayan sapma dengesizlik fiyatıyla uzlaştırılır; KGÜP'ten tolerans dışı sapma
   için KÜPST ödenir.

Birim fiyatlar eptr2 kütüphanesinin 2026 mevzuat uygulamasından alınır (EPDK 14029,
14907, 14911 sayılı kararlar; RG 29.12.2025/33122 ve 19.10.2026/33405).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from bess.params import PlantParams

SOLAR, HYBRID = "solar", "plant_w_battery"


@dataclass
class Imbalance:
    """Saatlik dengesizlik ve KÜPST birim değerleri."""

    pos: np.ndarray            # pozitif dengesizlik (fazla) satış fiyatı, ₺/MWh
    neg: np.ndarray            # negatif dengesizlik (eksik) alış fiyatı, ₺/MWh
    kupst: dict[str, np.ndarray]  # kategori -> birim KÜPST, ₺/MWh
    tol: dict[str, np.ndarray]    # kategori -> tolerans oranı

    def slice(self, sl: slice) -> "Imbalance":
        return Imbalance(self.pos[sl], self.neg[sl], {k: v[sl] for k, v in self.kupst.items()},
                         {k: v[sl] for k, v in self.tol.items()})


def unit_prices(index: pd.DatetimeIndex, ptf: np.ndarray, smf: np.ndarray) -> Imbalance:
    from eptr2.util.costs import calculate_unit_price_and_costs_by_contract as unit
    from eptr2.util.costs import get_kupst_params_by_contract as kparams
    from eptr2.util.costs import get_kupst_tolerance_by_contract as ktol

    n = len(index)
    pos, neg = np.empty(n), np.empty(n)
    kupst = {SOLAR: np.empty(n), HYBRID: np.empty(n)}
    tol = {SOLAR: np.empty(n), HYBRID: np.empty(n)}
    for i, ts in enumerate(index):
        c = f"PH{ts:%y%m%d%H}"
        for cat in (SOLAR, HYBRID):
            u = unit(c, mcp=float(ptf[i]), smp=float(smf[i]), kupst_category=cat)
            kupst[cat][i] = u["unit_kupst"]
            kp = kparams(c, cat)   # 2026 öncesi dönemde kategori yok: kaynak bazlı tolerans
            tol[cat][i] = kp["tolerance"] if kp else ktol(c, source="solar")
        pos[i], neg[i] = u["pos_imb_price"], u["neg_imb_price"]
    return Imbalance(pos, neg, kupst, tol)


def realize(plan: dict, pv_act: np.ndarray, pv_plan: np.ndarray, p: PlantParams, soc_start: float,
            balance: bool = True) -> dict:
    """Planı gerçek üretimle saat saat oynatır. Dönen seride 'export_plan' ve 'imb' de vardır."""
    n = len(pv_act)
    E = p.energy_mwh
    lo, hi = p.soc_min * E, p.soc_max * E
    res_p, res_s = plan["res_pfk"], plan["res_sfk"]
    out = {k: np.zeros(n) for k in ("pv_grid", "pv_ch", "grid_ch", "dis", "curt", "soc")}
    out["res_pfk"], out["res_sfk"] = res_p.copy(), res_s.copy()
    export_plan = plan["pv_grid"] + plan["dis"] - plan["grid_ch"]
    soc = soc_start
    for t in range(n):
        res = res_p[t] + res_s[t]
        band = p.pfk_duration_h * res_p[t] + p.sfk_duration_h * res_s[t]
        b = plan["dis"][t] - plan["pv_ch"][t] - plan["grid_ch"][t]   # + deşarj, − şarj
        dev = pv_act[t] - pv_plan[t]
        if balance:
            b = b - dev   # sapmayı bataryayla karşıla
        # güç ve enerji sınırları (rezerv payı ve bandı korunur)
        cap = max(p.power_mw - res, 0.0)
        b = min(max(b, -cap), cap)
        if b > 0:
            b = min(b, max(soc - (lo + band), 0.0) * p.eff_dis)
        else:
            room = max((hi - band) - soc, 0.0) / p.eff_ch
            b = max(b, -room)
            if not p.grid_charging:
                b = max(b, -pv_act[t])
        dis, ch = max(b, 0.0), max(-b, 0.0)
        pv_ch = min(ch, pv_act[t])
        grid_ch = ch - pv_ch
        pv_left = pv_act[t] - pv_ch
        pv_grid = min(pv_left, max(p.grid_mw - dis - res, 0.0))   # rezerv için bağlantı payı korunur
        # Planlanandan fazla satmak gerekmiyorsa ve fiyat sıfırsa bile satış yapılır; kırpma yalnız bağlantı sınırında
        out["pv_grid"][t], out["pv_ch"][t], out["grid_ch"][t] = pv_grid, pv_ch, grid_ch
        out["dis"][t], out["curt"][t] = dis, pv_left - pv_grid
        soc = soc + p.eff_ch * ch - dis / p.eff_dis
        out["soc"][t] = soc
    out["export_plan"] = export_plan
    out["imb"] = out["pv_grid"] + out["dis"] - out["grid_ch"] - export_plan
    return out


def imbalance_settlement(series: dict, price: np.ndarray, imb: Imbalance, category: str) -> dict:
    """Plan (KGÜP) PTF'den, sapma dengesizlik fiyatından ödenir; tolerans dışı sapmaya KÜPST."""
    plan, d = series["export_plan"], series["imb"]
    energy_h = price * plan
    imb_h = np.where(d > 0, d * imb.pos, d * imb.neg)
    kupsm = np.maximum(np.abs(d) - imb.tol[category] * np.abs(plan), 0.0)
    kupst_h = kupsm * imb.kupst[category]
    return {"energy_tl": float(energy_h.sum()), "imbalance_tl": float(imb_h.sum()),
            # Dengesizlik maliyeti: aynı enerjiyi PTF'den satmış olmaya göre kayıp
            "imbalance_cost_tl": float(np.sum(price * d - imb_h)),
            "kupst_tl": float(kupst_h.sum()), "deviation_mwh": float(np.abs(d).sum()),
            "kupsm_mwh": float(kupsm.sum()), "hourly": energy_h + imb_h - kupst_h}
