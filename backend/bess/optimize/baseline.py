"""Karşılaştırma stratejileri: bataryasız ve basit saat kuralı."""

import numpy as np

from bess.optimize.result import DispatchResult, empty_series, settle
from bess.params import PlantParams

CHARGE_HOURS = range(9, 16)      # Öğlen GES fazlasıyla şarj
DISCHARGE_HOURS = range(17, 23)  # Akşam pikinde deşarj


def no_battery(price: np.ndarray, pv: np.ndarray, p: PlantParams) -> DispatchResult:
    s = empty_series(len(pv))
    s["pv_grid"] = np.minimum(pv, p.grid_mw)
    s["curt"] = pv - s["pv_grid"]
    s["soc"][:] = p.soc_init * p.energy_mwh
    res = settle("Bataryasız", s, price, p)
    res.deg_cost = 0.0
    return res


def rule_based(price: np.ndarray, pv: np.ndarray, p: PlantParams, start_hour: int = 0) -> DispatchResult:
    n = len(pv)
    s = empty_series(n)
    lo, hi = p.soc_min * p.energy_mwh, p.soc_max * p.energy_mwh
    soc = p.soc_init * p.energy_mwh
    for t in range(n):
        hour = (start_hour + t) % 24
        pv_t = pv[t]
        if hour in CHARGE_HOURS:
            room = (hi - soc) / p.eff_ch
            ch = min(pv_t, p.power_mw, max(room, 0.0))
            s["pv_ch"][t] = ch
            soc += ch * p.eff_ch
            pv_t -= ch
        elif hour in DISCHARGE_HOURS:
            avail = (soc - lo) * p.eff_dis
            dis = min(p.power_mw, max(avail, 0.0), max(p.grid_mw - min(pv_t, p.grid_mw), 0.0))
            s["dis"][t] = dis
            soc -= dis / p.eff_dis
        s["pv_grid"][t] = min(pv_t, p.grid_mw - s["dis"][t])
        s["curt"][t] = pv_t - s["pv_grid"][t]
        s["soc"][t] = soc
    return settle("Basit kural", s, price, p)
