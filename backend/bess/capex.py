"""Yatırım bedeli: yayınlanmış anket değerleri ($/kWh) × TCMB kuru.

Değerler anahtar teslim batarya sistemi (konteyner, PCS, montaj) içindir; Türkiye'ye özgü
ek kalemler (gümrük, şebeke bağlantısı) ayrı satırda ve kaynağı yoksa varsayım olarak durur.
"""

from __future__ import annotations

from bess.data.fx import SOURCE_URL as FX_URL, usd_try

BNEF_URL = "https://www.energy-storage.news/behind-the-numbers-bnef-finds-40-year-on-year-drop-in-bess-costs"
EMBER_URL = "https://ember-energy.org/latest-insights/how-cheap-is-battery-storage/"

PRESETS = {
    "bnef_cin": {"label": "Çin ortalaması (BNEF 2025)", "usd_per_kwh": 73.0, "url": BNEF_URL},
    "bnef_kuresel": {"label": "Küresel ortalama (BNEF 2025)", "usd_per_kwh": 117.0, "url": BNEF_URL},
    "ember_proje": {"label": "Proje toplamı, Çin/ABD dışı (Ember, Ekim 2025)", "usd_per_kwh": 125.0, "url": EMBER_URL},
    "bnef_avrupa": {"label": "Avrupa ortalaması (BNEF 2025)", "usd_per_kwh": 177.0, "url": BNEF_URL},
}
DEFAULT_PRESET = "ember_proje"
# Türkiye'ye özgü ek kalemler; kaynak bulunana kadar varsayım (oran, sistem bedeline göre)
TR_ADDER_SHARE = 0.10


def capex(preset: str = DEFAULT_PRESET, usd_per_kwh: float | None = None,
          tr_adder_share: float = TR_ADDER_SHARE) -> dict:
    """₺/MWh yatırım bedeli ve hesabın dökümü."""
    rate, fx_src, fx_date = usd_try()
    base = PRESETS[preset]
    usd = usd_per_kwh if usd_per_kwh is not None else base["usd_per_kwh"]
    tl_per_mwh = usd * 1000 * rate * (1 + tr_adder_share)
    return {
        "preset": preset, "label": base["label"] if usd_per_kwh is None else "Elle girilen",
        "usd_per_kwh": usd, "usd_try": rate, "fx_date": fx_date, "fx_source": fx_src,
        "tr_adder_share": tr_adder_share, "tl_per_mwh": round(tl_per_mwh),
        "url": base["url"] if usd_per_kwh is None else None, "fx_url": FX_URL,
    }


# Yıpranma maliyeti türetimi için tipik işletme koşulu (BLAST-Lite döngü yaşlanma terimi)
REF_DOD, REF_CRATE, REF_TEMP_C = 0.9, 0.25, 25.0


def pack_cycle_life(dod: float = REF_DOD, crate: float = REF_CRATE, temp_c: float = REF_TEMP_C) -> float:
    """BLAST-Lite döngü terimiyle %20 kayba kadar eşdeğer tam döngü (paket)."""
    import numpy as np
    from bess.health.aging import BLAST_P as p, EOL_SOH, PACK_LIFE_FACTOR

    tk = temp_c + 273.15
    k = (p["p4"] + p["p5"] * dod + p["p6"] * crate) * (np.exp(p["p7"] / tk) + np.exp(-p["p8"] / tk))
    return float(((1 - EOL_SOH) / k) ** (1 / p["pcyc"]) * PACK_LIFE_FACTOR)


def derived_deg_cost(capex_tl_per_mwh: float) -> dict:
    """Deşarj edilen her MWh'nin yıpranma maliyeti = yatırım bedeli ÷ ömür boyu döngü sayısı."""
    efc = pack_cycle_life()
    return {"tl_per_mwh": round(capex_tl_per_mwh / efc), "pack_efc": round(efc),
            "capex_tl_per_mwh": round(capex_tl_per_mwh)}
