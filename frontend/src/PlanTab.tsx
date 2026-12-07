import ReactECharts from "echarts-for-react";
import { useState } from "react";
import { axis, baseChart, strategyColor, useTheme } from "./theme";
import type { SimResult } from "./types";

export function PlanTab({ sim }: { sim: SimResult }) {
  const t = useTheme();
  const options = sim.strategies.filter((s) => s.name !== "Bataryasız");
  const [name, setName] = useState(options.find((s) => s.name.startsWith("Optimizasyon"))?.name ?? options[0].name);
  const s = options.find((o) => o.name === name) ?? options[0];
  const c = strategyColor(t, s.name);
  const times = sim.time.map((x) => x.slice(5, 16).replace("T", " "));
  // Açılışta bataryanın en çok çalıştığı 3 günlük pencereye odaklan
  const n = sim.time.length;
  const win = Math.min(72, n);
  let best = 0, bestSum = -1, run = 0;
  for (let i = 0; i < n; i++) {
    run += s.series.discharge[i] + s.series.charge[i];
    if (i >= win) run -= s.series.discharge[i - win] + s.series.charge[i - win];
    if (i >= win - 1 && i % 24 === 23 && run > bestSum) { bestSum = run; best = i - win + 1; }
  }
  const zoomStart = (best * 100) / n;
  const zoomEnd = Math.min(100, ((best + win) * 100) / n);

  const opt = {
    ...baseChart(t),
    grid: [
      { left: 64, right: 64, top: 92, height: "32%" },
      { left: 64, right: 64, top: "58%", height: "28%" },
    ],
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    xAxis: [
      { type: "category", data: times, gridIndex: 0, ...axis(t, { axisLabel: { show: false } }) },
      { type: "category", data: times, gridIndex: 1, ...axis(t) },
    ],
    yAxis: [
      { type: "value", name: "₺/MWh", gridIndex: 0, ...axis(t) },
      { type: "value", name: "MW", gridIndex: 1, ...axis(t) },
      { type: "value", name: "SoC %", gridIndex: 1, max: 100, min: 0, ...axis(t, { splitLine: { show: false } }) },
    ],
    dataZoom: [
      { type: "inside", xAxisIndex: [0, 1], start: zoomStart, end: zoomEnd },
      { type: "slider", xAxisIndex: [0, 1], start: zoomStart, end: zoomEnd, bottom: 8, height: 18 },
    ],
    series: [
      { name: "PTF (gerçek)", type: "line", data: sim.ptf, showSymbol: false, lineStyle: { color: t["--c-price"], width: 2 }, itemStyle: { color: t["--c-price"] } },
      { name: "PTF tahmini", type: "line", data: sim.ptf_forecast, showSymbol: false, lineStyle: { color: t["--c-price"], type: "dashed", opacity: 0.6 }, itemStyle: { color: t["--c-price"] } },
      { name: "GES üretimi", type: "line", xAxisIndex: 1, yAxisIndex: 1, data: sim.pv, showSymbol: false, areaStyle: { color: t["--c-pv"], opacity: 0.25 }, lineStyle: { color: t["--c-pv"], width: 1 }, itemStyle: { color: t["--c-pv"] } },
      { name: "Şarj", type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: s.series.charge.map((v) => -v), itemStyle: { color: c, opacity: 0.55 } },
      { name: "Deşarj", type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: s.series.discharge, itemStyle: { color: c } },
      ...(sim.pv_plan ? [{ name: "Üretim planı (KGÜP)", type: "line", xAxisIndex: 1, yAxisIndex: 1, data: sim.pv_plan, showSymbol: false, lineStyle: { color: t["--c-pv"], type: "dashed", width: 1.5 }, itemStyle: { color: t["--c-pv"] } }] : []),
      { name: "PFK rezervi", type: "line", step: "middle", xAxisIndex: 1, yAxisIndex: 1, data: s.series.reserve_pfk, showSymbol: false, lineStyle: { color: t["--c-upper"], type: "dotted", width: 2 }, itemStyle: { color: t["--c-upper"] } },
      { name: "SFK rezervi", type: "line", step: "middle", xAxisIndex: 1, yAxisIndex: 1, data: s.series.reserve_sfk, showSymbol: false, lineStyle: { color: t["--c-rule"], type: "dotted", width: 2 }, itemStyle: { color: t["--c-rule"] } },
      { name: "SoC", type: "line", xAxisIndex: 1, yAxisIndex: 2, data: s.series.soc_pct, showSymbol: false, lineStyle: { color: t["--text"], width: 1.5 }, itemStyle: { color: t["--text"] } },
    ],
  };

  return (
    <div className="panel">
      <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
        <div>
          <h3>Saatlik şarj / deşarj planı</h3>
          <p className="desc">
            Üstte fiyat, altta gerçek GES üretimi ve gün öncesi planı (KGÜP), şarj (aşağı) / deşarj (yukarı), PFK/SFK için ayrılan güç ve doluluk (SoC). Açılışta bataryanın en çok çalıştığı 3 gün gösterilir; kaydırarak dönemin tamamına bakabilirsiniz.
          </p>
        </div>
        <select value={name} onChange={(e) => setName(e.target.value)} aria-label="Strateji">
          {options.map((o) => <option key={o.name}>{o.name}</option>)}
        </select>
      </div>
      <ReactECharts option={opt} style={{ height: 560 }} notMerge />
    </div>
  );
}
