import { useCallback, useEffect, useState } from "react";
import { api, downloadCsv, num } from "./api";
import { HealthTab } from "./HealthTab";
import { InvestTab } from "./InvestTab";
import { OverviewTab } from "./OverviewTab";
import { PlanTab } from "./PlanTab";
import { RevenueTab } from "./RevenueTab";
import { Sidebar } from "./Sidebar";
import { SourcesTab } from "./SourcesTab";
import { TasksTab } from "./TasksTab";
import { WarrantyTab } from "./WarrantyTab";
import type { CapexPreset, HealthResult, Scenario, SimResult, Task, TradeoffPoint } from "./types";

const TABS = [
  ["genel", "Genel bakış"],
  ["gelir", "Gelir"],
  ["plan", "Şarj planı"],
  ["yatirim", "Yatırım"],
  ["saglik", "Batarya sağlığı"],
  ["garanti", "Garanti"],
  ["gorevler", "Görevler"],
  ["kaynaklar", "Veri kaynakları"],
] as const;
type Tab = (typeof TABS)[number][0];

export default function App() {
  const [scn, setScn] = useState<Scenario | null>(null);
  const [sim, setSim] = useState<SimResult | null>(null);
  const [trade, setTrade] = useState<TradeoffPoint[]>([]);
  const [health, setHealth] = useState<HealthResult | null>(null);
  const [tab, setTab] = useState<Tab>("genel");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [presets, setPresets] = useState<Record<string, CapexPreset>>({});
  const [healthData, setHealthData] = useState<"sentetik" | "saha">("sentetik");
  const [tasks, setTasks] = useState<Task[]>([]);

  const run = useCallback(async (s: Scenario, hd: "sentetik" | "saha") => {
    setBusy(true);
    setErr(null);
    try {
      const [r, t, h] = await Promise.all([api.simulate(s), api.tradeoff(s), api.health(s, hd)]);
      setSim(r);
      setTrade(t.points);
      setHealth(h);
      if (h.tasks) setTasks(h.tasks);
    } catch (e) {
      setErr(String(e));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    api.capexPresets().then((p) => setPresets(p.presets)).catch(() => undefined);
    api.defaults().then((d) => { setScn(d); run(d, "sentetik"); }).catch((e) => setErr(String(e)));
  }, [run]);

  const switchHealth = (hd: "sentetik" | "saha") => {
    setHealthData(hd);
    if (scn) api.health(scn, hd).then((h) => { setHealth(h); if (h.tasks) setTasks(h.tasks); }).catch((e) => setErr(String(e)));
  };
  const onTask = (t: Task) => setTasks((ts) => ts.map((x) => (x.id === t.id ? t : x)));
  const openTasks = tasks.filter((t) => t.status !== "Kapandı").length;
  const derivedDeg = sim ? Number(sim.params.deg_cost_tl_per_mwh) : null;

  return (
    <div className="layout">
      <aside>
        <div>
          <h1>Batarya Platformu</h1>
          <div className="sub">Depolamalı GES için ticaret ve sağlık analitiği · prototip</div>
        </div>
        {scn && <Sidebar scn={scn} onChange={setScn} onRun={() => run(scn, healthData)} busy={busy}
          presets={presets} derivedDegCost={derivedDeg} />}
        {sim && (
          <div className="report-btns">
            <button className="ghost" onClick={() => downloadCsv(sim)}>Saatlik planı indir (CSV)</button>
            <button className="ghost" onClick={() => window.print()}>Raporu yazdır / PDF</button>
          </div>
        )}
      </aside>
      <main>
        <div className="topbar">
          <div className="tabs" role="tablist">
            {TABS.map(([k, l]) => (
              <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>
                {l}{k === "gorevler" && openTasks ? <span className="count">{openTasks}</span> : null}
              </button>
            ))}
          </div>
          {sim && (
            <div className="badges">
              <span className={`badge ${sim.sources.prices === "epias" ? "ok" : "warn"}`}>
                Fiyat: {sim.sources.prices === "epias" ? "EPİAŞ (gerçek)" : "Örnek veri: EPİAŞ hesabı tanımlı değil"}
              </span>
              <span className={`badge ${sim.sources.pv === "model" ? "warn" : "ok"}`}>
                Üretim: {sim.sources.pv === "santral" ? "Karapınar GES (gerçek)" : sim.sources.pv === "pvgis" ? "PVGIS" : "Basit model"}
              </span>
              <button className={`badge ${sim.inputs_summary.varsayim > 4 ? "warn" : "ok"}`} onClick={() => setTab("kaynaklar")}>
                Girdilerin %{num(sim.inputs_summary.real_share_pct, 0)}'i gerçek/kaynaklı
              </button>
              <span className="badge ok">{sim.period.start} → {sim.period.end}</span>
            </div>
          )}
        </div>
        {err && <div className="error">Hata: {err}</div>}
        {!sim && !err && <div className="empty">Hesaplanıyor…</div>}
        {sim && tab === "genel" && <OverviewTab sim={sim} health={health} openTasks={openTasks} onGo={(k) => setTab(k as Tab)} />}
        {sim && tab === "gelir" && <RevenueTab sim={sim} trade={trade} degCost={Math.round(Number(sim.params.deg_cost_tl_per_mwh))} />}
        {sim && tab === "plan" && <PlanTab sim={sim} />}
        {sim && tab === "yatirim" && scn && <InvestTab sim={sim} scn={scn} />}
        {tab === "saglik" && <HealthTab sim={sim} health={health} data={healthData} onData={switchHealth} />}
        {tab === "garanti" && <WarrantyTab health={health} />}
        {tab === "gorevler" && <TasksTab tasks={tasks} onChange={onTask} />}
        {sim && tab === "kaynaklar" && <SourcesTab sim={sim} />}
      </main>
    </div>
  );
}
