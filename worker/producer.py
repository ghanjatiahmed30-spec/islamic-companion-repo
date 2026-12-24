#!/usr/bin/env python3
"""Queue Producer for GitHub Actions (ports WF4 logic to Python).
Every 15 minutes: for each active user, if now (user tz) is inside the category
window, compute the personal day_index, spread scheduled_at between window start
and (preferred time - lead time) with deterministic jitter, and enqueue.
Writes message_queue (pending) + delivery_log (queued). Never sends messages.

Env: NEON_DATABASE_URL, DRY_RUN (true/false)
Settings are read from app_settings (windows/batch/cycle) with safe defaults.
"""
import hashlib, json, os, sys
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

import psycopg2

DB = os.environ["NEON_DATABASE_URL"]
DRY = str(os.environ.get("DRY_RUN", "false")).lower() == "true"

CATMAP = {
    "morning": ["morning_adhkar", "quran", "lesson"],
    "midday": ["midday_hadith", "lesson"],
    "evening": ["evening_adhkar", "dua"],
    "night": ["night_adhkar", "prophets_story", "companions_story"],
}
DEFAULT_WINDOWS = {
    "morning": ("05:30", "07:30"), "midday": ("11:30", "13:30"),
    "evening": ("17:00", "19:30"), "night": ("20:30", "22:30"),
}

def to_min(hm):
    h, m = str(hm).split(":"); return int(h) * 60 + int(m)

def fmt(mins):
    return f"{mins // 60:02d}:{mins % 60:02d}"

def main():
    conn = psycopg2.connect(DB, connect_timeout=30)
    conn.autocommit = False
    cur = conn.cursor()

    cur.execute("SELECT key, value FROM app_settings")
    settings = dict(cur.fetchall())
    batch = max(1, int(settings.get("batch_size", "25") or 25))
    cycle_repeat = str(settings.get("cycle_repeat", settings.get("cycle_restart", "true"))).lower() != "false"
    windows = {}
    for cat in CATMAP:
        s = settings.get(f"window_{cat}_start") or DEFAULT_WINDOWS[cat][0]
        e = settings.get(f"window_{cat}_end") or DEFAULT_WINDOWS[cat][1]
        windows[cat] = (to_min(s), to_min(e))

    cur.execute("SELECT count(*) FROM message_queue WHERE status='pending'")
    pending = cur.fetchone()[0]
    estimated = -(-pending // batch) * 1.5  # ceil(pending/batch)*1.5

    cur.execute("SELECT id, category, title, arabic_text, translation, source, reference, grading FROM content_library "
                "WHERE review_status='approved' AND active=true ORDER BY category, sort_order")
    cols = [d.name for d in cur.description]
    content = [dict(zip(cols, r)) for r in cur.fetchall()]

    cur.execute("""
        SELECT u.id, u.telegram_chat_id, u.email, u.email_verified, u.timezone, u.start_date,
               u.quiet_hours_start, u.quiet_hours_end, p.category, p.send_time_local,
               COALESCE(ct.enabled,false) AS tg_enabled, COALESCE(ce.enabled,false) AS em_enabled
        FROM users u
        JOIN user_reminder_prefs p ON p.user_id=u.id AND p.enabled=true
        LEFT JOIN user_channels ct ON ct.user_id=u.id AND ct.channel='telegram'
        LEFT JOIN user_channels ce ON ce.user_id=u.id AND ce.channel='email'
        WHERE u.status='active'
    """)
    ucols = [d.name for d in cur.description]
    users = [dict(zip(ucols, r)) for r in cur.fetchall()]

    fake = os.environ.get("FAKE_NOW_UTC", "").strip()
    now_utc = datetime.fromisoformat(fake.replace("Z", "+00:00")) if fake else datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    candidates = []
    for u in users:
        tz = ZoneInfo(u["timezone"] or "Africa/Tunis")
        local_now = now_utc.astimezone(tz)
        now_min = local_now.hour * 60 + local_now.minute
        cat = u["category"]
        ws, we = windows.get(cat, (0, 1439))
        if now_min < ws or now_min > we:
            continue
        qstart = str(u.get("quiet_hours_start") or "")[:5]
        qend = str(u.get("quiet_hours_end") or "")[:5]
        if qstart and qend:
            hm = f"{local_now.hour:02d}:{local_now.minute:02d}"
            if (qstart <= qend and qstart <= hm < qend) or (qstart > qend and (hm >= qstart or hm < qend)):
                continue
        start = u["start_date"]
        if isinstance(start, str):
            start = datetime.fromisoformat(start).date()
        raw_day = (local_now.date() - start).days + 1
        if not cycle_repeat and raw_day > 30:
            continue
        day_index = ((max(raw_day, 1) - 1) % 30) + 1
        pool = [c for c in content if c["category"] in CATMAP.get(cat, [])]
        if not pool:
            continue
        item = pool[(day_index - 1) % len(pool)]
        target = min(to_min(str(u["send_time_local"])[:5]), we)
        candidates.append({"u": u, "tz": tz, "local_now": local_now, "cat": cat,
                           "ws": ws, "we": we, "day_index": day_index, "item": item, "target": target})

    # Spread each category cohort evenly: window_start .. (target - estimated), + deterministic jitter.
    out = []
    by_cat = {}
    for c in candidates:
        by_cat.setdefault(c["cat"], []).append(c)
    for cat, lst in by_cat.items():
        lst.sort(key=lambda c: str(c["u"]["id"]))
        n = len(lst)
        for i, c in enumerate(lst):
            latest = int(max(c["ws"], c["target"] - estimated))
            ratio = i / (n - 1) if n > 1 else 0
            sched_min = int(c["ws"] + ratio * (latest - c["ws"]))
            jitter = int(hashlib.md5(f"{c['u']['id']}|{cat}|{c['local_now'].date()}".encode()).hexdigest()[:8], 16) % 15
            sched_min = int(max(c["ws"], min(latest, sched_min + jitter)))
            local_date = c["local_now"].date()
            sched_local = datetime(local_date.year, local_date.month, local_date.day,
                                   sched_min // 60, sched_min % 60, tzinfo=c["tz"])
            end_local = datetime(local_date.year, local_date.month, local_date.day,
                                 c["we"] // 60, c["we"] % 60, tzinfo=c["tz"])
            it = c["item"]
            msg = (f"🌿 {it.get('title') or ''}\n{it.get('arabic_text') or ''}\n\n"
                   f"{it.get('translation') + chr(10) if it.get('translation') else ''}"
                   f"المصدر: {it.get('source') or ''} {it.get('reference') or ''}"
                   f"{' (' + it.get('grading') + ')' if it.get('grading') else ''}").strip()
            base = {"user_id": c["u"]["id"], "category": cat, "day_index": c["day_index"],
                    "content_id": it["id"], "message": msg,
                    "scheduled_at": sched_local.astimezone(timezone.utc),
                    "window_end": end_local.astimezone(timezone.utc)}
            if c["u"].get("tg_enabled") and c["u"].get("telegram_chat_id"):
                out.append({**base, "channel": "telegram", "sched_min": sched_min})
            if c["u"].get("em_enabled") and c["u"].get("email_verified") and c["u"].get("email"):
                out.append({**base, "channel": "email", "sched_min": sched_min})

    summary = {}
    for r in out:
        s = summary.setdefault(r["category"], {"count": 0, "min": None, "max": None})
        s["count"] += 1
        s["min"] = r["sched_min"] if s["min"] is None else min(s["min"], r["sched_min"])
        s["max"] = r["sched_min"] if s["max"] is None else max(s["max"], r["sched_min"])
    readable = {k: {"count": v["count"], "window": f"{fmt(minutes)}",
                    "from": fmt(v["min"]) if v["min"] is not None else "-", "to": fmt(v["max"]) if v["max"] is not None else "-"}
                for k, v in summary.items() for minutes in [windows[k][0]]}
    print(json.dumps({"summary": readable, "pending_before": pending, "estimated_minutes": estimated, "dry_run": DRY}, ensure_ascii=False))

    if DRY:
        conn.rollback(); conn.close(); return

    inserted = 0
    if out:
        c2 = conn.cursor()
        c2.execute(
            "WITH ins AS ("
            " INSERT INTO message_queue (user_id, channel, category, day_index, content_id, message, scheduled_at, window_end, status)"
            " SELECT * FROM unnest(%s::uuid[], %s::text[], %s::text[], %s::int[], %s::text[], %s::text[], %s::timestamptz[], %s::timestamptz[], %s::text[])"
            " ON CONFLICT (user_id, channel, category, day_index) DO NOTHING"
            " RETURNING user_id, channel, category, day_index, content_id"
            ") "
            "INSERT INTO delivery_log (user_id, channel, category, content_id, day_index, status) "
            "SELECT user_id, channel, category, content_id, day_index, 'queued' FROM ins ON CONFLICT DO NOTHING;",
            ([str(r["user_id"]) for r in out], [r["channel"] for r in out], [r["category"] for r in out],
             [r["day_index"] for r in out], [r["content_id"] for r in out], [r["message"] for r in out],
             [r["scheduled_at"] for r in out], [r["window_end"] for r in out], ["pending"] * len(out)))
        inserted = c2.rowcount
        c2.close()
    conn.commit(); conn.close()
    print(json.dumps({"inserted": inserted}))

if __name__ == "__main__":
    main()
