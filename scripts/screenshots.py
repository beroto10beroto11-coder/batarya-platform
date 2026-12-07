"""Sunum için panel ekran görüntülerini alır. Önce backend'i çalıştırın (http://localhost:8000).

Kullanım: python3 scripts/screenshots.py [çıktı_klasörü]
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "docs" / "screens")
OUT.mkdir(parents=True, exist_ok=True)

SHOTS = [
    # (dosya, sekme, seçici, sıra)
    ("genel.png", "Genel bakış", "main", None),
    ("plan.png", "Şarj planı", ".panel", 0),
    ("gelir_kartlar.png", "Gelir", ".cards", 0),
    ("gelir_odunlesim.png", "Gelir", ".grid2 .panel", 1),
    ("saglik_raflar.png", "Batarya sağlığı", ".panel", 0),
    ("saglik_enerji_alarm.png", "Batarya sağlığı", ".grid2", 0),
    ("saglik_hucre.png", "Batarya sağlığı", ".grid2", 1),
    ("garanti.png", "Garanti", ".panel", 0),
    ("gorevler.png", "Görevler", ".kanban", 0),
    ("yatirim.png", "Yatırım", ".panel", 0),
    ("yatirim_modeller.png", "Yatırım", ".panel", 1),
    ("kaynaklar.png", "Veri kaynakları", ".panel", 0),
    # Gerçek saha verisi (Zenodo): sağlık sekmesinde kaynak değiştirilir
    ("saha_raflar.png", "SAHA", ".panel", 0),
    ("saha_dagilim_alarm.png", "SAHA", ".grid2", 0),
    ("saha_hucre.png", "SAHA", ".grid2", 1),
]

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2, color_scheme="light")
    pg.goto("http://localhost:8000/")
    pg.wait_for_selector(".tile", timeout=60000)
    pg.wait_for_timeout(1200)
    saha = False
    for name, tab, sel, idx in SHOTS:
        if tab == "SAHA":
            pg.get_by_role("tab", name="Batarya sağlığı").click()
            if not saha:
                pg.get_by_role("button", name="Gerçek saha verisi").click()
                pg.wait_for_selector("text=Zenodo 13715694", timeout=60000)
                saha = True
        else:
            pg.get_by_role("tab", name=tab).click()
        if tab == "Yatırım":
            pg.wait_for_selector("table[data-ready]", timeout=60000)
        pg.wait_for_timeout(1800)
        loc = pg.locator(sel) if idx is None else pg.locator(sel).nth(idx)
        loc.first.screenshot(path=str(OUT / name), animations="disabled")
        print("ok", name)
    b.close()
