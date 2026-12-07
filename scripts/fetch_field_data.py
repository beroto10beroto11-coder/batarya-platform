"""Zenodo 13715694 saha veri setinden seçili sistemleri indirir (yalnız gereken CSV'ler).

Veri: Schaeffer vd., 28 LFP batarya sisteminin saha ölçümleri (8 seri hücre, hücre gerilimi,
4 sıcaklık sensörü, akım). Lisans: CC BY-NC 4.0 (ticari olmayan kullanım, atıf zorunlu).
https://zenodo.org/records/13715694

Zip 1,67 GB olduğu için HTTP Range istekleriyle yalnız istenen dosyalar çekilir, saatlik
ortalamaya indirgenir ve backend/cache/field/ altına yazılır.

Kullanım: python scripts/fetch_field_data.py [--list] [sistem_no ...]
"""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import httpx
import pandas as pd

URL = "https://zenodo.org/api/records/13715694/files/field_data.zip/content"
OUT = Path(__file__).resolve().parents[1] / "backend" / "cache" / "field"


class HttpFile(io.RawIOBase):
    """zipfile için Range istekleriyle okunan, aranabilir dosya."""

    def __init__(self, url: str):
        self.client = httpx.Client(follow_redirects=True, timeout=120)
        r = self.client.head(url)
        r.raise_for_status()
        self.url, self.size, self.pos = str(r.url), int(r.headers["content-length"]), 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = {0: off, 1: self.pos + off, 2: self.size + off}[whence]
        return self.pos

    def readinto(self, b):
        if self.pos >= self.size:
            return 0
        end = min(self.pos + len(b), self.size) - 1
        r = self.client.get(self.url, headers={"Range": f"bytes={self.pos}-{end}"})
        r.raise_for_status()
        data = r.content
        b[: len(data)] = data
        self.pos += len(data)
        return len(data)


def hourly(f) -> pd.DataFrame:
    df = pd.read_csv(f)
    df["Timestamp"] = pd.to_datetime(df["Timestamp"], utc=True, errors="coerce")
    df = df.dropna(subset=["Timestamp"]).set_index("Timestamp").sort_index()
    cols = [c for c in df.columns if c.startswith(("U_Cell_", "Temperature_")) or c in ("I_Battery", "SOC_Battery", "U_Battery")]
    return df[cols].apply(pd.to_numeric, errors="coerce").resample("1h").mean().dropna(how="all")


def main(argv: list[str]) -> None:
    zf = zipfile.ZipFile(io.BufferedReader(HttpFile(URL), buffer_size=1 << 20))
    infos = {i.filename: i for i in zf.infolist() if i.filename.endswith(".csv")}
    if not argv or argv[0] == "--list":
        for name, i in sorted(infos.items(), key=lambda x: x[1].compress_size):
            print(f"{name:40s} {i.compress_size / 1e6:8.1f} MB sıkıştırılmış, {i.file_size / 1e6:8.1f} MB")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    for n in argv:
        name = next(k for k in infos if k.endswith(f"data_sys_{n}.csv"))
        print("indiriliyor:", name, f"{infos[name].compress_size / 1e6:.1f} MB")
        with zf.open(name) as f:
            h = hourly(f)
        h.to_csv(OUT / f"sys_{n}.csv.gz")
        print(f"  {len(h)} saat, {h.index[0]:%Y-%m-%d} – {h.index[-1]:%Y-%m-%d}")


if __name__ == "__main__":
    main(sys.argv[1:])
