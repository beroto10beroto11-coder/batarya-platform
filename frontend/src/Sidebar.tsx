import type { CapexPreset, Scenario } from "./types";

interface Props {
  scn: Scenario;
  onChange: (s: Scenario) => void;
  onRun: () => void;
  busy: boolean;
  presets: Record<string, CapexPreset>;
  derivedDegCost: number | null;
}

const FACTORS: [number, string][] = [
  [1, "Gerçekleşen fiyat (2025–26)"],
  [0.7, "−%30 (yeni depolama girerse)"],
  [0.4, "−%60 (doygun piyasa)"],
];

export function Sidebar({ scn, onChange, onRun, busy, presets, derivedDegCost }: Props) {
  const num = (k: keyof Scenario, label: string, step = 1) => (
    <label className="f">
      {label}
      <input
        type="number"
        step={step}
        value={scn[k] as number}
        onChange={(e) => onChange({ ...scn, [k]: Number(e.target.value) })}
      />
    </label>
  );
  const chk = (k: keyof Scenario, label: string) => (
    <label className="chk">
      <input type="checkbox" checked={scn[k] as boolean} onChange={(e) => onChange({ ...scn, [k]: e.target.checked })} />
      <span>{label}</span>
    </label>
  );
  const auto = scn.deg_cost_tl_per_mwh == null;
  const manual = scn.deg_cost_tl_per_mwh ?? derivedDegCost ?? 1500;

  return (
    <>
      <fieldset>
        <legend>Dönem</legend>
        <label className="f">
          Başlangıç
          <input type="date" value={scn.start} onChange={(e) => onChange({ ...scn, start: e.target.value })} />
        </label>
        {num("days", "Gün sayısı")}
        <div className="hint">Başlangıç boşsa son {scn.days} gün kullanılır.</div>
      </fieldset>
      <fieldset>
        <legend>Tesis</legend>
        <label className="f">
          Üretim verisi
          <select value={scn.pv_source} onChange={(e) => onChange({ ...scn, pv_source: e.target.value as Scenario["pv_source"] })}>
            <option value="santral">Gerçek santral (Karapınar, EPİAŞ)</option>
            <option value="pvgis">PVGIS modeli</option>
          </select>
        </label>
        {num("pv_mw", "GES gücü (MW)")}
        {num("grid_mw", "Bağlantı gücü (MW)")}
        {num("power_mw", "Batarya gücü (MW)")}
        {num("energy_mwh", "Batarya enerjisi (MWh)")}
        {scn.pv_source === "pvgis" && <>{num("lat", "Enlem", 0.01)}{num("lon", "Boylam", 0.01)}</>}
      </fieldset>
      <fieldset>
        <legend>Frekans rezervi (PFK/SFK)</legend>
        {chk("reserve_enabled", "Rezerv kapasitesi sat")}
        {scn.reserve_enabled && <>
          <label className="f">
            En fazla pazar payı (%)
            <input type="number" step={1} min={1} max={100} value={Math.round(scn.reserve_share * 100)}
              onChange={(e) => onChange({ ...scn, reserve_share: Number(e.target.value) / 100 })} />
          </label>
          <label className="f">
            Fiyat senaryosu
            <select value={scn.reserve_price_factor} onChange={(e) => onChange({ ...scn, reserve_price_factor: Number(e.target.value) })}>
              {FACTORS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
          <div className="hint">Fiyat ve sistem ihtiyacı saatlik EPİAŞ verisi. TEİAŞ kuralları uygulanır: ≥30 MW, PFK için 1,25 h, SFK için 2,25 h enerji, aynı saatte tek ürün.</div>
        </>}
      </fieldset>
      <fieldset>
        <legend>Strateji ve maliyet</legend>
        <label className="f">
          Yatırım bedeli kaynağı
          <select value={scn.capex_preset} onChange={(e) => onChange({ ...scn, capex_preset: e.target.value })}>
            {Object.entries(presets).map(([k, p]) => <option key={k} value={k}>{p.label}: ${p.usd_per_kwh}/kWh</option>)}
          </select>
        </label>
        <label className="chk">
          <input type="checkbox" checked={auto}
            onChange={(e) => onChange({ ...scn, deg_cost_tl_per_mwh: e.target.checked ? null : Math.round(manual) })} />
          <span>Yıpranma maliyetini yatırım bedeli ve hücre ömründen türet</span>
        </label>
        <label className="f" style={{ gridTemplateColumns: "1fr auto" }}>
          Yıpranma maliyeti
          <b>{(auto ? derivedDegCost : manual)?.toLocaleString("tr-TR") ?? "—"} ₺/MWh</b>
        </label>
        {!auto && (
          <input
            type="range" min={0} max={3000} step={50}
            value={manual}
            onChange={(e) => onChange({ ...scn, deg_cost_tl_per_mwh: Number(e.target.value) })}
            aria-label="Yıpranma maliyeti"
          />
        )}
        <div className="hint">
          {auto
            ? "Yatırım bedeli ÷ NREL BLAST-Lite ile hesaplanan ömür boyu döngü sayısı."
            : "Elle girilen değer varsayım olarak işaretlenir."}
        </div>
        {chk("grid_charging", "Şebekeden şarja izin ver (1.1.2026 yönetmeliği)")}
        {chk("forecast_mode", "Gerçekçi mod: fiyat ve üretim bilinmeden, tahminle karar ver")}
      </fieldset>
      <button className="primary" onClick={onRun} disabled={busy}>
        {busy ? "Hesaplanıyor…" : "Senaryoyu çalıştır"}
      </button>
    </>
  );
}
