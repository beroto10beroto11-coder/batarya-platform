# Batarya Platformu (prototip)

> Durum: çalışan prototip; araştırma-geliştirme sürüyor.

Depolamalı GES/RES tesisleri için **piyasa optimizasyonu + batarya sağlığı analitiği**.
Entrix/Furo (ticaret) ve TWAICE (sağlık) yaklaşımlarını tek panelde birleştirir: optimizasyon,
bataryanın yıpranma maliyetini bilerek şarj/deşarj kararı verir.

## Ne yapıyor?
| Sekme | İçerik | İlham aldığımız ürün |
|---|---|---|
| Genel bakış | KPI kutuları (₺/MW·yıl, yakalama oranı, döngü/gün, gidiş-dönüş verimi, alış→satış fiyatı, saha güvenlik skoru), piyasa bazlı gelir, günlük net katkı | enspired müşteri panosu |
| Gelir | Strateji karşılaştırması, yıpranma maliyeti ↔ gelir ↔ ömür ödünleşimi | enspired / volytica (yıpranmayı bilen optimizasyon) |
| Şarj planı | Saatlik fiyat (gerçek + tahmin), GES, şarj/deşarj, PFK rezervi, SoC | Entrix / enspired (GÖP + frekans hizmeti istifleme) |
| Yatırım | Sanal batarya: 0,5–4 saatlik boyutlarda gelir, geri ödeme, iç verim oranı; tam piyasa / taban / tolling gelir modelleri (P10/P50/P90) | Furo (virtual battery), enspired (gelir modelleri) |
| Batarya sağlığı | Raf güvenlik skoru, kullanılabilir / geri kazanılabilir enerji, kök neden + aksiyon + TL etkili alarmlar, raftan hücreye iniş, SoH projeksiyonu | ACCURE (safety score, alerts), TWAICE (usable / recoverable energy) |
| Garanti | Döngü, C-oranı, SoC, sıcaklık, SoH limitlerine göre kullanım ve ihlal tahmini | TWAICE / ACCURE Warranty Tracker |
| Görevler | Alarmdan otomatik açılan Kanban kartları, sorumlu, son tarih, not ve geçmiş | ACCURE Tasks |

Ayrıca: saatlik planın CSV olarak indirilmesi ve yazdırılabilir rapor.

Arka planda:
- **Veri:** EPİAŞ'tan saatlik PTF/SMF (hesap varsa), PVGIS'ten konuma göre saatlik GES üretimi.
- **Optimizasyon:** HiGHS ile doğrusal programlama; GÖP arbitrajı + PFK rezervi, yıpranma maliyeti amaçta.
- **Sağlık:** Takvim + rainflow döngü yaşlanması; hücre kapasitesi ve SoC dinlenme geriliminden (OCV) tahmin edilir; ısıl, iç direnç ve kendi kendine deşarj arızası tespiti.

## Çalıştırma
```bash
# Backend (Python 3.12+). Sistem pip'i ile kurulum:
python3 -m venv --without-pip .venv
pip3 --python .venv/bin/python install fastapi uvicorn pandas numpy highspy rainflow httpx pytest eptr2

# Arayüzü derle (backend onu / adresinden sunar)
cd frontend && npm install && npm run build && cd ..

cd backend && ../.venv/bin/python -m uvicorn api:app --port 8000
# http://localhost:8000
```
Geliştirirken: `uvicorn api:app --reload` + `cd frontend && npm run dev` (http://localhost:5173).

Testler: `cd backend && ../.venv/bin/python -m pytest`

## Gerçek EPİAŞ verisi
`backend/.env.example` dosyasını `backend/.env` olarak kopyalayıp EPİAŞ şeffaflık hesabınızı girin.
Hesap yoksa panelin üstünde **"Örnek veri"** uyarısı görünür; bu sentetik fiyatlarla çıkan
rakamlar karar için kullanılmamalıdır. Varsayılan dönem son 365 gündür. Tamamlanmış aylar
`backend/cache/epias_YYYY-MM.csv` olarak saklanır; içinde bulunulan ay 1 saat bellekte tutulur.
İlk yükleme ~45 sn, sonrası birkaç saniye sürer.

Sunum ekran görüntüleri: backend çalışırken `python3 scripts/screenshots.py` → `docs/screens/`.

### Bir yıllık gerçek veriyle bulgular (03.12.2025–02.12.2026, 50 MW GES + 50 MW/55 MWh)
Üretim: Karapınar YEKA-1 GES'in gerçek saatlik üretimi (EPİAŞ) 50 MW'a ölçeklendi. Plan, aynı santralin
gün öncesi üretim planıyla (KGÜP) yapılır; sapma 2026 dengesizlik ve KÜPST kurallarıyla uzlaştırılır.
Yıpranma maliyeti türetilmiş: 1.627 ₺/MWh (Ember $125/kWh × TCMB kuru ÷ BLAST-Lite 4.302 döngü).

| Senaryo (tahminli optimizasyon) | Yıllık net katkı (bataryasıza göre) | Döngü/yıl |
|---|---|---|
| Yalnız enerji arbitrajı (rezerv kapalı) | +0,5 M₺ | 269 |
| Basit kural (öğlen şarj, akşam satış) | −17,3 M₺ | 278 |
| Arbitraj + PFK/SFK, gerçekleşen rezerv fiyatı | +632,7 M₺ | 49 |
| Arbitraj + PFK/SFK, rezerv fiyatı −%60 | +233,4 M₺ | 76 |

- Rezerv fiyatları 2025–26'da çok yüksek: PFK ortalama 1.795, SFK 2.814 ₺/MW·saat. Sistem ihtiyacı ise ~390 MW PFK
  ve ~980 MW SFK; ~2 GW depolama yatırım aşamasında. Bu gelir kalıcı değil, "ilk girenin penceresi".
- Yalnız arbitraj yapan batarya, gerçek yıpranma maliyeti ve dengesizlik/KÜPST hesaba katılınca neredeyse sıfır kazandırıyor.
- Batarya, KGÜP sapmasını kapatarak dengesizlik maliyetini düşürür; ancak depolamalı santralin KÜPST toleransı
  daha dar (%5, güneşte %8) ve katsayısı daha yüksek (0,10).

### Gerçek saha telemetrisi
`python scripts/fetch_field_data.py 28 25 26 24 3 27 23 12` Zenodo 13715694 veri setinden (CC BY-NC 4.0,
garanti iadesi 28 LFP sistem) seçili sistemleri HTTP Range ile indirir. Sağlık sekmesinde "Gerçek saha verisi"
seçilince 8 sistemde: 3 ölü hücre / kopuk ölçüm hattı (S23-C5, S23-C7, S27-C7), S23'te derin deşarj, S3-C7'de
kendi kendine boşalma tespit edilir.

## Veri kaynakları
Arayüzdeki "Veri kaynakları" sekmesi her girdinin kaynağını, dönemini ve türünü (gerçek / kaynaklı / varsayım) listeler.

| Girdi | Kaynak |
|---|---|
| PTF, SMF, PFK/SFK fiyat ve ihtiyaç, santral üretimi, KGÜP | EPİAŞ Şeffaflık Platformu (eptr2) |
| Dengesizlik ve KÜPST | DUY md. 110 (RG 29.12.2025), EPDK 14907/14911 (RG 19.10.2026), eptr2 uygulaması |
| Rezerv teknik kuralları | TEİAŞ Depolama Yan Hizmet Teknik Kriterleri (30.12.2024), Yan Hizmetler Yönetmeliği |
| Yaşlanma | NREL BLAST-Lite Lfp_Gr_250AhPrismatic (BSD-3), Gasper vd. 2023 |
| Yatırım bedeli | BNEF 2025 anketi, Ember (Ekim 2025); kur: TCMB günlük XML |
| Sıcaklık | PVGIS 2020 referans yılı |

## Varsayımlar ve sınırlar
- Kalan varsayımlar: tek tesisin rezerv pazar payı (%10), konteyner iklimlendirme bandı (20–30 °C),
  Türkiye ek kalemleri (%10), şebekeden şarjda iletim/piyasa ücreti (bulunamadı, 0).
- SFK aktivasyon enerjisinin uzlaştırması ve rezerv aktivasyonunun batarya yıpranmasına etkisi modellenmedi.
- Garanti limitleri projeye özeldir; üreticiler datasheet'te yayınlamıyor. Konteyner sıcaklık sınırı Sungrow datasheet'inden.
- Gelir modeli oranları (%5 ücret, %65 taban, %80 tolling) ve yıllık belirsizlik (σ=0,25) varsayımdır.
- Sentetik telemetri yalnız etiketli doğrulama (bilinen 3 arıza) için kullanılır.

## Yapı
```
backend/bess/data/       epias.py (PTF/SMF/rezerv), generation.py (santral üretimi, KGÜP), pvgis.py, fx.py (TCMB)
backend/bess/optimize/   dispatch.py (HiGHS LP/MIP), imbalance.py (dengesizlik, KÜPST), baseline.py
backend/bess/health/     aging.py (BLAST-Lite), telemetry.py, loaders.py (saha verisi), anomaly.py
backend/bess/capex.py    yatırım bedeli ve türetilmiş yıpranma maliyeti
backend/bess/sources.py  girdi kaynakları kaydı
backend/bess/service.py  senaryo + ödünleşim
backend/api.py           FastAPI
frontend/src/            React + ECharts panel (Gelir, Şarj planı, Batarya sağlığı)
```

Batarya, santralin KGÜP sapmasını 17,4 → 8,0 GWh/yıl, dengesizlik maliyetini 11,6 → 5,4 M₺/yıl indiriyor.
Etkileşimli sunum: https://beroto10beroto11-coder.github.io/batarya-sunum/ (solda uygulama ekranları, sağda anlatım;
kaynak: https://github.com/beroto10beroto11-coder/batarya-sunum).
