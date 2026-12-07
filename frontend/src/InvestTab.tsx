import ReactECharts from "echarts-for-react";
import { useEffect, useState } from "react";
import { api, mtl, num } from "./api";
import { axis, baseChart, useTheme } from "./theme";
import type { Scenario, SimResult, SizingRow } from "./types";

export function InvestTab({ sim, scn }: { sim: SimResult; scn: Scenario }) {
  const t = useTheme();
  const [usd, setUsd] = useState<number | null>(null);
  const [rows, setRows] = useState<SizingRow[] | null>(null);
  const [cap, setCap] = useState<{ label: string; usd_per_kwh: number; usd_try: number; fx_date: string; tl_per_mwh: number; tr_adder_share: number; url: string | null } | null>(null);
  const [busy, setBusy] = useState(false);

  const run = () => {
    setBusy(true);
    api.sizing(scn, scn.capex_preset, usd).then((r) => { setRows(r.rows); setCap(r.capex); }).finally(() => setBusy(false));
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(run, [sim]);

  const models = sim.revenue_models?.models ?? [];
  const modelOpt = {
    ...baseChart(t),
    tooltip: { ...baseChart(t).tooltip, valueFormatter: (v: number) => mtl(v) },
    xAxis: { type: "category", data: models.map((m) => m.name), ...axis(t) },
    yAxis: { type: "value", ...axis(t, { axisLabel: { color: t["--muted"], formatter: (v: number) => mtl(v) } }) },
    series: [
      { name: "P10 (kötü yıl)", type: "bar", data: models.map((m) => m.p10), itemStyle: { color: t["--danger"], opacity: 0.75 } },
      { name: "P50 (beklenen)", type: "bar", data: models.map((m) => m.p50), itemStyle: { color: t["--c-opt"] } },
      { name: "P90 (iyi yıl)", type: "bar", data: models.map((m) => m.p90), itemStyle: { color: t["--c-upper"], opacity: 0.8 } },
    ],
  };

  const sizeOpt = rows && {
    ...baseChart(t),
    xAxis: { type: "category", data: rows.map((r) => `${r.duration_h} saat\n${num(r.energy_mwh, 0)} MWh`), ...axis(t, { axisLabel: { color: t["--muted"], lineHeight: 15 } }) },
    yAxis: [
      { type: "value", name: "Yıllık ek gelir", ...axis(t, { axisLabel: { color: t["--muted"], formatter: (v: number) => mtl(v) } }) },
      { type: "value", name: "Geri ödeme (yıl)", ...axis(t, { splitLine: { show: false } }) },
    ],
    series: [
      { name: "Yıllık ek gelir", type: "bar", data: rows.map((r) => r.annual_revenue_tl), itemStyle: { color: t["--c-opt"] },
        tooltip: { valueFormatter: (v: number) => mtl(v) } },
      { name: "Geri ödeme süresi", type: "line", yAxisIndex: 1, data: rows.map((r) => r.payback_years), symbolSize: 8,
        lineStyle: { color: t["--c-rule"] }, itemStyle: { color: t["--c-rule"] },
        tooltip: { valueFormatter: (v: number | null) => (v == null ? "ömür içinde ödemiyor" : `${num(v)} yıl`) } },
    ],
  };

  return (
    <>
      <div className="panel">
        <div className="row-between">
          <div>
            <h3>Sanal batarya: boyutlandırma ve yatırım getirisi</h3>
            <p className="desc">
              Aynı inverter gücüyle ({scn.power_mw} MW) farklı sürelerde batarya, seçilen dönemin fiyatlarıyla çalıştırılır ve yıla ölçeklenir.
              Nakit akışı = ek piyasa geliri − işletme gideri (%1,5 capex/yıl); gelir ömür boyunca %20 azalır. Tek bir ayın verisi bütün yılı temsil etmez.
            </p>
            {sim.params.reserve_enabled && <p className="desc" style={{ color: "var(--warn-text)" }}>
              Dikkat: gelirin büyük kısmı PFK/SFK rezervinden geliyor ve hesap bugünkü rezerv fiyatlarının ömür boyu süreceğini varsayıyor.
              Türkiye'de sistem ihtiyacı ~400 MW PFK + ~1.000 MW SFK iken ~2 GW depolama yatırım aşamasında; fiyatlar düşecek.
              Kenar çubuğundan "−%60 (doygun piyasa)" senaryosunu ve rezervsiz durumu da deneyin.
            </p>}
            {cap && <p className="desc">
              Yatırım bedeli: <b>${cap.usd_per_kwh}/kWh</b> ({cap.url ? <a href={cap.url} target="_blank" rel="noreferrer">{cap.label}</a> : cap.label})
              {" "}× {num(cap.usd_try, 2)} ₺/$ (TCMB, {cap.fx_date}) × (1 + %{Math.round(cap.tr_adder_share * 100)} Türkiye ek kalemleri, varsayım)
              {" "}= <b>{mtl(cap.tl_per_mwh)}/MWh</b>. Kaynak kenar çubuğundan değiştirilebilir.
            </p>}
          </div>
          <label className="f inline">
            Elle ($/kWh, boş = kaynak)
            <input type="number" step={5} value={usd ?? ""} placeholder={cap ? String(cap.usd_per_kwh) : ""}
              onChange={(e) => setUsd(e.target.value === "" ? null : Number(e.target.value))} />
            <button className="ghost" onClick={run} disabled={busy}>{busy ? "…" : "Hesapla"}</button>
          </label>
        </div>
        {sizeOpt && <ReactECharts option={sizeOpt} style={{ height: 300 }} notMerge />}
        {rows && !busy && (
          <div className="tbl-wrap"><table className="tbl" data-ready="1">
            <thead>
              <tr><th>Süre</th><th>Enerji</th><th>Yatırım</th><th>Yıllık ek gelir</th><th>₺/MWh·yıl</th><th>Döngü/gün</th><th>Ömür</th><th>Geri ödeme</th><th>İç verim oranı</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.duration_h}>
                  <td>{r.duration_h} saat</td><td>{num(r.energy_mwh, 0)} MWh</td><td>{mtl(r.capex_tl)}</td>
                  <td>{mtl(r.annual_revenue_tl)}</td><td>{num(r.tl_per_mwh_year, 0)}</td><td>{num(r.cycles_per_day, 2)}</td>
                  <td>{r.eol_year ? `${num(r.eol_year)} yıl` : "20+ yıl"}</td>
                  <td>{r.payback_years == null ? "ödemiyor" : `${num(r.payback_years)} yıl`}</td>
                  <td>{r.irr_pct == null ? "—" : r.irr_pct < 0 ? `−%${num(-r.irr_pct)}` : `%${num(r.irr_pct)}`}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
      </div>

      <div className="panel">
        <h3>Gelir modeli karşılaştırması (yatırımcının yıllık geliri)</h3>
        <p className="desc">
          Günlük net katkılardan 4.000 yıl yeniden örneklendi; her yıla ±%{Math.round((sim.revenue_models?.assumptions.year_sigma ?? 0.25) * 100)} piyasa rejimi belirsizliği eklendi.
          Sözleşme oranları varsayımdır.
        </p>
        <div className="grid2">
          <ReactECharts option={modelOpt} style={{ height: 300 }} notMerge />
          <div className="tbl-wrap"><table className="tbl">
            <thead><tr><th>Model</th><th>Alt risk koruması</th><th>Yukarı potansiyel</th><th>Risk</th><th>P50</th></tr></thead>
            <tbody>
              {models.map((m) => (
                <tr key={m.name} title={m.desc}>
                  <td><b>{m.name}</b><div className="m">{m.desc}</div></td>
                  <td>{m.downside}</td><td>{m.upside}</td><td>{m.risk}</td><td>{mtl(m.p50)}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        </div>
      </div>
    </>
  );
}
