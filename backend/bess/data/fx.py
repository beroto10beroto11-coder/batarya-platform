"""TCMB gösterge kuru (USD/TRY, döviz satış). Anahtar gerektirmeyen günlük XML kullanılır."""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import date
from pathlib import Path

import httpx

log = logging.getLogger(__name__)
CACHE = Path(__file__).resolve().parents[2] / "cache"
URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
SOURCE_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
TTL_S = 6 * 3600


def usd_try() -> tuple[float, str, str]:
    """(kur, kaynak, tarih). Kaynak 'tcmb' ya da ağ yoksa son önbellek 'tcmb-onbellek'."""
    CACHE.mkdir(exist_ok=True)
    f = CACHE / "fx_usd.json"
    cached = json.loads(f.read_text()) if f.exists() else None
    if cached and time.time() - cached["fetched"] < TTL_S:
        return cached["rate"], "tcmb", cached["date"]
    try:
        r = httpx.get(URL, timeout=15)
        r.raise_for_status()
        xml = r.text
        block = re.search(r'Kod="USD".*?</Currency>', xml, re.S).group(0)
        rate = float(re.search(r"<ForexSelling>([\d.]+)</ForexSelling>", block).group(1))
        m = re.search(r'Tarih="([\d.]+)"', xml)
        day = m.group(1) if m else date.today().strftime("%d.%m.%Y")
        f.write_text(json.dumps({"rate": rate, "date": day, "fetched": time.time()}))
        return rate, "tcmb", day
    except Exception as exc:
        if cached:
            log.warning("TCMB kuru alınamadı (%s), önbellek kullanılıyor", exc)
            return cached["rate"], "tcmb-onbellek", cached["date"]
        raise
