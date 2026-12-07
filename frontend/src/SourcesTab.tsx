import { num } from "./api";
import type { SimResult } from "./types";

const KIND: Record<string, [string, string]> = {
  gercek: ["Gerçek veri", "ok"],
  kaynakli: ["Yayınlanmış kaynak", "good"],
  varsayim: ["Varsayım", "warn"],
};

export function SourcesTab({ sim }: { sim: SimResult }) {
  const s = sim.inputs_summary;
  const order = { gercek: 0, kaynakli: 1, varsayim: 2 } as const;
  const rows = [...sim.inputs].sort((a, b) => order[a.kind] - order[b.kind]);
  return (
    <div className="panel">
      <div className="row-between">
        <div>
          <h3>Veri kaynakları: her sayı nereden geliyor?</h3>
          <p className="desc">
            Simülasyondaki her girdi ya canlı bir veri akışından (EPİAŞ, TCMB, PVGIS) çekiliyor ya da yayınlanmış bir
            kaynaktan (mevzuat, NREL, BNEF) alınıyor. Kaynağı bulunamayan değerler açıkça "varsayım" olarak işaretli ve kenar
            çubuğundan değiştirilebilir.
          </p>
        </div>
        <div className="badges">
          <span className="badge ok">{s.gercek} gerçek veri</span>
          <span className="badge good">{s.kaynakli} kaynaklı</span>
          <span className="badge warn">{s.varsayim} varsayım</span>
          <span className="badge ok">%{num(s.real_share_pct, 0)} gerçek veya kaynaklı</span>
        </div>
      </div>
      <div className="tbl-wrap">
        <table className="tbl">
          <thead>
            <tr><th>Girdi</th><th>Değer</th><th>Tür</th><th>Kaynak</th><th>Dönem</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <td><b>{r.label}</b></td>
                <td>{typeof r.value === "number" ? r.value.toLocaleString("tr-TR") : r.value} {r.unit}</td>
                <td><span className={`badge ${KIND[r.kind][1]}`}>{KIND[r.kind][0]}</span></td>
                <td>{r.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.source}</a> : r.source}</td>
                <td>{r.period ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
