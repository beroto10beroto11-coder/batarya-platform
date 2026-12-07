"""Raf güvenlik skoru ve öncelikli alarmlar (kök neden + önerilen aksiyon + ticari etki)."""

from bess.health.energy import SOC_HI, SOC_LO

PENALTY = {"gerilim_disi": 60, "kendi_desarj": 45, "termal": 35, "ic_direnc": 20}

PLAYBOOK = {
    "gerilim_disi": {
        "category": "Güvenlik",
        "level": "Kritik",
        "title": "Hücre gerilimi güvenli aralığın dışında",
        "root_cause": "Aşırı derin deşarj, ölü hücre veya kopuk gerilim ölçüm hattı. Derin deşarjdan sonra şarj, bakır çözünmesi ve iç kısa devre riski taşır.",
        "action": "Rafı şarja kapatın; ölçüm hattını ve hücreyi multimetreyle doğrulayın. Gerilim gerçekse modülü değiştirin, yeniden şarj etmeyin.",
    },
    "kendi_desarj": {
        "category": "Güvenlik",
        "level": "Kritik",
        "title": "Hücre kendi kendine boşalıyor",
        "root_cause": "Olası iç kısa devre veya ayırıcı (separator) hasarı. Isıl kaçak riski taşır.",
        "action": "Rafı düşük SoC'de tutun, 48 saat içinde modülü izole edip kapasite ve izolasyon testi yapın; modül değişimini planlayın.",
    },
    "termal": {
        "category": "Güvenlik",
        "level": "Yüksek",
        "title": "Hücre komşularından sıcak çalışıyor",
        "root_cause": "Soğutma hava akışının engellenmesi, fan/HVAC arızası veya modül bağlantı direnci.",
        "action": "Termal kamera ile modülü kontrol edin, HVAC filtre ve fanları temizleyin; sorun sürerse rafın gücünü sınırlayın.",
    },
    "ic_direnc": {
        "category": "Performans",
        "level": "Orta",
        "title": "Hücrenin iç direnci yükselmiş",
        "root_cause": "Bara cıvatası gevşemesi (bağlantı direnci) veya hücrenin hızlı yaşlanması.",
        "action": "Bir sonraki bakımda bara cıvatalarının torkunu kontrol edin ve modül empedansını ölçün.",
    },
}
def tr(x: float, d: int = 2) -> str:
    """Türkçe ondalık: 0.53 -> "0,53"."""
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",").replace(" ", ".").rstrip("0").rstrip(",") if d else f"{x:,.0f}".replace(",", ".")


LEVEL_ORDER = {"Kritik": 0, "Yüksek": 1, "Orta": 2, "Bilgi": 3}


def level_of(score: float) -> str:
    if score >= 85:
        return "Normal"
    if score >= 70:
        return "İzle"
    if score >= 50:
        return "Uyarı"
    return "Kritik"


def rack_scores(anomalies: list[dict], energy: dict) -> list[dict]:
    out = []
    for r in energy["racks"]:
        rack_anoms = [a for a in anomalies if a["cell"].startswith(r["rack"] + "-")]
        score = 100.0 - sum(PENALTY[a["type"]] for a in rack_anoms)
        if r["soc_spread_pct"] > 5:
            score -= 10
        score = max(score, 0.0)
        out.append({
            "rack": r["rack"], "score": round(score), "level": level_of(score),
            "issues": [a["type"] for a in rack_anoms],
        })
    return out


def build_alerts(anomalies: list[dict], energy: dict, value_tl_per_mwh_year: float) -> list[dict]:
    """value_tl_per_mwh_year: 1 MWh kapasitenin yıllık getirdiği net değer (simülasyondan)."""
    racks = {r["rack"]: r for r in energy["racks"]}
    alerts = []
    for a in anomalies:
        rack = a["cell"].split("-")[0]
        pb = PLAYBOOK[a["type"]]
        rack_mwh = racks[rack]["usable_mwh"]
        # Ticari etki: güvenlik arızasında raf devre dışı kalırsa kaybedilecek yıllık değer;
        # iç direnç için ~%2 verim kaybı varsayımı.
        share = 1.0 if pb["category"] == "Güvenlik" else 0.02
        alerts.append({
            "id": f"{a['type']}:{a['cell']}",
            "asset": a["cell"], "rack": rack, **pb,
            "evidence": a["label"], "score": a["score"],
            "impact_tl_per_year": round(rack_mwh * share * value_tl_per_mwh_year),
        })
    for r in energy["racks"]:
        if r["recoverable_mwh"] >= 0.25:
            alerts.append({
                "id": f"dengeleme:{r['rack']}", "asset": r["rack"], "rack": r["rack"],
                "category": "Performans", "level": "Orta",
                "title": "Hücre dengesizliği enerji kaybettiriyor",
                "root_cause": f"Raftaki hücreler arasında %{tr(r['soc_spread_pct'], 1)} SoC farkı var; seri dizide ilk dolan/boşalan hücre rafı durduruyor.",
                "action": f"BMS ile tam dengeleme (balancing) döngüsü çalıştırın; {tr(r['recoverable_mwh'])} MWh geri kazanılır.",
                "evidence": f"Kullanılabilir {tr(r['usable_mwh'])} MWh, dengelenirse +{tr(r['recoverable_mwh'])} MWh",
                "score": None,
                "impact_tl_per_year": round(r["recoverable_mwh"] * value_tl_per_mwh_year),
            })
    return sorted(alerts, key=lambda x: (LEVEL_ORDER[x["level"]], -x["impact_tl_per_year"]))


__all__ = ["rack_scores", "build_alerts", "level_of", "SOC_LO", "SOC_HI"]
