"""PVGIS (AB Ortak Araştırma Merkezi) ile saatlik GES üretim profili.

1 kWp için tipik bir yılın (2020) saatlik üretimi alınır, istenen tarihlere gün-saat
eşleşmesiyle taşınır. Ağ yoksa basit açık gökyüzü modeline düşülür.
"""

from __future__ import annotations

import logging
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

log = logging.getLogger(__name__)
TZ = "Europe/Istanbul"
CACHE = Path(__file__).resolve().parents[2] / "cache"
URL = "https://re.jrc.ec.europa.eu/api/v5_3/seriescalc"
REF_YEAR = 2020


def _fetch_profile(lat: float, lon: float) -> pd.DataFrame:
    params = dict(lat=lat, lon=lon, peakpower=1, loss=14, angle=30, aspect=0,
                  startyear=REF_YEAR, endyear=REF_YEAR, pvcalculation=1, outputformat="json")
    r = httpx.get(URL, params=params, timeout=60)
    r.raise_for_status()
    rows = r.json()["outputs"]["hourly"]
    idx = pd.to_datetime([x["time"] for x in rows], format="%Y%m%d:%H%M", utc=True).floor("h")
    # W (1 kWp için) -> MW/MWp; T2m: 2 m hava sıcaklığı (°C)
    return pd.DataFrame({"p": [x["P"] / 1000.0 for x in rows], "t2m": [x["T2m"] for x in rows]},
                        index=idx.tz_convert(TZ))


def _lookup(index: pd.DatetimeIndex, lat: float, lon: float, col: str) -> np.ndarray:
    """Referans yılın (ay, gün, saat) değerlerini istenen saatlere taşır."""
    CACHE.mkdir(exist_ok=True)
    cache_file = CACHE / f"pvgis_v2_{lat:.2f}_{lon:.2f}.csv"
    if cache_file.exists():
        df = pd.read_csv(cache_file, index_col=0)
        df.index = pd.to_datetime(df.index, utc=True).tz_convert(TZ)
    else:
        df = _fetch_profile(lat, lon)
        df.to_csv(cache_file)
    s = df[col]
    key = pd.MultiIndex.from_arrays([s.index.month, s.index.day, s.index.hour])
    lookup = pd.Series(s.values, index=key).groupby(level=[0, 1, 2]).mean()
    want = pd.MultiIndex.from_arrays([index.month, index.day, index.hour])
    return lookup.reindex(want).to_numpy()


def get_temperature(index: pd.DatetimeIndex, lat: float, lon: float) -> tuple[np.ndarray | None, str]:
    """Saatlik ortam sıcaklığı (°C), PVGIS referans yılı (2020). Alınamazsa (None, 'yok')."""
    try:
        v = pd.Series(_lookup(index, lat, lon, "t2m")).interpolate(limit_direction="both").to_numpy()
        return v, "pvgis"
    except Exception as exc:
        log.warning("PVGIS sıcaklığı alınamadı (%s)", exc)
        return None, "yok"


def _clear_sky(idx: pd.DatetimeIndex, lat: float) -> np.ndarray:
    doy = idx.dayofyear.to_numpy()
    hour = idx.hour.to_numpy() + 0.5
    decl = np.radians(23.44) * np.sin(2 * np.pi * (284 + doy) / 365)
    ha = np.radians(15 * (hour - 12.5))  # Türkiye saatinde güneş öğlesi ~12:30
    phi = np.radians(lat)
    elev = np.sin(phi) * np.sin(decl) + np.cos(phi) * np.cos(decl) * np.cos(ha)
    return np.clip(elev, 0, None) * 0.8


def get_pv_profile(index: pd.DatetimeIndex, lat: float, lon: float) -> tuple[np.ndarray, str]:
    """`index` saatleri için MW/MWp üretim katsayısı ve kaynak ('pvgis' | 'model')."""
    try:
        vals = _lookup(index, lat, lon, "p")
        return np.nan_to_num(vals, nan=0.0), "pvgis"
    except Exception as exc:
        log.warning("PVGIS alınamadı (%s), basit modele geçiliyor", exc)
        return _clear_sky(index, lat), "model"
