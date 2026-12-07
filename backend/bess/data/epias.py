"""EPİAŞ Şeffaflık Platformu: saatlik PTF (gün öncesi) ve SMF (dengeleme) fiyatları.

Gerçek veri için EPIAS_USERNAME ve EPIAS_PASSWORD ortam değişkenleri (veya backend/.env)
gerekir. Bilgi yoksa ya da istek başarısız olursa açıkça "ornek" diye işaretlenmiş sentetik
fiyat üretilir; bu veri karar için kullanılmamalıdır.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)
TZ = "Europe/Istanbul"
CACHE = Path(__file__).resolve().parents[2] / "cache"
PRICE_CAP = 4500.0  # Yalnız örnek veri için tavan; Kasım 2026 gerçek verisinde PTF 4.299, SMF 4.499 ₺/MWh görüldü
CHUNK_DAYS = 31     # EPİAŞ'tan veriyi aylık parçalar halinde çek
LIVE_TTL_S = 3600   # İçinde bulunulan ayın verisi bellekte bu süre tutulur
_live: dict[tuple, tuple[float, pd.DataFrame]] = {}


def _hourly_index(start: date, end: date) -> pd.DatetimeIndex:
    return pd.date_range(pd.Timestamp(start, tz=TZ), pd.Timestamp(end + timedelta(days=1), tz=TZ),
                         freq="h", inclusive="left")


def _credentials() -> tuple[str, str] | None:
    env_file = Path(__file__).resolve().parents[2] / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    u, p = os.environ.get("EPIAS_USERNAME"), os.environ.get("EPIAS_PASSWORD")
    return (u, p) if u and p else None


def _normalize(df: pd.DataFrame, candidates: list[str]) -> pd.Series:
    df = pd.DataFrame(df)
    date_col = next(c for c in df.columns if c.lower() == "date")
    val_col = next(c for c in candidates if c in df.columns)
    idx = pd.to_datetime(df[date_col])
    idx = idx.dt.tz_localize(TZ) if idx.dt.tz is None else idx.dt.tz_convert(TZ)
    return pd.Series(df[val_col].astype(float).values, index=idx)


def _call(client, key: str, s: str, e: str, tries: int = 3, **kw):
    """Geçici ağ hatalarında kısa beklemeyle yeniden dener."""
    for i in range(tries):
        try:
            return client.call(key, start_date=s, end_date=e, **kw)
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def _fetch_epias(start: date, end: date, creds: tuple[str, str]) -> pd.DataFrame:
    client = _client(creds)
    ptf_parts, smf_parts = [], []
    d = start
    while d <= end:
        e_ = min(d + timedelta(days=CHUNK_DAYS - 1), end)
        s, e = d.isoformat(), e_.isoformat()
        ptf_parts.append(_normalize(_call(client, "mcp", s, e), ["price", "mcp", "ptf"]))
        smf_parts.append(_normalize(_call(client, "smp", s, e), ["systemMarginalPrice", "smp", "smf", "price"]))
        d = e_ + timedelta(days=1)
    ptf = pd.concat(ptf_parts)
    smf = pd.concat(smf_parts)
    ptf = ptf[~ptf.index.duplicated()]
    smf = smf[~smf.index.duplicated()]
    idx = _hourly_index(start, end)
    return pd.DataFrame({"ptf": ptf.reindex(idx), "smf": smf.reindex(idx)}, index=idx)


def sample_prices(start: date, end: date, seed: int = 2026) -> pd.DataFrame:
    """Türkiye'ye benzer 'ördek eğrisi' şeklinde sentetik fiyat. Yalnızca demo içindir."""
    idx = _hourly_index(start, end)
    rng = np.random.default_rng(seed + start.toordinal())
    h = idx.hour.to_numpy()
    month = idx.month.to_numpy()
    solar_season = 0.5 + 0.5 * np.cos((month - 6) / 12 * 2 * np.pi)   # yazın 1, kışın 0
    base = 2600 + rng.normal(0, 120, len(idx))
    evening = 750 * np.exp(-((h - 20) ** 2) / 5)
    night = -350 * np.exp(-((h - 4) ** 2) / 6)
    midday = -(500 + 1500 * solar_season) * np.exp(-((h - 13) ** 2) / 7)
    daily = np.repeat(rng.normal(0, 250, len(idx) // 24 + 1), 24)[: len(idx)]
    weekend = np.where(idx.dayofweek.to_numpy() >= 5, -250, 0)
    ptf = np.clip(base + evening + night + midday + daily + weekend, 0, PRICE_CAP)
    smf = np.clip(ptf * (1 + rng.normal(0, 0.12, len(idx))), 0, PRICE_CAP)
    return pd.DataFrame({"ptf": ptf.round(2), "smf": smf.round(2)}, index=idx)


def _month_ranges(start: date, end: date):
    """[start, end] aralığını takvim aylarına böler: (ay_başı, ay_sonu, istenen_başlangıç, istenen_bitiş)."""
    d = start.replace(day=1)
    while d <= end:
        nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
        yield d, nxt - timedelta(days=1), max(d, start), min(nxt - timedelta(days=1), end)
        d = nxt


def _read_cache(f: Path) -> pd.DataFrame:
    df = pd.read_csv(f, index_col=0)
    df.index = pd.to_datetime(df.index, utc=True).tz_convert(TZ)
    return df


def _client(creds: tuple[str, str]):
    from eptr2 import EPTR2

    return EPTR2(username=creds[0], password=creds[1], use_dotenv=False)


def get_monthly(kind: str, fetch, start: date, end: date, min_coverage: float = 0.95) -> pd.DataFrame:
    """EPİAŞ serilerini ay ay önbelleğe alarak getirir.

    fetch(start, end, creds) saatlik DataFrame döner. Tamamlanmış aylar cache/{kind}_YYYY-MM.csv
    dosyasına yazılır; içinde bulunulan ay bellekte LIVE_TTL_S kadar tutulur. Hata olursa
    istisna yükselir: yedek veriye geçip geçmeme kararı çağırana aittir.
    """
    CACHE.mkdir(exist_ok=True)
    creds = _credentials()
    today = date.today()
    parts = []
    for m0, m1, s, e in _month_ranges(start, end):
        complete = m1 < today
        f = CACHE / f"{kind}_{m0:%Y-%m}.csv"
        if complete and f.exists():
            parts.append(_read_cache(f).loc[str(s):str(e)])
            continue
        key = (kind, s, e)
        if not complete and key in _live and time.time() - _live[key][0] < LIVE_TTL_S:
            parts.append(_live[key][1])
            continue
        if not creds:
            raise RuntimeError("EPİAŞ hesap bilgisi yok")
        df = fetch(m0 if complete else s, m1 if complete else e, creds)
        if df.notna().all(axis=1).mean() < min_coverage:
            raise RuntimeError(f"{kind} {m0:%Y-%m} verisi eksik")
        df = df.interpolate(limit_direction="both")
        if complete:
            df.to_csv(f)
        else:
            _live[key] = (time.time(), df)
        parts.append(df.loc[str(s):str(e)])
    return pd.concat(parts)


def get_prices(start: date, end: date) -> tuple[pd.DataFrame, str]:
    """(fiyatlar, kaynak) döner. Kaynak: 'epias' veya 'ornek'."""
    try:
        return get_monthly("epias", _fetch_epias, start, end), "epias"
    except Exception as exc:  # ağ, kimlik, eksik veri veya biçim hatası
        if _credentials():
            log.warning("EPİAŞ verisi alınamadı (%s), örnek veriye geçiliyor", exc)
        return sample_prices(start, end), "ornek"


def _fetch_reserve(start: date, end: date, creds: tuple[str, str]) -> pd.DataFrame:
    """PFK/SFK kapasite fiyatı (₺/MW·saat) ve sistemin saatlik rezerv ihtiyacı (MW)."""
    client = _client(creds)
    cols = {"pfk": ("anc-pfk", ["price"]), "sfk": ("anc-sfk", ["price"]),
            "pfk_qty": ("anc-pf-qty", ["amount"]), "sfk_qty": ("anc-sf-qty", ["amount"])}
    out = {}
    for name, (key, cand) in cols.items():
        parts = []
        d = start
        while d <= end:
            e_ = min(d + timedelta(days=CHUNK_DAYS - 1), end)
            parts.append(_normalize(_call(client, key, d.isoformat(), e_.isoformat()), cand))
            d = e_ + timedelta(days=1)
        s = pd.concat(parts)
        out[name] = s[~s.index.duplicated()]
    idx = _hourly_index(start, end)
    return pd.DataFrame({k: v.reindex(idx) for k, v in out.items()}, index=idx)


def get_reserve(start: date, end: date) -> tuple[pd.DataFrame | None, str]:
    """(rezerv verisi, kaynak). Veri alınamazsa (None, 'yok'): rezerv geliri hesaplanmaz."""
    try:
        return get_monthly("reserve", _fetch_reserve, start, end), "epias"
    except Exception as exc:
        log.warning("Rezerv verisi alınamadı (%s), rezerv kapalı", exc)
        return None, "yok"


def naive_forecast(ptf: pd.Series, days: int = 7) -> pd.Series:
    """Gün öncesi tahmin: önceki `days` günün aynı saat ortalaması (geçmiş yoksa elde olan)."""
    by_hour = ptf.groupby([ptf.index.date, ptf.index.hour]).mean().unstack()
    shifted = by_hour.shift(1).rolling(days, min_periods=1).mean()
    shifted.iloc[0] = by_hour.iloc[0].mean()  # ilk gün için düz ortalama
    vals = shifted.stack()
    vals.index = pd.DatetimeIndex([pd.Timestamp(d).tz_localize(TZ) + pd.Timedelta(hours=h) for d, h in vals.index])
    return vals.reindex(ptf.index).ffill().bfill()
