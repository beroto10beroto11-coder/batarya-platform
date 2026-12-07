import { useState } from "react";
import { api, mtl } from "./api";
import type { Task } from "./types";

const STATUSES = ["Açık", "Devam ediyor", "Doğrulama", "Kapandı"];

export function TasksTab({ tasks, onChange }: { tasks: Task[]; onChange: (t: Task) => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const patch = async (t: Task, p: { status?: string; owner?: string; note?: string }) => {
    try {
      onChange(await api.updateTask(t.id, p));
      setErr(null);
    } catch (e) {
      setErr(String(e));
    }
  };

  return (
    <>
      <p className="desc" style={{ marginTop: 14 }}>
        Her alarm otomatik bir bakım görevine dönüşür. Kartı sürükleyip bırakın ya da oklarla taşıyın; sorumlu ve not ekleyin. Tüm değişiklikler kayıt altına alınır.
      </p>
      {err && <div className="error">{err}</div>}
      <div className="kanban">
        {STATUSES.map((st, si) => (
          <div
            className="col" key={st}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              const t = tasks.find((x) => x.id === e.dataTransfer.getData("text/plain"));
              if (t && t.status !== st) patch(t, { status: st });
            }}
          >
            <div className="colh">{st} <span>{tasks.filter((t) => t.status === st).length}</span></div>
            {tasks.filter((t) => t.status === st).map((t) => (
              <div className={`kcard lvl-${t.priority}`} key={t.id} draggable onDragStart={(e) => e.dataTransfer.setData("text/plain", t.id)}>
                <div className="kt">{t.id} · {t.title}</div>
                <div className="m">{t.priority} · {t.category} · son tarih {t.due} · ~{mtl(t.impact_tl_per_year)}/yıl</div>
                <div className="krow">
                  <input
                    placeholder="Sorumlu"
                    defaultValue={t.owner}
                    onBlur={(e) => e.target.value !== t.owner && patch(t, { owner: e.target.value })}
                    aria-label={`${t.id} sorumlu`}
                  />
                  <button className="ghost" disabled={si === 0} onClick={() => patch(t, { status: STATUSES[si - 1] })} aria-label="Geri taşı">←</button>
                  <button className="ghost" disabled={si === STATUSES.length - 1} onClick={() => patch(t, { status: STATUSES[si + 1] })} aria-label="İleri taşı">→</button>
                </div>
                <button className="link" onClick={() => setOpen(open === t.id ? null : t.id)}>
                  {open === t.id ? "Gizle" : "Aksiyon ve geçmiş"}
                </button>
                {open === t.id && (
                  <div className="kdetail">
                    <div><b>Önerilen aksiyon:</b> {t.action}</div>
                    <ul>{t.history.map((h, i) => <li key={i}>{h.at.replace("T", " ")} · {h.note}</li>)}</ul>
                    <form onSubmit={(e) => {
                      e.preventDefault();
                      const input = (e.currentTarget.elements.namedItem("note") as HTMLInputElement);
                      if (input.value.trim()) patch(t, { note: input.value.trim() });
                      input.value = "";
                    }}>
                      <input name="note" placeholder="Not ekle (Enter)" aria-label="Not" />
                    </form>
                  </div>
                )}
              </div>
            ))}
          </div>
        ))}
      </div>
    </>
  );
}
