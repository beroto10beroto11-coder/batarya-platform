import ReactECharts from "echarts-for-react";
import { mtl, num } from "./api";
import { axis, baseChart, strategyColor, useTheme } from "./theme";
import type { SimResult, TradeoffPoint } from "./types";

export function RevenueTab({ sim, trade, degCost }: { sim: SimResult; trade: TradeoffPoint[]; degCost: number }) {
  const t = useTheme();
  const batt = sim.strategies.filter((s) => s.name !== "Bataryasız");
  const base = sim.strategies[0];

  const bars = {
    ...baseChart(t),
    tooltip: { ...baseChart(t).tooltip, valueFormatter: (v: number) => mtl(v) },
    xAxis: {
      type: "category", data: batt.map((s) => s.name.replace(" (", "\n(")),
      ...axis(t, { axisLabel: { color: t["--muted"], interval: 0, lineHeight: 15 } }),
    },
    yAxis: { type: "value", ...axis(t, { axisLabel: { color: t["--muted"], formatter: (v: number) => mtl(v) } }) },
    series: [
      {
        name: "Ek piyasa geliri",
        type: "bar",
        itemStyle: { color: t["--muted"], opacity: 0.45 },
        data: batt.map((s) => ({ value: s.annual_uplift_tl, itemStyle: { color: strategyColor(t, s.name), opacity: 0.45 } })),
      },
      {
        name: "Yıpranma düşülmüş net kazanç",
        type: "bar",
        itemStyle: { color: t["--text"] },
        data: batt.map((s) => ({ value: s.annual_net_uplift_tl, itemStyle: { color: strategyColor(t, s.name) } })),
      },
    ],
  };

  const tradeOpt = {
    ...baseChart(t),
    xAxis: {
      type: "category", name: "₺/MWh", data: trade.map((p) => p.deg_cost.toLocaleString("tr-TR")), ...axis(t),
    },
    yAxis: [
      { type: "value", name: "Yıllık ek gelir", ...axis(t, { axisLabel: { color: t["--muted"], formatter: (v: number) => mtl(v) } }) },
      { type: "value", name: "Ömür (yıl)", max: 25, ...axis(t, { splitLine: { show: false } }) },
    ],
    series: [
      {
        name: "Yıllık ek gelir", type: "bar", itemStyle: { color: t["--c-opt"] },
        data: trade.map((p) => ({
          value: p.annual_uplift_tl,
          itemStyle: { color: t["--c-opt"], opacity: p.deg_cost === degCost ? 1 : 0.45 },
        })),
        tooltip: { valueFormatter: (v: number) => mtl(v) },
      },
      {
        name: "Batarya ömrü (SoH %80'e kadar)", type: "line", yAxisIndex: 1, symbolSize: 7,
        data: trade.map((p) => p.eol_year ?? 25),
        lineStyle: { color: t["--danger"] }, itemStyle: { color: t["--danger"] },
        tooltip: { valueFormatter: (v: number) => (v >= 25 ? "25+ yıl" : `${num(v)} yıl`) },
      },
    ],
  };

  return (
    <>
      <div className="cards">
        {sim.strategies.map((s) => {
          const net = s.name === "Bataryasız" ? s.revenue_tl : s.net_uplift_tl;
          return (
            <div className="card" key={s.name}>
              <div className="name"><span className="dot" style={{ background: strategyColor(t, s.name) }} />{s.name}</div>
              <div className={`big ${net < 0 ? "neg" : ""}`}>
                {s.name === "Bataryasız" ? mtl(s.revenue_tl) : (net >= 0 ? "+" : "") + mtl(net)}
              </div>
              <div className="rows">
                {s.name === "Bataryasız" ? (
                  <span>Dönem piyasa geliri (karşılaştırma tabanı)</span>
                ) : (
                  <>
                    <span>Net kazanç (yıpranma düşülmüş), dönem</span>
                    <span>Ek gelir: <b>{mtl(s.uplift_tl)}</b> (%{num(s.uplift_pct)}) · yıpranma: <b>{mtl(s.deg_cost_tl)}</b></span>
                    <span>Yıllık döngü: <b>{num(s.health?.efc_per_year ?? 0, 0)}</b> · ömür: <b>{s.health?.eol_year ? `${num(s.health.eol_year)} yıl` : "20+ yıl"}</b></span>
                    <span>Şebekeden şarj: <b>{num(s.grid_charged_mwh)} MWh</b></span>
                  </>
                )}
              </div>
            </div>
          );
        })}
      </div>

      <div className="grid2">
        <div className="panel">
          <h3>Bataryanın yıllık değeri</h3>
          <p className="desc">
            Dönem sonucu yıla ölçeklenmiş, bataryasız tesise göre. Soluk: piyasadan ek gelir · koyu: yıpranma maliyeti
            düşüldükten sonra kalan net kazanç. Bataryasız piyasa geliri: {mtl(base.revenue_tl)}.
          </p>
          <ReactECharts option={bars} style={{ height: 320 }} notMerge />
        </div>
        <div className="panel">
          <h3>Gelir ↔ ömür ödünleşimi</h3>
          <p className="desc">
            Optimizasyonun yıpranmaya verdiği fiyat arttıkça daha az döngü yapar: gelir düşer, ömür uzar. Koyu sütun
            şu anki ayar. Analitik + ticaretin birleştiği nokta burası.
          </p>
          <ReactECharts option={tradeOpt} style={{ height: 320 }} notMerge />
        </div>
      </div>
    </>
  );
}
