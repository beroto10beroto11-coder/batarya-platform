"""Bakım görevleri: alarmlardan otomatik görev kartı, durum takibi (Kanban)."""

from __future__ import annotations

import json
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

STORE = Path(__file__).resolve().parents[1] / "cache" / "tasks.json"
STATUSES = ["Açık", "Devam ediyor", "Doğrulama", "Kapandı"]
DUE_DAYS = {"Kritik": 2, "Yüksek": 7, "Orta": 30, "Bilgi": 60}
_lock = threading.Lock()


def _load() -> list[dict]:
    if STORE.exists():
        return json.loads(STORE.read_text(encoding="utf-8"))
    return []


def _save(tasks: list[dict]) -> None:
    STORE.parent.mkdir(exist_ok=True)
    STORE.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")


def sync_from_alerts(alerts: list[dict]) -> list[dict]:
    """Görevi olmayan her alarm için yeni kart açar. Açık kartların alarmdan gelen alanları
    (öncelik, aksiyon, TL etkisi) güncel senaryoya göre yenilenir; durum, sorumlu ve geçmiş korunur.
    Kapanan kartlar kayıt olarak olduğu gibi kalır."""
    with _lock:
        tasks = _load()
        by_alert = {t["alert_id"]: t for t in tasks}
        for a in alerts:
            t = by_alert.get(a["id"])
            if t is not None:
                if t["status"] != "Kapandı":
                    t.update({
                        "title": f"{a['asset']}: {a['title']}", "action": a["action"],
                        "priority": a["level"], "category": a["category"],
                        "impact_tl_per_year": a["impact_tl_per_year"],
                    })
                continue
            tasks.append({
                "id": f"G-{len(tasks) + 1:03d}",
                "alert_id": a["id"],
                "title": f"{a['asset']}: {a['title']}",
                "action": a["action"],
                "priority": a["level"],
                "category": a["category"],
                "status": "Açık",
                "owner": "",
                "due": (date.today() + timedelta(days=DUE_DAYS[a["level"]])).isoformat(),
                "impact_tl_per_year": a["impact_tl_per_year"],
                "history": [{"at": datetime.now().isoformat(timespec="minutes"), "note": "Alarmdan otomatik açıldı"}],
            })
        _save(tasks)
        return tasks


def update(task_id: str, status: str | None = None, owner: str | None = None, note: str | None = None) -> dict:
    with _lock:
        tasks = _load()
        t = next((x for x in tasks if x["id"] == task_id), None)
        if t is None:
            raise KeyError(task_id)
        now = datetime.now().isoformat(timespec="minutes")
        if status is not None:
            if status not in STATUSES:
                raise ValueError(status)
            if status != t["status"]:
                t["history"].append({"at": now, "note": f"Durum: {t['status']} → {status}"})
                t["status"] = status
        if owner is not None and owner != t["owner"]:
            t["owner"] = owner
            t["history"].append({"at": now, "note": f"Sorumlu: {owner or '—'}"})
        if note:
            t["history"].append({"at": now, "note": note})
        _save(tasks)
        return t


def reset() -> None:
    with _lock:
        if STORE.exists():
            STORE.unlink()
