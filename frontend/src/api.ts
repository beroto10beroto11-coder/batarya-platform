import type { CapexPreset, HealthResult, Scenario, SimResult, SizingRow, Task, TradeoffPoint } from "./types";

async function req<T>(path: string, body?: unknown, method?: string): Promise<T> {
  const res = await fetch(path, {
    method: method ?? (body ? "POST" : "GET"),
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`${path}: ${res.status} ${await res.text()}`);
  return res.json() as Promise<T>;
}

export const api = {
  defaults: () => req<Scenario>("/api/scenario/default"),
  simulate: (s: Scenario) => req<SimResult>("/api/simulate", s),
  tradeoff: (s: Scenario) => req<{ points: TradeoffPoint[] }>("/api/tradeoff", s),
  health: (s: Scenario, data: "sentetik" | "saha" = "sentetik") => req<HealthResult>(`/api/health?data=${data}`, s),
  capexPresets: () => req<{ default: string; presets: Record<string, CapexPreset> }>("/api/capex/presets"),
  sizing: (s: Scenario, preset: string, usd?: number | null) =>
    req<{ rows: SizingRow[]; capex: { label: string; usd_per_kwh: number; usd_try: number; fx_date: string; tl_per_mwh: number; tr_adder_share: number; url: string | null } }>(
      "/api/sizing", { scenario: s, capex_preset: preset, capex_usd_per_kwh: usd ?? null }),
  updateTask: (id: string, patch: { status?: string; owner?: string; note?: string }) =>
    req<Task>(`/api/tasks/${id}`, patch, "PATCH"),
};

const nf = (d: number) => new Intl.NumberFormat("tr-TR", { maximumFractionDigits: d });
export const tl = (v: number) => nf(0).format(v) + " ₺";
export const mtl = (v: number) => nf(1).format(v / 1e6) + " M₺";
export const num = (v: number | null | undefined, d = 1) => (v == null ? "—" : nf(d).format(v));

/** Saatlik planı CSV olarak indirir (Excel uyumlu, ; ayraçlı). */
export function downloadCsv(sim: SimResult) {
  const s = sim.strategies.find((x) => x.name === sim.main_strategy) ?? sim.strategies[sim.strategies.length - 1];
  const head = ["zaman", "ptf_tl_mwh", "ptf_tahmin", "smf_tl_mwh", "ges_mw", "sarj_mw", "sebekeden_sarj_mw", "desarj_mw", "pfk_rezerv_mw", "sfk_rezerv_mw", "soc_yuzde"];
  const rows = sim.time.map((t, i) =>
    [t, sim.ptf[i], sim.ptf_forecast[i], sim.smf[i], sim.pv[i], s.series.charge[i], s.series.grid_charge[i],
     s.series.discharge[i], s.series.reserve_pfk[i], s.series.reserve_sfk[i], s.series.soc_pct[i]].join(";"));
  const blob = new Blob(["\ufeff" + [head.join(";"), ...rows].join("\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `batarya-plan-${sim.period.start}-${sim.period.end}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}
