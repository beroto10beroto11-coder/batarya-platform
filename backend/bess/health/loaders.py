"""Gerçek saha telemetrisi yükleyicileri.

1) Zenodo 13715694 (Schaeffer vd.): 28 LFP sistemin saha ölçümleri; her sistem 8 seri hücre,
   hücre başına gerilim, 4 sıcaklık sensörü (her biri iki hücreyi ölçer), paket akımı ve SoC.
   Sistemler garanti kapsamında üreticiye iade edilmiştir: veri bilerek sorunlu ünitelere
   yatkındır. Lisans CC BY-NC 4.0. İndirme: scripts/fetch_field_data.py
   https://zenodo.org/records/13715694

2) Ortak CSV şeması (pilot saha verisi için): zaman, raf, hücre, gerilim_v, sicaklik_c, akim_c
   (akım C-oranı olarak; + şarj, − deşarj) ve paket SoC (0–1).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from bess.health.telemetry import Telemetry

FIELD_DIR = Path(__file__).resolve().parents[2] / "cache" / "field"
FIELD_URL = "https://zenodo.org/records/13715694"
NOMINAL_AH = 160.0   # veri seti açıklaması: ~160 Ah, 8s LFP


def available_systems() -> list[int]:
    return sorted(int(f.name.split("_")[1].split(".")[0]) for f in FIELD_DIR.glob("sys_*.csv.gz"))


def load_field_system(n: int, max_days: int | None = None) -> Telemetry:
    df = pd.read_csv(FIELD_DIR / f"sys_{n}.csv.gz", index_col=0, parse_dates=True)
    vcols = [f"U_Cell_{k}" for k in range(1, 9)]
    df = df.dropna(subset=vcols + ["I_Battery", "SOC_Battery"])
    if max_days:
        df = df.loc[df.index >= df.index[-1] - pd.Timedelta(days=max_days)]
    tcols = [f"Temperature_{(k - 1) // 2 + 1}" for k in range(1, 9)]
    temp = df[tcols].ffill().bfill().to_numpy()
    hours = ((df.index - df.index[0]) / pd.Timedelta(hours=1)).to_numpy()
    cells = [f"S{n}-C{k}" for k in range(1, 9)]
    return Telemetry(
        cells=cells, hours=hours,
        c_rate=(df["I_Battery"] / NOMINAL_AH).to_numpy(),
        voltage=df[vcols].to_numpy(), temp=temp,
        soc=(df["SOC_Battery"] / 100).clip(0, 1).to_numpy(),
        capacity=np.full(8, np.nan),
    )


def load_csv(path: str | Path) -> list[Telemetry]:
    """Ortak şemadaki CSV'yi raf başına Telemetry listesine çevirir."""
    df = pd.read_csv(path, parse_dates=["zaman"])
    out = []
    for rack, g in df.groupby("raf"):
        v = g.pivot_table(index="zaman", columns="hucre", values="gerilim_v")
        t = g.pivot_table(index="zaman", columns="hucre", values="sicaklik_c").reindex_like(v)
        meta = g.groupby("zaman")[["akim_c", "soc"]].mean().reindex(v.index)
        hours = ((v.index - v.index[0]) / pd.Timedelta(hours=1)).to_numpy()
        out.append(Telemetry(cells=[f"{rack}-{c}" for c in v.columns], hours=hours,
                             c_rate=meta["akim_c"].to_numpy(), voltage=v.to_numpy(), temp=t.to_numpy(),
                             soc=meta["soc"].to_numpy(), capacity=np.full(v.shape[1], np.nan)))
    return out
