"""LFP yaşlanma modelleri.

1) `project_soh` (varsayılan): NREL BLAST-Lite "Lfp_Gr_250AhPrismatic" modeli.
   Büyük format (>250 Ah) ticari LFP prizmatik hücrelerin laboratuvar yaşlanma verisine fit
   edilmiştir (Gasper vd., J. Energy Storage 2023, doi:10.1016/j.est.2023.109042).
   Denklemler ve katsayılar BLAST-Lite kaynak kodundan aktarılmıştır (BSD-3-Clause,
   Copyright (c) 2023 Alliance for Energy Innovation, LLC;
   https://github.com/NatLabRockies/BLAST-Lite). Model hücre içindir; dokümantasyondaki
   "paket ömrü hücre ömründen %20–30 kısa" kuralı PACK_LIFE_FACTOR ile uygulanır.

2) `AgingModel`: hızlı yarı ampirik model (eğitsel karşılaştırma ve birim testleri için).
"""

from dataclasses import dataclass

import numpy as np
import rainflow

HOURS_PER_YEAR = 8760.0
EOL_SOH = 0.80


@dataclass
class AgingModel:
    k_cal: float = 0.018      # 25°C, %50 SoC'de 1. yıl sonunda ~%1,8 kayıp
    soc_stress: float = 0.8   # Ortalama SoC 0,5'ten her 0,1 sapmada %8 ek takvim yaşlanması
    k_cyc: float = 0.2 / 7000  # Tam derinlikte ~7000 döngüde %20 kayıp
    beta: float = 1.3

    def calendar_loss(self, years: np.ndarray | float, soc_mean: float) -> np.ndarray:
        f = max(1.0 + self.soc_stress * (soc_mean - 0.5), 0.2)
        return self.k_cal * f * np.sqrt(np.maximum(years, 0.0))

    def _cycles(self, soc: np.ndarray):
        soc = np.asarray(soc, dtype=float)
        if len(soc) < 3 or np.ptp(soc) < 1e-9:
            return []
        return list(rainflow.extract_cycles(soc))  # (aralık, ortalama, sayı, i_başlangıç, i_bitiş)

    def cycle_loss(self, soc: np.ndarray) -> float:
        return float(sum(c * self.k_cyc * rng ** self.beta for rng, _, c, _, _ in self._cycles(soc)))

    def soh_curve(self, soc: np.ndarray, dt_hours: float = 1.0) -> np.ndarray:
        """Zaman serisi boyunca SoH (1 = yeni)."""
        soc = np.asarray(soc, dtype=float)
        n = len(soc)
        cyc = np.zeros(n)
        for rng, _, c, _, i_end in self._cycles(soc):
            cyc[int(i_end)] += c * self.k_cyc * rng ** self.beta
        years = np.arange(1, n + 1) * dt_hours / HOURS_PER_YEAR
        return 1.0 - self.calendar_loss(years, float(soc.mean())) - np.cumsum(cyc)


# --- NREL BLAST-Lite LFP-Gr 250Ah prizmatik ---------------------------------------------
BLAST_P = {"p1": 8.37e+04, "p2": -5.21e+03, "p3": -3.56e+03, "pcal": 0.526,
           "p4": 4.38e-08, "p5": 1.55e-08, "p6": 1.68e-07, "p7": 2.19e+03, "p8": 1.55e+05,
           "pcyc": 0.828}
PACK_LIFE_FACTOR = 0.75   # paket ömrü = hücre ömrü × 0,75 (BLAST-Lite dokümanı: %20–30 kısa)
HVAC_BAND_C = (20.0, 30.0)  # konteyner iklimlendirmesi hücreyi bu bantta tutar (varsayım)


def _ua(soc: np.ndarray) -> np.ndarray:
    """Anot potansiyeli (V), Safari & Delacourt 2011; BLAST-Lite ile aynı."""
    xa = 8.5e-3 + soc * (0.78 - 8.5e-3)
    return (0.6379 + 0.5416 * np.exp(-305.5309 * xa) + 0.044 * np.tanh(-(xa - 0.1958) / 0.1088)
            - 0.1978 * np.tanh((xa - 1.0571) / 0.0854) - 0.6875 * np.tanh((xa + 0.0117) / 0.0529)
            - 0.0175 * np.tanh((xa - 0.5692) / 0.0875))


def _power_step(y0: float, dx: float, k: float, p: float) -> float:
    """y = k·x^p yörüngesinde, mevcut durumdan dx ilerleyince artış (BLAST-Lite ile aynı)."""
    if dx == 0 or k == 0:
        return 0.0
    if y0 == 0:
        return k * dx ** p
    return k * p * (y0 / k) ** ((p - 1) / p) * dx


def cell_temperature(ambient_c: np.ndarray | None, n: int) -> np.ndarray:
    if ambient_c is None:
        return np.full(n, 25.0)
    return np.clip(np.asarray(ambient_c, dtype=float), *HVAC_BAND_C)


def blast_daily_rates(soc: np.ndarray, temp_c: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Saatlik SoC ve hücre sıcaklığından günlük (takvim oranı, gün başına EFC, döngü oranı)."""
    days = len(soc) // 24
    soc = np.clip(np.asarray(soc[: days * 24], dtype=float), 0, 1).reshape(days, 24)
    tk = np.asarray(temp_c[: days * 24], dtype=float).reshape(days, 24) + 273.15
    p = BLAST_P
    kcal = (abs(p["p1"]) * np.exp(p["p2"] / tk) * np.exp(p["p3"] * _ua(soc) / tk)).mean(axis=1)
    prev = np.concatenate([[soc[0, 0]], soc[:-1, -1]])
    dsoc = np.abs(np.diff(np.column_stack([prev, soc]), axis=1))
    efc = dsoc.sum(axis=1) / 2
    dod = soc.max(axis=1) - soc.min(axis=1)
    crate = np.where(dsoc >= 1e-2, dsoc, 0).mean(axis=1)
    kcyc = ((p["p4"] + p["p5"] * dod[:, None] + p["p6"] * crate[:, None])
            * (np.exp(p["p7"] / tk) + np.exp(-p["p8"] / tk))).mean(axis=1)
    return kcal, efc, kcyc


def blast_trajectory(soc: np.ndarray, temp_c: np.ndarray, years: int) -> np.ndarray:
    """Simülasyon dönemi tekrar ederek `years` yıl boyunca günlük hücre SoH'u."""
    kcal, efc, kcyc = blast_daily_rates(soc, temp_c)
    n = len(kcal)
    q_t = q_c = 0.0
    out = np.empty(years * 365 + 1)
    out[0] = 1.0
    for d in range(years * 365):
        i = d % n
        q = 1 - q_t - q_c
        q_t += _power_step(q_t, 1.0, kcal[i], BLAST_P["pcal"])
        q_c += _power_step(q_c, efc[i] * q, kcyc[i], BLAST_P["pcyc"])
        out[d + 1] = 1 - q_t - q_c
    return out


def project_soh(soc: np.ndarray, hours: int, years: int = 20, temp_c: np.ndarray | None = None,
                energy_mwh: float | None = None, discharged_mwh: float | None = None) -> dict:
    """BLAST-Lite ile paket SoH projeksiyonu (dönem işletmesi yıllarca tekrar eder)."""
    soc = np.asarray(soc, dtype=float)
    if len(soc) < 24:
        soc = np.resize(soc, 24)
    temp = cell_temperature(temp_c, len(soc))
    cell_years = int(np.ceil(years / PACK_LIFE_FACTOR)) + 1
    cell = blast_trajectory(soc, temp, cell_years)
    t_cell = np.arange(len(cell)) / 365
    # Paket: aynı kayıp, PACK_LIFE_FACTOR kadar daha kısa sürede
    t_pack = t_cell * PACK_LIFE_FACTOR
    yearly = np.arange(years + 1)
    soh_y = np.interp(yearly, t_pack, cell)
    below = np.nonzero(cell < EOL_SOH)[0]
    eol = None
    if len(below):
        i = below[0]
        eol = float(np.interp(EOL_SOH, [cell[i], cell[i - 1]], [t_pack[i], t_pack[i - 1]]))
        if eol > years:
            eol = None
    scale = HOURS_PER_YEAR / max(hours, 1)
    efc = float(discharged_mwh * scale / energy_mwh) if energy_mwh and discharged_mwh is not None else None
    return {
        "years": yearly.tolist(),
        "soh": [round(float(v), 4) for v in soh_y],
        "eol_year": None if eol is None else round(eol, 1),
        "efc_per_year": None if efc is None else round(efc, 0),
        "model": "NREL BLAST-Lite LFP-Gr 250Ah",
        "cell_temp_mean_c": round(float(temp.mean()), 1),
    }


def project_soh_simple(soc: np.ndarray, hours: int, years: int = 20, model: AgingModel | None = None,
                       energy_mwh: float | None = None, discharged_mwh: float | None = None) -> dict:
    """Hızlı yarı ampirik modelle SoH projeksiyonu (karşılaştırma için)."""
    m = model or AgingModel()
    soc = np.asarray(soc, dtype=float)
    scale = HOURS_PER_YEAR / max(hours, 1)
    cyc_per_year = m.cycle_loss(soc) * scale
    # Yıllık noktalar + EOL'u yakalamak için ince ızgara
    fine = np.linspace(0, years, years * 12 + 1)
    soh_fine = 1.0 - m.calendar_loss(fine, float(soc.mean())) - cyc_per_year * fine
    below = np.nonzero(soh_fine < EOL_SOH)[0]
    eol = None
    if len(below):
        i = below[0]
        x0, x1, y0, y1 = fine[i - 1], fine[i], soh_fine[i - 1], soh_fine[i]
        eol = float(x0 + (y0 - EOL_SOH) * (x1 - x0) / (y0 - y1))
    yearly = np.arange(years + 1)
    soh_y = 1.0 - m.calendar_loss(yearly, float(soc.mean())) - cyc_per_year * yearly
    efc = None
    if energy_mwh and discharged_mwh is not None:
        efc = float(discharged_mwh * scale / energy_mwh)
    return {
        "years": yearly.tolist(),
        "soh": [round(float(v), 4) for v in soh_y],
        "eol_year": None if eol is None else round(eol, 1),
        "cycle_loss_per_year": round(cyc_per_year, 5),
        "efc_per_year": None if efc is None else round(efc, 0),
    }
