import { num } from "./api";
import type { HealthResult } from "./types";

const TONE: Record<string, string> = { Uygun: "good", Yaklaşıyor: "warn", İhlal: "bad" };

export function WarrantyTab({ health }: { health: HealthResult | null }) {
  if (!health) return <div className="empty">Yükleniyor…</div>;
  const w = health.warranty;
  return (
    <div className="panel">
      <div className="row-between">
        <div>
          <h3>Garanti takibi</h3>
          <p className="desc">
            İşletme verisi bir LFP garanti sözleşmesiyle karşılaştırılır ({w.terms.term_years} yıl). Ömür tahmini NREL BLAST-Lite modelinden gelir.
            Bir ihlal, garanti talebinde üreticiye karşı pozisyonu zayıflatır; erken uyarı bunu önlemek içindir.{" "}
            <span className="m">{w.terms_note} <a href={w.terms_url} target="_blank" rel="noreferrer">Datasheet</a></span>
          </p>
        </div>
        <div className="badges">
          <span className={`badge ${w.breaches ? "bad" : "ok"}`}>{w.breaches} ihlal</span>
          <span className={`badge ${w.warnings ? "warn" : "ok"}`}>{w.warnings} yaklaşıyor</span>
        </div>
      </div>
      <div className="wlist">
        {w.items.map((it) => (
          <div className="witem" key={it.name}>
            <div className="wtop">
              <span>{it.name}</span>
              <span className={`badge ${TONE[it.status]}`}>{it.status}</span>
            </div>
            <div className="bar"><div className={`fill ${TONE[it.status]}`} style={{ width: `${Math.min(it.used_pct, 100)}%` }} /></div>
            <div className="m">
              {num(it.value, 2)} {it.unit} / limit {num(it.limit, 2)} {it.unit} · kullanım %{num(it.used_pct, 0)}
              {it.forecast ? ` · ${it.forecast}` : ""}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
