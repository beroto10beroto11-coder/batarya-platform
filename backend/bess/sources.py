"""Girdi kaynakları kaydı: her sayının nereden geldiğini ve ne kadar güvenilir olduğunu gösterir.

Etiketler:
- "gercek"     : ölçülmüş/gerçekleşmiş veri, API'den otomatik çekilir (EPİAŞ, TCMB, PVGIS)
- "kaynakli"   : yayınlanmış bir rapor, makale veya mevzuattan alınmış değer
- "varsayim"   : kaynağı bulunamamış, kullanıcının değiştirebileceği değer
"""

from __future__ import annotations

from bess import capex as capex_mod
from bess.data.generation import PLANT_NAME
from bess.health import aging

EPIAS_URL = "https://seffaflik.epias.com.tr"
PVGIS_URL = "https://re.jrc.ec.europa.eu/pvg_tools/en/"
BLAST_URL = "https://github.com/NatLabRockies/BLAST-Lite"
BLAST_PAPER = "https://doi.org/10.1016/j.est.2023.109042"
TEIAS_STORAGE_URL = "https://webim.teias.gov.tr/file/40d3161d-5221-44ea-b380-2197ab795f9c"
YHY_URL = "https://www.mevzuat.gov.tr/MevzuatMetin/yonetmelik/7.5.24112.doc"
DUY_2026_URL = "https://www.resmigazete.gov.tr/eskiler/2025/12/20251229-1.htm"
KUPST_2026_URL = "https://www.resmigazete.gov.tr/eskiler/2026/10/20261019-9.pdf"
TEIAS_TARIFF_URL = "https://www.teias.gov.tr/duyurular/2026-yili-sistem-kullanim-ve-sistem-isletim-tarifeleri"

KINDS = ("gercek", "kaynakli", "varsayim")


def _row(key, label, value, unit, kind, source, url=None, period=None, note=None):
    assert kind in KINDS
    return {"key": key, "label": label, "value": value, "unit": unit, "kind": kind,
            "source": source, "url": url, "period": period, "note": note}


def registry(scn, inp: dict, cap: dict | None = None) -> list[dict]:
    src = inp["sources"]
    period = f'{inp["start"]:%d.%m.%Y}–{inp["end"]:%d.%m.%Y}'
    real_prices = src["prices"] == "epias"
    rows = [
        _row("ptf", "Gün öncesi fiyatı (PTF)", "saatlik", "₺/MWh",
             "gercek" if real_prices else "varsayim",
             "EPİAŞ Şeffaflık Platformu" if real_prices else "Sentetik örnek (EPİAŞ'a bağlanılamadı)",
             EPIAS_URL if real_prices else None, period),
        _row("smf", "Sistem marjinal fiyatı (SMF)", "saatlik", "₺/MWh",
             "gercek" if real_prices else "varsayim", "EPİAŞ Şeffaflık Platformu", EPIAS_URL, period),
        _row("forecast", "Fiyat tahmini", "son 7 günün aynı saati", "", "gercek",
             "Yalnız geçmiş EPİAŞ verisinden (geleceği görmez)", EPIAS_URL, period),
    ]
    if src["pv"] == "santral":
        rows.append(_row("pv", "GES üretim profili", PLANT_NAME, "MW/MW", "gercek",
                         "EPİAŞ gerçek zamanlı üretim, santral bazında; AC tepe güce (800 MW) bölünmüş",
                         EPIAS_URL, period))
    else:
        rows.append(_row("pv", "GES üretim profili", "PVGIS 2020 referans yılı", "MW/MWp",
                         "kaynakli" if src["pv"] == "pvgis" else "varsayim", "AB JRC PVGIS", PVGIS_URL))
    if src.get("kgup") == "epias":
        rows += [
            _row("kgup", "Üretim tahmini (KGÜP)", PLANT_NAME, "MW/MW", "gercek",
                 "EPİAŞ kesinleşmiş gün öncesi üretim planı, aynı santral", EPIAS_URL, period),
            _row("imbalance", "Dengesizlik fiyatı ve KÜPST", "2026 kuralları", "₺/MWh", "kaynakli",
                 "DUY md. 110 (RG 29.12.2025) ve EPDK 14907/14911 (RG 19.10.2026), eptr2 uygulaması",
                 KUPST_2026_URL),
        ]
    else:
        rows.append(_row("imbalance", "Dengesizlik ve KÜPST", "hesaplanmıyor", "", "varsayim",
                         "KGÜP yok: üretimin önceden tam bilindiği varsayılıyor"))
    if src.get("reserve") == "epias":
        rows += [
            _row("pfk", "PFK kapasite fiyatı ve sistem ihtiyacı", "saatlik", "₺/MW·saat, MW", "gercek",
                 "EPİAŞ yan hizmetler", EPIAS_URL, period),
            _row("sfk", "SFK kapasite fiyatı ve sistem ihtiyacı", "saatlik", "₺/MW·saat, MW", "gercek",
                 "EPİAŞ yan hizmetler", EPIAS_URL, period),
        ]
    rows += [
        _row("reserve_rules", "Rezerv teknik kuralları", "PFK ≥1,25 h, SFK ≥2,25 h, ≥30 MW, aynı saatte tek ürün",
             "", "kaynakli", "TEİAŞ Depolama Yan Hizmet Teknik Kriterleri (30.12.2024); Yan Hizmetler Yönetmeliği",
             TEIAS_STORAGE_URL),
        _row("reserve_share", "Tek tesisin alabileceği rezerv payı", scn.reserve_share, "oran",
             "varsayim", "Piyasa derinliği sınırı; sistem ihtiyacının oranı"),
        _row("reserve_price_factor", "Rezerv fiyat çarpanı (doygunluk senaryosu)", scn.reserve_price_factor,
             "×", "varsayim" if scn.reserve_price_factor != 1 else "gercek",
             "1 = gerçekleşen fiyat; <1 = yeni depolama girişiyle fiyat düşüşü senaryosu", EPIAS_URL),
        _row("temperature", "Ortam sıcaklığı", "saatlik", "°C",
             "kaynakli" if src.get("temperature") == "pvgis" else "varsayim",
             "PVGIS 2020 referans yılı (T2m)", PVGIS_URL),
        _row("hvac", "Konteyner iklimlendirme bandı", f"{aging.HVAC_BAND_C[0]:.0f}–{aging.HVAC_BAND_C[1]:.0f}",
             "°C", "varsayim", "Hücre sıcaklığı ortam sıcaklığının bu banda kırpılmasıyla bulunur"),
        _row("aging", "Yaşlanma modeli", "LFP-Gr 250Ah prizmatik", "", "kaynakli",
             "NREL BLAST-Lite (Gasper vd. 2023, ticari hücre laboratuvar verisi)", BLAST_URL),
        _row("pack_factor", "Paket / hücre ömür oranı", aging.PACK_LIFE_FACTOR, "×", "kaynakli",
             "BLAST-Lite dokümanı: paket ömrü hücreden %20–30 kısa (orta değer)", BLAST_URL),
    ]
    c = cap or capex_mod.capex(scn.capex_preset)
    rows += [
        _row("capex", "Batarya yatırım bedeli", c["usd_per_kwh"], "$/kWh", "kaynakli", c["label"], c["url"]),
        _row("fx", "USD/TRY kuru", c["usd_try"], "₺", "gercek", f'TCMB döviz satış, {c["fx_date"]}', c["fx_url"]),
        _row("tr_adder", "Türkiye ek kalemleri (gümrük, bağlantı)", c["tr_adder_share"], "oran", "varsayim",
             "Kaynak bulunamadı; sistem bedelinin oranı"),
    ]
    rows.append(_row("fees", "İletim/piyasa işletim ücretleri (şebekeden şarj)", 0, "₺/MWh", "varsayim",
                     "Doğrulanamadı: 2026 TEİAŞ tarife tabloları ve depolamaya uygulanıp uygulanmadığı bulunamadı",
                     TEIAS_TARIFF_URL))
    if scn.deg_cost_tl_per_mwh is None:
        d = capex_mod.derived_deg_cost(c["tl_per_mwh"])
        rows.append(_row("deg_cost", "Yıpranma maliyeti", d["tl_per_mwh"], "₺/MWh", "kaynakli",
                         f'Yatırım bedeli ÷ {d["pack_efc"]} döngü (BLAST-Lite döngü ömrü)', BLAST_URL))
    else:
        rows.append(_row("deg_cost", "Yıpranma maliyeti", scn.deg_cost_tl_per_mwh, "₺/MWh", "varsayim",
                         "Kullanıcı tarafından elle girildi"))
    return rows


def summary(rows: list[dict]) -> dict:
    n = len(rows)
    counts = {k: sum(r["kind"] == k for r in rows) for k in KINDS}
    return {"total": n, **counts, "real_share_pct": round(100 * (counts["gercek"] + counts["kaynakli"]) / n)}
