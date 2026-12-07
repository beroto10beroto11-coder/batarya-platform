"""Kullanılabilir ve geri kazanılabilir enerji (raf bazında).

Seri bağlı bir rafta deşarj ilk boşalan hücrede, şarj ilk dolan hücrede durur. Bu yüzden
hücreler arası SoC dağılımı (dengesizlik) ve en zayıf hücrenin kapasitesi, rafın gerçekte
kullanabildiği enerjiyi sınırlar.

- Kullanılabilir enerji: bugünkü dengesizlik ve kapasitelerle çekilebilecek enerji
- Geri kazanılabilir: hücreler dengelenirse (balancing) geri gelecek kısım
- Kalıcı kayıp: en zayıf hücrenin kapasite kaybı (hücre/modül değişimi gerekir)

Tahmin yalnız ölçülen veriden yapılır: dinlenme gerilimi OCV eğrisinden SoC'ye çevrilir,
her hücrenin şarj sırasında ne kadar SoC kazandığı kapasitesini verir (seri dizide akım ortak).
"""

import numpy as np

from bess.health.telemetry import Telemetry, _ocv_lfp

SOC_LO, SOC_HI = 0.05, 0.95
_GRID = np.linspace(0, 1, 4001)
_OCV = _ocv_lfp(_GRID)


def voltage_to_soc(v: np.ndarray) -> np.ndarray:
    return np.interp(v, _OCV, _GRID)


def estimate_cells(tel: Telemetry) -> dict:
    """Hücre başına son SoC ve göreli kapasite tahmini."""
    rest = np.abs(tel.c_rate) < 1e-9
    soc_est = voltage_to_soc(tel.voltage)
    # Her şarj bloğunun hemen öncesi ve hemen sonrası dinlenme saatleri
    starts = np.nonzero((tel.c_rate > 0) & np.r_[True, tel.c_rate[:-1] <= 0])[0]
    caps = []
    for s in starts:
        before = s - 1
        after = s + np.argmax(tel.c_rate[s:] <= 0)
        if before < 0 or not rest[before] or not rest[after]:
            continue
        pack_gain = float(np.sum(tel.c_rate[s:after]))
        cell_gain = soc_est[after] - soc_est[before]
        caps.append(pack_gain / np.maximum(cell_gain, 1e-3))
    capacity = np.median(np.array(caps), axis=0)
    last_rest = np.nonzero(rest)[0][-1]
    return {"soc": soc_est[last_rest], "capacity": capacity}


def rack_energy(tel: Telemetry, energy_mwh: float) -> dict:
    est = estimate_cells(tel)
    racks = np.array([c.split("-")[0] for c in tel.cells])
    names = list(dict.fromkeys(racks))
    per_rack_mwh = energy_mwh / len(names)
    window = SOC_HI - SOC_LO
    out = []
    for r in names:
        m = racks == r
        soc, cap = est["soc"][m], est["capacity"][m]
        # Bugün: deşarj payı + şarj payı, ikisi de ilk sınıra ulaşan hücreyle sınırlı
        usable = np.min(cap * np.clip(soc - SOC_LO, 0, None)) + np.min(cap * np.clip(SOC_HI - soc, 0, None))
        balanced = np.min(cap) * window
        out.append({
            "rack": str(r),
            "usable_mwh": round(float(usable / window * per_rack_mwh), 2),
            "recoverable_mwh": round(float(max(balanced - usable, 0) / window * per_rack_mwh), 2),
            "fade_mwh": round(float((1 - np.min(cap)) * per_rack_mwh), 2),
            "soc_spread_pct": round(float(np.ptp(soc) * 100), 1),
            "min_capacity_pct": round(float(np.min(cap) * 100), 1),
            "weakest_cell": tel.cells[int(np.nonzero(m)[0][np.argmin(cap)])],
        })
    total = {
        "nominal_mwh": round(energy_mwh, 1),
        "usable_mwh": round(sum(x["usable_mwh"] for x in out), 2),
        "recoverable_mwh": round(sum(x["recoverable_mwh"] for x in out), 2),
        "fade_mwh": round(sum(x["fade_mwh"] for x in out), 2),
    }
    return {"racks": out, "total": total}
