import ReactECharts from "echarts-for-react";
import { mtl, num } from "./api";

const ktl = (v: number) => (Math.abs(v) >= 1e6 ? mtl(v) : `${num(v / 1000, 0)} bin ₺`);
import { axis, baseChart, useTheme } from "./theme";
import type { HealthResult, SimResult } from "./types";

function Tile({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: "bad" | "warn" | "good" }) {
  return (
    <div className={`tile ${tone ?? ""}`}>
      <div className="tl">{label}</div>
      <div className="tv">{value}</div>
      {sub && <div className="ts">{sub}</div>}
    </div>
  );
}

export function OverviewTab({ sim, health, openTasks, onGo }: { sim: SimResult; health: HealthResult | null; openTasks: number; onGo: (t: string) => void }) {
  const t = useTheme();
  const k = sim.kpis;
  const main = sim.strategies.find((s) => s.name === sim.main_strategy)!;
  const crit = health?.alerts.filter((a) => a.level === "Kritik").length ?? 0;

  const market = {
    ...baseChart(t),
    grid: { left: 210, right: 70, top: 10, bottom: 30 },
    tooltip: { ...baseChart(t).tooltip, trigger: "item" as const, valueFormatter: (v: number) => mtl(v) },
    legend: { show: false },
    xAxis: { type: "value", splitNumber: 4, ...axis(t, { axisLabel: { color: t["--muted"], formatter: (v: number) => mtl(v) } }) },
    yAxis: { type: "category", data: k.revenue_by_market.map((m) => m.market), inverse: true, ...axis(t) },
    series: [{
      type: "bar", barWidth: 18,
      data: k.revenue_by_market.map((m) => ({ value: m.tl, itemStyle: { color: m.tl < 0 ? t["--danger"] : m.market.startsWith("PFK") ? t["--c-upper"] : m.market.startsWith("Dengesizlik") || m.market.startsWith("KÜPST") ? t["--c-rule"] : t["--c-opt"] } })),
      label: { show: true, position: "right", color: t["--muted"], formatter: (p: { value: number }) => mtl(p.value) },
    }],
  };
  const days = sim.daily_net_uplift.map((_, i) => {
    const d = new Date(sim.period.start);
    d.setDate(d.getDate() + i);
    return d.toISOString().slice(5, 10);
  });
  const daily = {
    ...baseChart(t),
    grid: { left: 78, right: 20, top: 20, bottom: 30 },
    legend: { show: false },
    tooltip: { ...baseChart(t).tooltip, valueFormatter: (v: number) => ktl(v) },
    xAxis: { type: "category", data: days, ...axis(t) },
    yAxis: { type: "value", ...axis(t, { axisLabel: { color: t["--muted"], formatter: (v: number) => ktl(v) } }) },
    series: [{
      type: "bar", name: "Günlük net katkı",
      data: sim.daily_net_uplift.map((v) => ({ value: v, itemStyle: { color: v < 0 ? t["--danger"] : t["--c-opt"] } })),
    }],
  };

  return (
    <>
      <div className="tiles">
        <Tile label="Yıllık net katkı / MW" value={`${num(k.tl_per_mw_year / 1000, 0)} bin ₺`} sub="yıpranma düşülmüş, bataryasıza göre"
          tone={k.tl_per_mw_year < 0 ? "bad" : "good"} />
        <Tile label="Yakalama oranı" value={k.capture_rate_pct == null ? "—" : `%${num(k.capture_rate_pct)}`} sub="teorik üst sınırın ne kadarı alındı" />
        <Tile label="Döngü / gün" value={num(k.cycles_per_day, 2)} sub={`ömür: ${main.health?.eol_year ? num(main.health.eol_year) + " yıl" : "20+ yıl"}`} />
        <Tile label="Gidiş-dönüş verimi" value={k.rte_pct == null ? "—" : `%${num(k.rte_pct)}`} />
        <Tile label="Ort. alış → satış" value={k.avg_charge_price == null ? "—" : `${num(k.avg_charge_price, 0)} → ${num(k.avg_discharge_price ?? 0, 0)}`} sub="₺/MWh" />
        {health && <>
          <Tile label="Saha güvenlik skoru" value={`${health.site_score}/100`} sub="en riskli rafın skoru"
            tone={health.site_score < 50 ? "bad" : health.site_score < 85 ? "warn" : "good"} />
          {health.energy.estimated && <Tile label="Kullanılabilir enerji" value={`${num(health.energy.total.usable_mwh)} MWh`}
            sub={`+${num(health.energy.total.recoverable_mwh)} MWh dengelemeyle geri kazanılabilir`} />}
          <Tile label="Açık görev / kritik alarm" value={`${openTasks} / ${crit}`} tone={crit ? "bad" : undefined} />
        </>}
      </div>

      <div className="grid2">
        <div className="panel">
          <h3>Gelir dağılımı (dönem, {sim.main_strategy})</h3>
          <p className="desc">Bataryanın bataryasız santrale göre hangi kalemden ne kazandırdığı. Rezerv fiyatları, dengesizlik ve KÜPST gerçek EPİAŞ verisi ve 2026 kurallarıyla hesaplanır.</p>
          <ReactECharts option={market} style={{ height: 240 }} notMerge />
        </div>
        <div className="panel">
          <h3>Öncelikli alarmlar</h3>
          <p className="desc">Önem derecesine ve yıllık ticari etkiye göre sıralı.</p>
          {health ? (
            <div className="anoms">
              {health.alerts.slice(0, 3).map((a) => (
                <button key={a.id} className={`anom lvl-${a.level}`} onClick={() => onGo("saglik")}>
                  <div className="t">{a.level} · {a.asset} · {a.title}</div>
                  <div className="m">Etki: ~{mtl(a.impact_tl_per_year)}/yıl · {a.action}</div>
                </button>
              ))}
            </div>
          ) : <div className="empty">Yükleniyor…</div>}
        </div>
      </div>
      <div className="panel">
        <h3>Günlük net katkı</h3>
        <p className="desc">Her gün bataryanın bataryasız tesise göre kazandırdığı (yıpranma düşülmüş). Kırmızı günler: tahmin hatası veya düşük fiyat farkı.</p>
        <ReactECharts option={daily} style={{ height: 240 }} notMerge />
      </div>
    </>
  );
}
