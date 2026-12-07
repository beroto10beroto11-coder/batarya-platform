"""Garanti takibi: işletme verisini LFP BESS garanti şartlarıyla karşılaştırır.

Araştırma sonucu (Aralık 2026): büyük üreticilerin (Sungrow PowerTitan 2.0, BYD MC Cube-T,
Huawei LUNA2000, CATL TENER) kamuya açık datasheet'leri döngü ömrü ve garanti şartı
YAYINLAMIYOR; bunlar projeye özel sözleşmede belirleniyor. Bu yüzden döngü/SoC/hücre
sıcaklığı limitleri varsayımdır ve gerçek sözleşmeden girilmelidir. Konteyner çalışma
sıcaklığı üst sınırı Sungrow PowerTitan 2.0 datasheet'inden alınmıştır (−30…50 °C,
45 °C üstünde güç düşürme).
"""

from dataclasses import asdict, dataclass

import numpy as np

from bess.health.telemetry import Telemetry


TERMS_NOTE = ("Döngü, SoC ve hücre sıcaklığı limitleri varsayım: üreticiler bunları datasheet'te yayınlamıyor, "
              "projeye özel sözleşmede belirleniyor. Konteyner ortam sıcaklığı sınırı (45 °C, güç düşürme başlangıcı) "
              "Sungrow PowerTitan 2.0 datasheet'inden.")
TERMS_URL = "https://uk.sungrowpower.com/upload/file/20240307/EN_DS_ST5015kWh-2500kW-2h_1250kW-4h_Datasheet.pdf"


@dataclass
class WarrantyTerms:
    term_years: int = 15
    max_efc_per_year: float = 365.0         # Yılda en fazla 365 eşdeğer tam döngü
    max_total_efc: float = 6000.0           # Garanti süresi boyunca toplam döngü
    max_c_rate: float = 1.0
    max_cell_temp_c: float = 40.0
    max_avg_cell_temp_c: float = 30.0       # Hücre başına ortalama sıcaklık
    max_avg_soc: float = 0.70               # Yüksek SoC'de bekletme sınırı
    guaranteed_soh_at_end: float = 0.70


def _status(used: float) -> str:
    if used > 1.0:
        return "İhlal"
    if used > 0.8:
        return "Yaklaşıyor"
    return "Uygun"


def check(series: dict, energy_mwh: float, power_mw: float, hours: int, tel: Telemetry,
          eol_year: float | None, terms: WarrantyTerms | None = None) -> dict:
    w = terms or WarrantyTerms()
    scale = 8760 / hours
    efc_year = float(series["dis"].sum()) / energy_mwh * scale
    charge = series["pv_ch"] + series["grid_ch"]
    c_rate = float(max(charge.max(), series["dis"].max())) / energy_mwh
    avg_soc = float(np.mean(series["soc"])) / energy_mwh
    max_temp = float(tel.temp.max())
    cell_avg = tel.temp.mean(axis=0)
    hottest = int(np.argmax(cell_avg))
    years_to_total = w.max_total_efc / efc_year if efc_year > 0 else None

    items = [
        {"name": "Yıllık döngü", "value": round(efc_year), "limit": w.max_efc_per_year, "unit": "EFC/yıl",
         "used": efc_year / w.max_efc_per_year},
        {"name": "Toplam döngü (garanti süresinde)", "value": round(efc_year * w.term_years),
         "limit": w.max_total_efc, "unit": "EFC", "used": efc_year * w.term_years / w.max_total_efc,
         "forecast": None if years_to_total is None else (
             f"Bu tempoyla garanti süresinde dolmaz (limit ~{years_to_total:.0f} yılda dolar)" if years_to_total > w.term_years
             else f"Bu tempoyla {years_to_total:.1f} yılda dolar".replace(".", ","))},
        {"name": "Maksimum C-oranı", "value": round(c_rate, 2), "limit": w.max_c_rate, "unit": "C",
         "used": c_rate / w.max_c_rate},
        {"name": "Ortalama SoC", "value": round(avg_soc * 100), "limit": w.max_avg_soc * 100, "unit": "%",
         "used": avg_soc / w.max_avg_soc},
        {"name": "En yüksek hücre sıcaklığı", "value": round(max_temp, 1), "limit": w.max_cell_temp_c, "unit": "°C",
         "used": max_temp / w.max_cell_temp_c},
        {"name": f"Hücre ortalama sıcaklığı (en sıcak: {tel.cells[hottest]})", "value": round(float(cell_avg[hottest]), 1),
         "limit": w.max_avg_cell_temp_c, "unit": "°C", "used": float(cell_avg[hottest]) / w.max_avg_cell_temp_c},
    ]
    if eol_year is not None:
        # SoH %80'e eol_year'da iniyorsa garanti sonu SoH'u kabaca doğrusal tahmin
        soh_end = 1 - 0.2 * w.term_years / eol_year
        items.append({"name": f"{w.term_years}. yıl sonu SoH", "value": round(soh_end * 100), "unit": "%",
                      "limit": w.guaranteed_soh_at_end * 100,
                      "used": (1 - soh_end) / (1 - w.guaranteed_soh_at_end)})
    for it in items:
        it["status"] = _status(it["used"])
        it["used_pct"] = round(it.pop("used") * 100)
    return {"terms": asdict(w), "items": items, "terms_note": TERMS_NOTE, "terms_url": TERMS_URL,
            "breaches": sum(i["status"] == "İhlal" for i in items),
            "warnings": sum(i["status"] == "Yaklaşıyor" for i in items)}
