import ReactECharts from "echarts-for-react";
import { useEffect, useState } from "react";
import { mtl, num } from "./api";
import { axis, baseChart, strategyColor, useTheme } from "./theme";
import type { HealthResult, SimResult } from "./types";

const LEVEL_TONE: Record<string, string> = { Normal: "good", İzle: "warn", Uyarı: "warn", Kritik: "bad" };

interface Props {
  sim: SimResult | null;
  health: HealthResult | null;
  data: "sentetik" | "saha";
  onData: (d: "sentetik" | "saha") => void;
}

export function HealthTab({ sim, health, data, onData }: Props) {
  const t = useTheme();
  const [rack, setRack] = useState<string | null>(null);
  const [cell, setCell] = useState<string | null>(null);
  useEffect(() => {
    if (health && (!rack || !health.rack_scores.some((r) => r.rack === rack))) {
      const worst = [...health.rack_scores].sort((a, b) => a.score - b.score)[0];
      setRack(worst.rack);
    }
  }, [health, rack]);
  useEffect(() => {
    if (!health || !rack) return;
    const a = health.anomalies.find((x) => x.cell.startsWith(rack + "-"));
    setCell(a ? a.cell : null);
  }, [health, rack]);

  if (!health) return <div className="empty">Telemetri yükleniyor…</div>;
  const field = health.source === "saha";
  const e = health.energy;

  const energyOpt = {
    ...baseChart(t),
    tooltip: { ...baseChart(t).tooltip, valueFormatter: (v: number) => `${num(v, 2)} MWh` },
    xAxis: { type: "category", data: e.racks.map((r) => r.rack), ...axis(t) },
    yAxis: { type: "value", name: "MWh", ...axis(t) },
    series: [
      { name: "Kullanılabilir", type: "bar", stack: "e", data: e.racks.map((r) => r.usable_mwh), itemStyle: { color: t["--c-opt"] } },
      { name: "Dengelemeyle geri kazanılabilir", type: "bar", stack: "e", data: e.racks.map((r) => r.recoverable_mwh), itemStyle: { color: t["--c-rule"] } },
      { name: "Kalıcı kapasite kaybı", type: "bar", stack: "e", data: e.racks.map((r) => r.fade_mwh), itemStyle: { color: t["--c-base"] } },
    ],
  };

  const withHealth = sim?.strategies.filter((s) => s.health) ?? [];
  const sohOpt = {
    ...baseChart(t),
    tooltip: { ...baseChart(t).tooltip, valueFormatter: (v: number) => `%${num(v * 100)}` },
    xAxis: { type: "category", name: "yıl", data: withHealth[0]?.health?.years ?? [], ...axis(t) },
    yAxis: { type: "value", min: 0.6, max: 1, ...axis(t, { axisLabel: { color: t["--muted"], formatter: (v: number) => `%${Math.round(v * 100)}` } }) },
    series: withHealth.map((s, i) => ({
      name: s.name, type: "line", showSymbol: false, data: s.health!.soh,
      lineStyle: { color: strategyColor(t, s.name), width: 2 }, itemStyle: { color: strategyColor(t, s.name) },
      ...(i === 0 ? { markLine: { silent: true, symbol: "none", data: [{ yAxis: 0.8 }], lineStyle: { color: t["--danger"], type: "dashed" }, label: { color: t["--danger"], formatter: "Ömür sonu %80", position: "insideEndTop" } } } : {}),
    })),
  };

  const rackCells = health.cells.filter((c) => rack && c.cell.startsWith(rack + "-"));
  const cellOpt = {
    tooltip: {
      backgroundColor: t["--panel"], borderColor: t["--border"], textStyle: { color: t["--text"] },
      formatter: (p: { dataIndex: number }) => {
        const c = rackCells[p.dataIndex];
        return `${c.cell}<br/>Raf medyanına göre ${c.temp_delta > 0 ? "+" : ""}${num(c.temp_delta)} °C<br/>Gerilim sapması ${num(c.v_delta_mv, 0)} mV${c.flag ? "<br/><b>Anomali</b>" : ""}`;
      },
    },
    grid: { left: 10, right: 10, top: 6, bottom: 78 },
    xAxis: { type: "category", data: rackCells.map((c) => c.cell.split("-")[1]), ...axis(t) },
    yAxis: { type: "category", data: [""], show: false },
    visualMap: {
      dimension: 2, min: -2, max: 2, orient: "horizontal", left: "center", bottom: 0, calculable: true,
      text: ["sıcak", "serin"], textStyle: { color: t["--muted"] }, inRange: { color: ["#3b82f6", "#e5e7eb", "#ef4444"] },
    },
    series: [{
      type: "heatmap", data: rackCells.map((c, i) => [i, 0, c.temp_delta]),
      itemStyle: { borderColor: t["--panel"], borderWidth: 2 },
      label: { show: true, color: "#111", fontWeight: "bold", formatter: (p: { dataIndex: number }) => (rackCells[p.dataIndex].flag ? "!" : "") },
    }],
  };

  const tr = cell ? health.traces[cell] : null;
  const traceOpt = tr && {
    ...baseChart(t),
    xAxis: { type: "category", data: tr.voltage_delta_mv.map((_, i) => `G${Math.floor(i / 24) + 1} ${String(i % 24).padStart(2, "0")}:00`), ...axis(t) },
    yAxis: [
      { type: "value", name: "Gerilim farkı (mV)", ...axis(t) },
      { type: "value", name: "Sıcaklık farkı (°C)", ...axis(t, { splitLine: { show: false } }) },
    ],
    dataZoom: [{ type: "inside" }],
    series: [
      { name: "Gerilim − paket medyanı", type: "line", showSymbol: false, data: tr.voltage_delta_mv, lineStyle: { color: t["--c-price"] }, itemStyle: { color: t["--c-price"] } },
      { name: "Sıcaklık − paket medyanı", type: "line", yAxisIndex: 1, showSymbol: false, data: tr.temp_delta, lineStyle: { color: t["--danger"] }, itemStyle: { color: t["--danger"] } },
    ],
  };

  const re = rack ? e.racks.find((r) => r.rack === rack) : null;

  return (
    <>
      <div className="panel">
        <div className="row-between">
          <h3>{field ? "Sistem" : "Raf"} güvenlik skorları</h3>
          <div className="seg" role="tablist" aria-label="Telemetri kaynağı">
            <button className={data === "saha" ? "on" : ""} onClick={() => onData("saha")}>Gerçek saha verisi</button>
            <button className={data === "sentetik" ? "on" : ""} onClick={() => onData("sentetik")}>Test sahası (sentetik)</button>
          </div>
        </div>
        <p className="desc">
          100'den başlar; anomaliler ve hücre dengesizliği puan düşürür (≥85 Normal, 70–85 İzle, 50–70 Uyarı, &lt;50 Kritik). Detay için tıklayın.{" "}
          {field ? (
            <>Veri: <a href={health.source_url ?? "#"} target="_blank" rel="noreferrer">Zenodo 13715694</a> açık saha veri seti,
              {" "}{health.racks} gerçek LFP sistemi × {health.cells_per_rack} hücre, son 90 gün, saatlik. Sistemler garanti kapsamında
              üreticiye iade edilmiş ünitelerdir (CC BY-NC 4.0). Etiket yoktur: sonuçlar "tespit edilen sapmalar"dır.</>
          ) : (
            <>Veri: {health.racks}×{health.cells_per_rack} hücre, {health.hours / 24} gün sentetik telemetri. Üç hücreye bilerek arıza
              eklendi; algoritmanın doğruluğunu ölçmek için kullanılır.</>
          )}
        </p>
        <div className="racks">
          {health.rack_scores.map((r) => (
            <button key={r.rack} className={`rack ${LEVEL_TONE[r.level]} ${rack === r.rack ? "sel" : ""}`} onClick={() => setRack(r.rack)}>
              <div className="rn">{r.rack}</div>
              <div className="rs">{r.score}</div>
              <div className="rl">{r.level}</div>
            </button>
          ))}
        </div>
      </div>

      <div className="grid2">
        {field ? (
          <div className="panel">
            <h3>Hücre gerilim dağılımı (sistem başına)</h3>
            <p className="desc">
              Dinlenmedeki ve tam dolu iken hücreler arası en büyük gerilim farkı. LFP'de sağlıklı bir dizide birkaç–20 mV beklenir;
              yüzlerce mV ölü hücre veya kopuk ölçüm hattına işaret eder. Kapasite tahmini saha verisinde yapılmaz
              (hücreye özgü OCV eğrisi kalibrasyonu gerekir).
            </p>
            <div className="tbl-wrap"><table className="tbl">
              <thead><tr><th>Sistem</th><th>Dinlenme farkı</th><th>Tam dolu farkı</th><th>En sık en düşük hücre</th><th>Saat</th></tr></thead>
              <tbody>
                {e.racks.map((r) => (
                  <tr key={r.rack} onClick={() => setRack(r.rack)} style={{ cursor: "pointer" }}>
                    <td><b>{r.rack}</b></td>
                    <td className={(r.rest_spread_mv ?? 0) > 100 ? "neg" : ""}>{num(r.rest_spread_mv ?? 0, 0)} mV</td>
                    <td>{r.top_spread_mv == null ? "—" : `${num(r.top_spread_mv, 0)} mV`}</td>
                    <td>{r.weakest_cell}</td>
                    <td>{num(r.hours ?? 0, 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          </div>
        ) : (
        <div className="panel">
          <h3>Kullanılabilir ve geri kazanılabilir enerji</h3>
          <p className="desc">
            Toplam {num(e.total.nominal_mwh)} MWh'in {num(e.total.usable_mwh)} MWh'i bugün kullanılabilir. Hücreler dengelenirse +{num(e.total.recoverable_mwh)} MWh geri gelir
            (≈ {mtl(e.total.recoverable_mwh * health.value_tl_per_mwh_year)}/yıl). Kapasite ve SoC, dinlenme geriliminden hücre bazında tahmin edildi.
          </p>
          <ReactECharts option={energyOpt} style={{ height: 280 }} notMerge />
        </div>
        )}
        <div className="panel">
          <h3>Alarmlar: kök neden ve önerilen aksiyon</h3>
          <p className="desc">Önem derecesine ve yıllık ticari etkiye göre sıralı.{field ? " Ticari etki, bu sistemin 55 MWh'lik sahada bir raf olduğu varsayımıyla hesaplanır." : " Her alarm Görevler sekmesinde bir karta dönüşür."}</p>
          <div className="anoms scroll">
            {health.alerts.map((a) => (
              <button key={a.id} className={`anom lvl-${a.level} ${a.asset === cell ? "sel" : ""}`}
                onClick={() => { setRack(a.rack); if (a.asset.includes("-")) setCell(a.asset); }}>
                <div className="t">{a.level} · {a.category} · {a.asset} · {a.title}</div>
                <div className="m"><b>Kanıt:</b> {a.evidence}</div>
                <div className="m"><b>Olası neden:</b> {a.root_cause}</div>
                <div className="m"><b>Aksiyon:</b> {a.action}</div>
                <div className="m"><b>Ticari etki:</b> ~{mtl(a.impact_tl_per_year)}/yıl</div>
              </button>
            ))}
          </div>
        </div>
      </div>

      {rack && re && (
        <div className="grid2">
          <div className="panel">
            <h3>{rack}: hücre görünümü</h3>
            <p className="desc">
              {field
                ? <>Dinlenmede hücreler arası fark {num(re.rest_spread_mv ?? 0, 0)} mV · en sık en düşük hücre {re.weakest_cell}. </>
                : <>SoC dağılımı %{num(re.soc_spread_pct)} · en zayıf hücre {re.weakest_cell} (kapasite %{num(re.min_capacity_pct)}) · kullanılabilir {num(re.usable_mwh, 2)} MWh. </>}
              "!" anomali; renk komşu hücrelere göre sıcaklık farkı.
            </p>
            <ReactECharts option={cellOpt} style={{ height: 150 }} notMerge
              onEvents={{ click: (p: { dataIndex: number }) => setCell(rackCells[p.dataIndex].cell) }} />
            <h3 style={{ marginTop: 10 }}>Sağlık projeksiyonu (SoH)</h3>
            {sim ? <ReactECharts option={sohOpt} style={{ height: 250 }} notMerge /> : <div className="empty">Önce senaryoyu çalıştırın.</div>}
          </div>
          <div className="panel">
            <h3>{cell ?? "Hücre"}: zaman serisi</h3>
            <p className="desc">İç direnç arızası yük saatlerinde, kendi deşarj günden güne, ısıl arıza sürekli sapma, ölü hücre ise yüzlerce mV'luk sabit fark olarak görünür.</p>
            {traceOpt ? <ReactECharts option={traceOpt} style={{ height: 380 }} notMerge /> : <div className="empty">Bu hücrede anomali yok; zaman serisi yalnız anomalili hücreler için tutulur.</div>}
          </div>
        </div>
      )}
    </>
  );
}
