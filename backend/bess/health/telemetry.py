"""Sentetik hücre telemetrisi: 8 raf × 24 hücre, saatlik gerilim/sıcaklık/akım.

Gerçek BMS verisi gelene kadar analitiği denemek için. Üç hücre bilerek bozuk üretilir.
"""

from dataclasses import dataclass

import numpy as np

RACKS, CELLS_PER_RACK = 8, 24

IMBALANCED_RACK = "R4"  # Hücre SoC'leri dağılmış raf: dengeleme ile enerji geri kazanılabilir

# Hücre kimliği -> arıza türü
FAULTY_CELLS = {
    "R2-C07": "ic_direnc",     # İç direnç artışı: yük altında gerilim sapıyor
    "R5-C15": "kendi_desarj",  # Kendi kendine deşarj: dinlenmede gerilim günden güne düşüyor
    "R7-C21": "termal",        # Isıl sorun: komşularından sürekli sıcak
}


@dataclass
class Telemetry:
    cells: list[str]
    hours: np.ndarray        # (T,) saat indeksi
    c_rate: np.ndarray       # (T,) + şarj / − deşarj
    voltage: np.ndarray      # (T, N) V
    temp: np.ndarray         # (T, N) °C
    soc: np.ndarray          # (T,) paket SoC
    capacity: np.ndarray     # (N,) gerçek göreli kapasite (yalnız test/doğrulama için; analitik kullanmaz)


def cell_ids() -> list[str]:
    return [f"R{r + 1}-C{c + 1:02d}" for r in range(RACKS) for c in range(CELLS_PER_RACK)]


def _ocv_lfp(soc: np.ndarray) -> np.ndarray:
    # LFP'nin düz platosu + uçlarda dikleşme
    return 3.20 + 0.12 * soc + 0.08 * np.tanh((soc - 0.95) * 25) + 0.15 * np.tanh((soc - 0.05) * 25) - 0.15


def _daily_profile(days: int) -> tuple[np.ndarray, np.ndarray]:
    """Öğlen şarj, akşam deşarj, gece dinlenme."""
    c = np.zeros(24 * days)
    for d in range(days):
        b = 24 * d
        c[b + 9:b + 14] = 0.16     # 5 saatte %80 şarj
        c[b + 18:b + 22] = -0.20   # 4 saatte %80 deşarj
    soc = 0.10 + np.cumsum(c)
    return c, np.clip(soc, 0, 1)


def generate_telemetry(days: int = 14, seed: int = 42) -> Telemetry:
    rng = np.random.default_rng(seed)
    ids = cell_ids()
    n = len(ids)
    c_rate, soc = _daily_profile(days)
    T = len(c_rate)
    t_days = np.arange(T) / 24.0

    r_eff = 0.10 * (1 + rng.normal(0, 0.04, n))       # V / C
    soc_off = rng.normal(0, 0.005, n)                  # hücreler arası küçük dengesizlik
    capacity = 0.975 + rng.normal(0, 0.006, n)         # ~%2,5 yaşlanmış, küçük üretim farkı
    rack = np.repeat(np.arange(RACKS), CELLS_PER_RACK)
    imb = rack == int(IMBALANCED_RACK[1:]) - 1
    soc_off[imb] = rng.uniform(-0.04, 0.04, imb.sum())
    rack_temp = rng.normal(0, 0.6, RACKS)[rack]

    idx = {cid: i for i, cid in enumerate(ids)}
    r_eff[idx["R2-C07"]] *= 2.5
    drift = np.zeros(n)
    drift[idx["R5-C15"]] = -0.010                      # SoC/gün

    pack_delta = (soc - soc[0])[:, None] / capacity[None, :]
    cell_soc = np.clip(soc[0] + soc_off[None, :] + pack_delta + drift[None, :] * t_days[:, None], 0, 1)
    voltage = _ocv_lfp(cell_soc) + c_rate[:, None] * r_eff[None, :] + rng.normal(0, 0.002, (T, n))

    ambient = 24 + 4 * np.sin(2 * np.pi * (np.arange(T) % 24 - 9) / 24)
    joule = 18 * (c_rate[:, None] ** 2) * (r_eff[None, :] / 0.10)  # I²R ısınması
    temp = ambient[:, None] + 2 + joule + rack_temp[None, :] + rng.normal(0, 0.3, (T, n))
    temp[:, idx["R7-C21"]] += 6.0

    return Telemetry(cells=ids, hours=np.arange(T), c_rate=c_rate, voltage=voltage, temp=temp, soc=soc,
                     capacity=capacity)
