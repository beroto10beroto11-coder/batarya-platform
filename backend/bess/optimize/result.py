from dataclasses import dataclass, field

import numpy as np

from bess.params import PlantParams

KEYS = ("pv_grid", "pv_ch", "grid_ch", "dis", "curt", "soc", "res_pfk", "res_sfk")


@dataclass
class Reserve:
    """Saatlik PFK/SFK kapasite fiyatları (₺/MW·saat) ve sistem ihtiyacı (MW), EPİAŞ."""

    pfk: np.ndarray
    sfk: np.ndarray
    pfk_qty: np.ndarray
    sfk_qty: np.ndarray

    def slice(self, sl: slice) -> "Reserve":
        return Reserve(self.pfk[sl], self.sfk[sl], self.pfk_qty[sl], self.sfk_qty[sl])

    def scaled(self, factor: float) -> "Reserve":
        return Reserve(self.pfk * factor, self.sfk * factor, self.pfk_qty, self.sfk_qty)


@dataclass
class DispatchResult:
    name: str
    series: dict[str, np.ndarray]
    revenue: float = 0.0           # Gerçek fiyatlarla piyasa geliri (TL)
    deg_cost: float = 0.0          # Yıpranma maliyeti (TL)
    extra: dict = field(default_factory=dict)

    @property
    def net(self) -> float:
        return self.revenue - self.deg_cost


def reserve_hourly(series: dict, reserve: "Reserve | None", p: PlantParams) -> np.ndarray:
    """Saatlik rezerv kapasite geliri (gerçekleşen fiyat × doygunluk çarpanı)."""
    if reserve is None:
        return np.zeros(len(series["soc"]))
    return p.reserve_price_factor * (reserve.pfk * series["res_pfk"] + reserve.sfk * series["res_sfk"])


def settle(name: str, series: dict, price: np.ndarray, p: PlantParams,
           reserve: "Reserve | None" = None, imb=None, category: str = "plant_w_battery") -> DispatchResult:
    """Gerçek PTF, PFK/SFK fiyatları ve (verilirse) dengesizlik/KÜPST kurallarıyla uzlaştırır."""
    n = len(price)
    series.setdefault("res_pfk", np.zeros(n))
    series.setdefault("res_sfk", np.zeros(n))
    series["res"] = series["res_pfk"] + series["res_sfk"]
    export = series["pv_grid"] + series["dis"] - series["grid_ch"]
    series.setdefault("export_plan", export.copy())
    series.setdefault("imb", export - series["export_plan"])
    reserve_h = reserve_hourly(series, reserve, p)
    reserve = float(reserve_h.sum())
    deg = float(p.deg_cost_tl_per_mwh * series["dis"].sum())
    if imb is None:
        energy_h = price * export
        extra = {"energy_tl": float(energy_h.sum()), "imbalance_cost_tl": 0.0, "kupst_tl": 0.0,
                 "hourly": energy_h}
    else:
        from bess.optimize.imbalance import imbalance_settlement

        extra = imbalance_settlement(series, price, imb, category)
    extra["hourly"] = extra["hourly"] + reserve_h     # saatlik toplam gelir (yıpranma hariç)
    revenue = float(extra["hourly"].sum())
    extra["reserve_tl"] = reserve
    return DispatchResult(name=name, series=series, revenue=revenue, deg_cost=deg, extra=extra)


def empty_series(n: int) -> dict[str, np.ndarray]:
    return {k: np.zeros(n) for k in KEYS}
