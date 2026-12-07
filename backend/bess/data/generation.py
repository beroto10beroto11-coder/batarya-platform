"""Gerçek GES üretimi: EPİAŞ gerçek zamanlı üretim (rt-gen), santral bazında.

Konya Karapınar YEKA-1 (MEKE) GES'in saatlik üretimi alınır ve santralin AC tepe gücüne
bölünerek 0–1 arası bir katsayıya çevrilir. Senaryodaki `pv_mw` ile çarpılınca aynı yerde,
aynı saatlerde, gerçek bulut ve kırpma etkileriyle çalışan bir santral elde edilir.

Tepe güç olarak yıllık saatlik üretimin %99,5 yüzdeliği kullanılır (EPİAŞ listesinde kurulu
güç alanı yok). Bu, santralin inverter/bağlantı sınırına yakın bir değerdir.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

import numpy as np
import pandas as pd

from bess.data.epias import CHUNK_DAYS, _call, _client, _hourly_index, _normalize, get_monthly

log = logging.getLogger(__name__)

PLANT_ID = 2798
ORG_ID, UEVCB_ID = 14842, 3223150   # KALYON GÜNEŞ ENERJİSİ / KARAPINAR YEKA-1 GES_400 kV (KGÜP için)
PLANT_NAME = "Karapınar YEKA-1 MEKE GES (Konya)"
# 03.12.2025–02.12.2026 saatlik üretiminin %99,5 yüzdeliği (MW); scripts ile yeniden hesaplanabilir
PLANT_PEAK_MW = 800.0  # ölçülen: 799,8 MW (en yüksek saat 811 MW)


def _fetch_gen(start: date, end: date, creds: tuple[str, str]) -> pd.DataFrame:
    client = _client(creds)
    parts = []
    d = start
    while d <= end:
        e_ = min(d + timedelta(days=CHUNK_DAYS - 1), end)
        df = _call(client, "rt-gen", d.isoformat(), e_.isoformat(), pp_id=str(PLANT_ID))
        parts.append(_normalize(df, ["sun"]))
        d = e_ + timedelta(days=1)
    s = pd.concat(parts)
    s = s[~s.index.duplicated()]
    return pd.DataFrame({"mw": s.reindex(_hourly_index(start, end))})


def get_plant_profile(index: pd.DatetimeIndex) -> np.ndarray:
    """`index` saatleri için 0–1 üretim katsayısı. Veri alınamazsa istisna yükselir."""
    start, end = index[0].date(), index[-1].date()
    mw = get_monthly(f"gen{PLANT_ID}", _fetch_gen, start, end)["mw"].reindex(index)
    if mw.isna().mean() > 0.05:
        raise RuntimeError("santral üretim verisi eksik")
    peak = PLANT_PEAK_MW or float(np.nanpercentile(mw, 99.5))
    return np.clip(mw.fillna(0).to_numpy() / peak, 0, 1)


def _fetch_kgup(start: date, end: date, creds: tuple[str, str]) -> pd.DataFrame:
    client = _client(creds)
    parts = []
    d = start
    while d <= end:
        e_ = min(d + timedelta(days=CHUNK_DAYS - 1), end)
        df = _call(client, "kgup", d.isoformat(), e_.isoformat(), region="TR1",
                   org_id=str(ORG_ID), uevcb_id=str(UEVCB_ID))
        parts.append(_normalize(df, ["toplam", "gunes"]))
        d = e_ + timedelta(days=1)
    s = pd.concat(parts)
    s = s[~s.index.duplicated()]
    return pd.DataFrame({"mw": s.reindex(_hourly_index(start, end))})


def get_plan_profile(index: pd.DatetimeIndex) -> np.ndarray:
    """Aynı santralin gün öncesi üretim planı (KGÜP), aynı tepe güce bölünmüş 0–1 katsayı."""
    start, end = index[0].date(), index[-1].date()
    mw = get_monthly(f"kgup{UEVCB_ID}", _fetch_kgup, start, end)["mw"].reindex(index)
    if mw.isna().mean() > 0.05:
        raise RuntimeError("KGÜP verisi eksik")
    return np.clip(mw.fillna(0).to_numpy() / PLANT_PEAK_MW, 0, 1)
