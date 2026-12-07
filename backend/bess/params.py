from dataclasses import dataclass, asdict

from pydantic import BaseModel


@dataclass
class PlantParams:
    """Depolamalı GES senaryosu. Güçler MW, enerjiler MWh, fiyatlar TL/MWh."""

    pv_mw: float = 50.0            # GES kurulu gücü (DC tepe)
    grid_mw: float = 50.0          # Bağlantı anlaşması gücü
    power_mw: float = 50.0         # Batarya inverter gücü
    energy_mwh: float = 55.0       # Batarya nominal enerjisi
    eff_ch: float = 0.94           # Şarj verimi (tek yön)
    eff_dis: float = 0.94          # Deşarj verimi (tek yön)
    soc_min: float = 0.05
    soc_max: float = 0.95
    soc_init: float = 0.5
    grid_charging: bool = True     # 1.1.2026 yönetmeliği: şebekeden şarja izin var
    deg_cost_tl_per_mwh: float = 1000.0  # Deşarj edilen her MWh için yıpranma maliyeti
    reserve_enabled: bool = True   # PFK/SFK kapasitesi sat (fiyatlar EPİAŞ'tan, saatlik)
    reserve_share: float = 0.10    # Tek tesisin alabileceği en fazla pay (saatlik sistem ihtiyacının oranı)
    reserve_price_factor: float = 1.0  # Doygunluk senaryosu: 1 = gerçekleşen fiyat, 0,4 = %60 düşüş
    # TEİAŞ "Elektrik Depolama Ünite/Tesislerinin Yan Hizmetlerde Kullanılmasına Dair Teknik Kriterler"
    # (30.12.2024): enerji kapasitesi (MWh) / rezerv (MW) oranı PFK'da ≥1,25, SFK'da ≥2,25; simetrik.
    pfk_ratio_h: float = 1.25
    sfk_ratio_h: float = 2.25
    reserve_min_power_mw: float = 30.0   # Aynı belge: en az 30 MW depolama gücü

    @property
    def pfk_duration_h(self) -> float:   # simetrik: her yön için oranın yarısı kadar enerji bandı
        return self.pfk_ratio_h / 2

    @property
    def sfk_duration_h(self) -> float:
        return self.sfk_ratio_h / 2

    def to_dict(self):
        return asdict(self)


class ScenarioIn(BaseModel):
    """API'den gelen senaryo."""

    start: str = ""                 # YYYY-MM-DD; boşsa son `days` gün
    days: int = 365
    lat: float = 37.87              # Konya
    lon: float = 32.48
    pv_source: str = "santral"      # "santral": EPİAŞ gerçek üretim (Karapınar), "pvgis": PVGIS modeli
    forecast_mode: bool = True      # True: gün öncesinde fiyat bilinmiyor, tahminle karar
    pv_mw: float = 50.0
    grid_mw: float = 50.0
    power_mw: float = 50.0
    energy_mwh: float = 55.0
    grid_charging: bool = True
    deg_cost_tl_per_mwh: float | None = None   # boşsa yatırım bedeli ve BLAST-Lite döngü ömründen türetilir
    capex_preset: str = "ember_proje"
    reserve_enabled: bool = True
    reserve_share: float = 0.10
    reserve_price_factor: float = 1.0

    def resolved_deg_cost(self) -> float:
        if self.deg_cost_tl_per_mwh is not None:
            return self.deg_cost_tl_per_mwh
        from bess.capex import capex, derived_deg_cost

        return float(derived_deg_cost(capex(self.capex_preset)["tl_per_mwh"])["tl_per_mwh"])

    def plant(self) -> PlantParams:
        return PlantParams(
            pv_mw=self.pv_mw,
            grid_mw=self.grid_mw,
            power_mw=self.power_mw,
            energy_mwh=self.energy_mwh,
            grid_charging=self.grid_charging,
            deg_cost_tl_per_mwh=self.resolved_deg_cost(),
            reserve_enabled=self.reserve_enabled,
            reserve_share=self.reserve_share,
            reserve_price_factor=self.reserve_price_factor,
        )
