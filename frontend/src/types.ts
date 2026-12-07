export interface Scenario {
  start: string;
  days: number;
  lat: number;
  lon: number;
  forecast_mode: boolean;
  pv_mw: number;
  grid_mw: number;
  power_mw: number;
  energy_mwh: number;
  grid_charging: boolean;
  pv_source: "santral" | "pvgis";
  deg_cost_tl_per_mwh: number | null;   // null: yatırım bedelinden türetilir
  capex_preset: string;
  reserve_enabled: boolean;
  reserve_share: number;
  reserve_price_factor: number;
}

export interface InputRow {
  key: string; label: string; value: string | number; unit: string;
  kind: "gercek" | "kaynakli" | "varsayim"; source: string; url: string | null; period: string | null; note: string | null;
}

export interface CapexPreset { label: string; usd_per_kwh: number; url: string }

export interface HealthProjection {
  years: number[];
  soh: number[];
  eol_year: number | null;
  efc_per_year: number | null;
  model?: string;
  cell_temp_mean_c?: number;
}

export interface Strategy {
  name: string;
  revenue_tl: number;
  deg_cost_tl: number;
  net_tl: number;
  uplift_tl: number;
  uplift_pct: number | null;
  annual_uplift_tl: number;
  net_uplift_tl: number;
  annual_net_uplift_tl: number;
  discharged_mwh: number;
  grid_charged_mwh: number;
  curtailed_mwh: number;
  health: HealthProjection | null;
  series: {
    charge: number[];
    grid_charge: number[];
    discharge: number[];
    soc_pct: number[];
    curtail: number[];
    reserve: number[];
    reserve_pfk: number[];
    reserve_sfk: number[];
  };
}

export interface Kpis {
  capture_rate_pct: number | null;
  tl_per_mw_year: number;
  cycles_per_day: number;
  rte_pct: number | null;
  avg_charge_price: number | null;
  avg_discharge_price: number | null;
  revenue_by_market: { market: string; tl: number }[];
}

export interface RevenueModel {
  name: string; desc: string; downside: string; upside: string; risk: string;
  p10: number; p50: number; p90: number;
}

export interface SimResult {
  period: { start: string; end: string; hours: number };
  sources: { prices: "epias" | "ornek"; pv: "santral" | "pvgis" | "model"; reserve: "epias" | "yok"; kgup: "epias" | "yok"; temperature: string; pv_plant: string | null };
  inputs: InputRow[];
  inputs_summary: { total: number; gercek: number; kaynakli: number; varsayim: number; real_share_pct: number };
  params: Record<string, number | boolean | string>;
  pv_plan: number[] | null;
  pfk_price: number[] | null;
  sfk_price: number[] | null;
  settlement: Record<string, Record<string, number>>;
  time: string[];
  ptf: number[];
  ptf_forecast: number[];
  smf: number[];
  pv: number[];
  strategies: Strategy[];
  main_strategy: string;
  kpis: Kpis;
  daily_net_uplift: number[];
  revenue_models: { assumptions: Record<string, number>; models: RevenueModel[] } | null;
}

export interface TradeoffPoint {
  deg_cost: number;
  annual_uplift_tl: number;
  efc_per_year: number | null;
  eol_year: number | null;
}

export interface Anomaly {
  cell: string;
  type: "termal" | "ic_direnc" | "kendi_desarj" | "gerilim_disi";
  label: string;
  score: number;
  severity: string;
  detail: { out_of_range_pct: number; temp_delta_c: number; delta_r_mv_per_c: number; rest_drift_mv_per_day: number };
}

export interface RackEnergy {
  rack: string; usable_mwh: number; recoverable_mwh: number; fade_mwh: number;
  soc_spread_pct: number; min_capacity_pct: number | null; weakest_cell: string;
  rest_spread_mv?: number; top_spread_mv?: number | null; hours?: number;
}

export interface Alert {
  id: string; asset: string; rack: string; category: string; level: "Kritik" | "Yüksek" | "Orta" | "Bilgi";
  title: string; root_cause: string; action: string; evidence: string; score: number | null;
  impact_tl_per_year: number;
}

export interface WarrantyItem {
  name: string; value: number; limit: number; unit: string; status: "Uygun" | "Yaklaşıyor" | "İhlal";
  used_pct: number; forecast?: string | null;
}

export interface Task {
  id: string; alert_id: string; title: string; action: string; priority: string; category: string;
  status: string; owner: string; due: string; impact_tl_per_year: number;
  history: { at: string; note: string }[];
}

export interface SizingRow {
  duration_h: number; energy_mwh: number; annual_revenue_tl: number; tl_per_mwh_year: number;
  cycles_per_day: number; eol_year: number | null; capex_tl: number; opex_tl_per_year: number;
  payback_years: number | null; irr_pct: number | null; life_years: number;
}

export interface HealthResult {
  source: "sentetik" | "saha";
  source_url: string | null;
  value_tl_per_mwh_year: number;
  energy: { estimated: boolean; racks: RackEnergy[]; total: { nominal_mwh: number; usable_mwh: number; recoverable_mwh: number; fade_mwh: number } };
  rack_scores: { rack: string; score: number; level: string; issues: string[] }[];
  site_score: number;
  alerts: Alert[];
  warranty: { terms: Record<string, number>; items: WarrantyItem[]; breaches: number; warnings: number; terms_note: string; terms_url: string };
  tasks?: Task[];
  racks: number;
  cells_per_rack: number;
  hours: number;
  anomalies: Anomaly[];
  cells: { cell: string; temp_delta: number; v_delta_mv: number; flag: string | null }[];
  traces: Record<string, { voltage_delta_mv: number[]; temp_delta: number[] }>;
}
