"""Hücreler arası sapma ile arıza tespiti.

Her saat için hücre değeri, o saatteki tüm hücrelerin medyanıyla karşılaştırılır.
Sapmalar sağlam (MAD) ölçekle z-skora çevrilir; desen arıza türünü belirler:
- termal:        raf komşularına göre sıcaklık z-skoru sürekli yüksek
- ic_direnc:     regresyonla bulunan iç direnç farkı (ΔR) diğer hücrelerden çok büyük
- kendi_desarj:  dinlenme geriliminin günlük kayma eğimi diğer hücrelerden çok negatif
"""

import numpy as np

from bess.health.telemetry import Telemetry

Z_ALARM = 4.0
# Fiziksel alt sınırlar: z-skoru yüksek olsa bile bu büyüklüğün altındaki farklar alarm sayılmaz
# (saha verisinde sensörler paylaşıldığında veya hücreler çok benzer olduğunda MAD sıfıra yaklaşır)
MIN_TEMP_DELTA_C = 1.0
MIN_DR_V_PER_C = 0.02
MIN_DRIFT_V_PER_DAY = 0.0005
REST_C = 0.02   # |C-oranı| bunun altındaysa dinlenme sayılır (saha verisinde akım tam sıfır olmaz)
V_SAFE = (2.5, 3.65)   # LFP hücre güvenli gerilim aralığı (tipik üretici sınırları)
OUT_OF_RANGE_SHARE = 0.05
LABELS = {
    "gerilim_disi": "Gerilim güvenli aralığın (2,5–3,65 V) dışında: ölü hücre, derin deşarj veya ölçüm hattı arızası",
    "termal": "Isıl anomali: hücre komşularından sürekli daha sıcak",
    "ic_direnc": "İç direnç artışı: yük altında gerilim sapıyor",
    "kendi_desarj": "Kendi kendine deşarj: dinlenme gerilimi günden güne düşüyor",
}


def _robust_z(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    dev = x - np.median(x, axis=1, keepdims=True)
    mad = np.median(np.abs(dev - np.median(dev)))
    return dev / (1.4826 * mad + 1e-12), dev


def rack_relative(x: np.ndarray, cells: list[str]) -> np.ndarray:
    """Her hücreyi aynı raftaki komşularının o saatteki medyanıyla kıyaslar."""
    racks = np.array([c.split("-")[0] for c in cells])
    dev = np.empty_like(x)
    for r in np.unique(racks):
        m = racks == r
        dev[:, m] = x[:, m] - np.median(x[:, m], axis=1, keepdims=True)
    return dev


def detect_anomalies(tel: Telemetry) -> list[dict]:
    _, dv = _robust_z(tel.voltage)
    dt = rack_relative(tel.temp, tel.cells)
    zt = dt / (1.4826 * np.median(np.abs(dt - np.median(dt))) + 1e-12)
    rest = np.abs(tel.c_rate) < REST_C
    days = tel.hours[rest] / 24.0

    # Dinlenme sapmasının zamana göre eğimi (V/gün); hücreler arası sağlam z-skor
    slopes = np.polyfit(days, dv[rest, :], 1)[0]
    s_dev = slopes - np.median(slopes)
    z_slope = s_dev / (1.4826 * np.median(np.abs(s_dev)) + 1e-12)

    # İç direnç farkı (ΔR): SoC platosundaki saatlerde sapma = a + b·gün + ΔR·C-oranı regresyonu
    plateau = (tel.soc > 0.25) & (tel.soc < 0.8)
    X = np.column_stack([np.ones(plateau.sum()), tel.hours[plateau] / 24.0, tel.c_rate[plateau]])
    coef, *_ = np.linalg.lstsq(X, dv[plateau, :], rcond=None)
    d_r = coef[2]
    # Yük altında yeterli plato saati yoksa ΔR tahmin edilemez (saha verisinde sık görülür)
    if (plateau & (np.abs(tel.c_rate) >= REST_C)).sum() < 24:
        d_r = np.zeros_like(d_r)
    r_dev = d_r - np.median(d_r)
    z_r = r_dev / (1.4826 * np.median(np.abs(r_dev)) + 1e-12)

    out = []
    for i, cell in enumerate(tel.cells):
        z_temp = float(np.median(zt[:, i]))
        slope = float(slopes[i])

        kind, score = None, 0.0
        oor = float(np.mean((tel.voltage[:, i] < V_SAFE[0]) | (tel.voltage[:, i] > V_SAFE[1])))
        if oor > OUT_OF_RANGE_SHARE:
            kind, score = "gerilim_disi", 100 * oor
        elif z_temp > Z_ALARM and np.median(dt[:, i]) >= MIN_TEMP_DELTA_C:
            kind, score = "termal", z_temp
        elif z_r[i] > 2 * Z_ALARM and r_dev[i] >= MIN_DR_V_PER_C:
            kind, score = "ic_direnc", float(z_r[i])
        elif z_slope[i] < -2 * Z_ALARM and s_dev[i] <= -MIN_DRIFT_V_PER_DAY:
            kind, score = "kendi_desarj", float(-z_slope[i])
        if kind:
            out.append({
                "cell": cell,
                "type": kind,
                "label": LABELS[kind],
                "score": round(min(score, 99.0), 1),
                "severity": "yüksek" if kind == "gerilim_disi" or score > 5 * Z_ALARM else "orta",
                "detail": {
                    "out_of_range_pct": round(100 * oor, 1),
                    "temp_delta_c": round(float(np.median(dt[:, i])), 2),
                    "delta_r_mv_per_c": round(float(d_r[i]) * 1000, 1),
                    "rest_drift_mv_per_day": round(slope * 1000, 2),
                },
            })
    return sorted(out, key=lambda a: -a["score"])
