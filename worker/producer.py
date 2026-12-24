#!/usr/bin/env python3
"""Queue Producer for GitHub Actions (ports WF4 logic to Python).
Every 15 minutes: for each active user, if now (user tz) is inside the category
window, compute the personal day_index, spread scheduled_at between window start
and (preferred time - lead time) with deterministic jitter, and enqueue.
Writes message_queue (pending) + delivery_log (queued). Never sends messages.

Key business rules:
- Day 1 starts TOMORROW after registration (start_date = tomorrow local date).
- raw_day <= 0 means registration day: no program content, welcome message sent in WF8/WF3.
- Night message: exactly ONE story + its lesson + evening adhkar + sleep adhkar in ONE message.
- Monday/Thursday fasting reminder included in night message when tomorrow is Mon/Thu.
- Per-user timezone scheduling for all three periods.
- Idempotent: ON CONFLICT (user_id, channel, category, day_index) DO NOTHING.

Env: NEON_DATABASE_URL, DRY_RUN (true/false)
Settings are read from app_settings (windows/batch/cycle) with safe defaults.
"""
import hashlib, json, os, sys
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

import psycopg2

DB = os.environ["NEON_DATABASE_URL"]
DRY = str(os.environ.get("DRY_RUN", "true")).lower() == "true"

CATMAP = {
    "morning": ["morning_adhkar", "quran", "lesson"],
    "midday": ["midday_hadith", "lesson"],
    "night": ["night_adhkar", "prophets_story", "companions_story", "dua"],
}
DEFAULT_WINDOWS = {
    "morning": ("05:30", "07:30"), "midday": ("11:30", "13:30"),
    "night": ("20:30", "22:30"),
}

def to_min(hm):
    h, m = str(hm).split(":"); return int(h) * 60 + int(m)

def fmt(mins):
    return f"{mins // 60:02d}:{mins % 60:02d}"

def build_morning_message(item):
    parts = []
    parts.append("🌅 *تذكير الصباح*")
    parts.append("")
    if item.get("title"):
        parts.append(f"*{item['title']}*")
    if item.get("arabic_text"):
        parts.append("")
        parts.append(item["arabic_text"])
    if item.get("translation"):
        parts.append("")
        parts.append(item["translation"])
    parts.append("")
    parts.append("———————————————")
    parts.append(f"المصدر: {item.get('source', '')} {item.get('reference', '')}".strip())
    if item.get("grading"):
        parts.append(f"الدرجة: {item['grading']}")
    return "\n".join(parts).strip()

def build_midday_message(item):
    parts = []
    parts.append("☀️ *تذكير الظهيرة*")
    parts.append("")
    if item.get("title"):
        parts.append(f"*{item['title']}*")
    if item.get("arabic_text"):
        parts.append("")
        parts.append(item["arabic_text"])
    if item.get("translation"):
        parts.append("")
        parts.append(item["translation"])
    parts.append("")
    parts.append("———————————————")
    parts.append(f"المصدر: {item.get('source', '')} {item.get('reference', '')}".strip())
    if item.get("grading"):
        parts.append(f"الدرجة: {item['grading']}")
    return "\n".join(parts).strip()

def build_night_message(evening_item, story_item, lesson_text, sleep_item, fasting_reminder=None):
    parts = []
    parts.append("🌙 *تذكير الليل*")
    parts.append("")

    if evening_item:
        parts.append("*أذكار المساء:*")
        if evening_item.get("title"):
            parts.append(f"{evening_item['title']}")
        if evening_item.get("arabic_text"):
            parts.append("")
            parts.append(evening_item["arabic_text"])
        parts.append("")
        parts.append("———————————————")

    if story_item:
        parts.append("")
        parts.append("*📖 قصة اليوم:*")
        if story_item.get("title"):
            parts.append(f"{story_item['title']}")
        if story_item.get("arabic_text"):
            parts.append("")
            parts.append(story_item["arabic_text"])
        if lesson_text:
            parts.append("")
            parts.append(f"✨ {lesson_text}")
        if story_item.get("source") or story_item.get("reference"):
            parts.append("")
            parts.append(f"المصدر: {story_item.get('source', '')} {story_item.get('reference', '')}".strip())

    if fasting_reminder:
        parts.append("")
        parts.append(f"⚠️ {fasting_reminder}")

    if sleep_item:
        parts.append("")
        parts.append("*😴 أذكار النوم:*")
        if sleep_item.get("title"):
            parts.append(f"{sleep_item['title']}")
        if sleep_item.get("arabic_text"):
            parts.append("")
            parts.append(sleep_item["arabic_text"])
        if sleep_item.get("source") or sleep_item.get("reference"):
            parts.append("")
            parts.append(f"المصدر: {sleep_item.get('source', '')} {sleep_item.get('reference', '')}".strip())

    return "\n".join(parts).strip()

def get_fasting_reminder(local_date):
    tomorrow = local_date + timedelta(days=1)
    weekday = tomorrow.weekday()  # 0=Mon, 3=Thu
    if weekday == 0:
        return "غداً يوم الاثنين — من سنة النبي ﷺ صيام الاثنين والخميس."
    if weekday == 3:
        return "غداً يوم الخميس — من سنة النبي ﷺ صيام الاثنين والخميس."
    return None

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
    estimated = -(-pending // batch) * 1.5

    cur.execute("SELECT id, category, title, arabic_text, translation, source, reference, grading, lesson, type FROM content_library "
                "WHERE review_status='approved' AND active=true ORDER BY sort_order, id")
    cols = [d.name for d in cur.description]
    content = [dict(zip(cols, r)) for r in cur.fetchall()]

    cur.execute("""
        SELECT u.id, u.telegram_chat_id, u.email, u.email_verified, u.timezone, u.start_date,
               u.quiet_hours_start, u.quiet_hours_end, p.category, p.send_time_local,
               COALESCE(ct.enabled,false) AS tg_enabled, COALESCE(ce.enabled,false) AS em_enabled,
               u.welcome_sent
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
        local_date = local_now.date()
        now_min = local_now.hour * 60 + local_now.minute

        start = u["start_date"]
        if isinstance(start, str):
            start = datetime.fromisoformat(start).date()
        raw_day = (local_date - start).days + 1

        # Registration day (raw_day <= 0): no program content.
        if raw_day <= 0:
            continue

        # Day 1 starts tomorrow after registration.
        day_index = raw_day
        if cycle_repeat and day_index > 30:
            day_index = ((day_index - 1) % 30) + 1

        for cat in ("morning", "midday", "night"):
            ws, we = windows.get(cat, (0, 1439))
            if now_min < ws or now_min > we:
                continue
            qstart = str(u.get("quiet_hours_start") or "")[:5]
            qend = str(u.get("quiet_hours_end") or "")[:5]
            if qstart and qend:
                hm = f"{local_now.hour:02d}:{local_now.minute:02d}"
                if (qstart <= qend and qstart <= hm < qend) or (qstart > qend and (hm >= qstart or hm < qend)):
                    continue

            # Use CATMAP to filter content categories for this period
            pool = [c for c in content if c["category"] in CATMAP.get(cat, [])]
            if not pool:
                continue

            if cat == "night":
                # Exactly one story: deterministic by day_index.
                # Order: prophets_story first (Adam first), then companions_story.
                story_pool = sorted(
                    [c for c in content if c["category"] in ("prophets_story", "companions_story")],
                    key=lambda c: (0 if c["category"] == "prophets_story" else 1, c.get("sort_order", 999))
                )
                story_item = story_pool[(day_index - 1) % len(story_pool)] if story_pool else None
                lesson_text = story_item.get("lesson") if story_item else None

                # Evening adhakar: from night_adhkar pool (type='dhikr')
                evening_pool = [c for c in content if c["category"] == "night_adhkar" and c.get("type") == "dhikr"]
                evening_item = evening_pool[(day_index - 1) % len(evening_pool)] if evening_pool else None

                # Sleep adhakar: from night_adhkar pool, different from evening
                sleep_pool = [c for c in content if c["category"] == "night_adhkar" and c.get("type") == "dhikr"]
                sleep_item = sleep_pool[day_index % len(sleep_pool)] if sleep_pool else None

                fasting_reminder = get_fasting_reminder(local_date)

                msg = build_night_message(evening_item, story_item, lesson_text, sleep_item, fasting_reminder)
                content_id = story_item["id"] if story_item else (evening_item["id"] if evening_item else None)
            else:
                item = pool[(day_index - 1) % len(pool)]
                if cat == "morning":
                    msg = build_morning_message(item)
                else:
                    msg = build_midday_message(item)
                content_id = item["id"]
                story_item = None
                evening_item = None
                sleep_item = None
                fasting_reminder = None

            target = min(to_min(str(u["send_time_local"])[:5]), we)
            candidates.append({
                "u": u, "tz": tz, "local_now": local_now, "cat": cat,
                "ws": ws, "we": we, "day_index": day_index, "content_id": content_id,
                "message": msg, "target": target,
                "story_item": story_item, "evening_item": evening_item,
                "sleep_item": sleep_item, "fasting_reminder": fasting_reminder
            })

    # Spread each category cohort evenly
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
            base = {"user_id": c["u"]["id"], "category": c["cat"], "day_index": c["day_index"],
                    "content_id": c["content_id"], "message": c["message"],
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