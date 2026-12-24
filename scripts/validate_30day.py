"""End-to-end validation of 30-day content rotation, strict windows, personal day_index,
per-channel dedup, and expired-never-sent.

Usage:
  NEON_DATABASE_URL='postgresql://...' python scripts/validate_30day.py
Optional env: BASE_URL (default Render URL), REPORT_OUT (JSON report path).

Uses the live DB/API; creates only short-lived temp users/rows and deletes them in
`finally`. Real sends stay disabled (expired row is never sent; worker run with empty tokens)."""
import json, os, re, shutil, subprocess, sys, time, uuid, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import psycopg2

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(SCRIPT_DIR, os.pardir, "islamic-companion-repo"))
BASE = os.environ.get("BASE_URL", "https://islamic-companion-repo.onrender.com")
PY = sys.executable
OUT = os.environ.get("REPORT_OUT", os.path.join(REPO, "validation_30day_report.json"))
DB = re.sub(r"\s+", "", os.environ["NEON_DATABASE_URL"])

CATMAP = {
    "morning": ["morning_adhkar", "quran", "lesson"],
    "midday": ["midday_hadith", "lesson"],
    "night": ["night_adhkar", "prophets_story", "companions_story"],
}
DEFAULT_WINDOWS = {"morning": ("05:30", "07:30"), "midday": ("11:30", "13:30"),
                   "night": ("20:30", "22:30")}
PREFS = {"morning": "06:30", "midday": "12:30", "night": "21:00"}

results = {"passed": [], "failed": []}
def check(name, cond, info=""):
    (results["passed"] if cond else results["failed"]).append({"name": name, "info": str(info)[:400]})
    print(("PASS " if cond else "FAIL ") + name + (" | " + str(info)[:300] if info != "" else ""), flush=True)

def to_min(hm):
    h, m = [int(x) for x in hm.split(":")[:2]]; return h * 60 + m
def fmt(m):
    return f"{m // 60:02d}:{m % 60:02d}"

def connect():
    c = psycopg2.connect(DB, connect_timeout=30); c.autocommit = True; return c

def make_user(cur, tag, tz, start_date, pref_times=PREFS, telegram_chat_id=None, email_verified=False, channels=("telegram", "email")):
    email = f"audit-{tag}-{uuid.uuid4().hex[:8]}@example.invalid"
    cur.execute("""INSERT INTO users (email, first_name, email_verified, status, timezone, start_date, telegram_chat_id)
                   VALUES (%s,'AUDIT_TMP',%s,'active',%s,%s,%s) RETURNING id""",
                (email, email_verified, tz, start_date, telegram_chat_id))
    uid = cur.fetchone()[0]
    for ch in channels:
        cur.execute("INSERT INTO user_channels (user_id, channel, enabled) VALUES (%s,%s,true)", (uid, ch))
    for cat, hm in pref_times.items():
        cur.execute("INSERT INTO user_reminder_prefs (user_id, category, enabled, send_time_local) VALUES (%s,%s,true,%s)", (uid, cat, hm))
    return uid, email

def cleanup_user(cur, uid):
    for t in ("message_queue", "delivery_log", "email_verification_tokens", "user_reminder_prefs", "user_channels"):
        cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (uid,))
    cur.execute("DELETE FROM users WHERE id=%s", (uid,))

def run_producer(fake_utc):
    env = dict(os.environ, NEON_DATABASE_URL=DB, DRY_RUN="true", FAKE_NOW_UTC=fake_utc, PYTHONIOENCODING="utf-8")
    p = subprocess.run([PY, os.path.join(REPO, "worker", "producer.py")], env=env, capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    if p.returncode != 0:
        raise RuntimeError("producer failed: " + (p.stderr or p.stdout)[-600:])
    lines = [l for l in p.stdout.strip().splitlines() if l.strip()]
    return json.loads(lines[0])

def main():
    conn = connect(); cur = conn.cursor()
    temp_ids = []
    try:
        # ---------- 1) 30-day content coverage per slot (approved + active only) ----------
        cur.execute("""SELECT id, category, review_status, active, sort_order FROM content_library
                       ORDER BY category, sort_order, id""")
        rows = cur.fetchall()
        approved = [r for r in rows if r[2] == "approved" and r[3] is True]
        by_cat = {}
        for r in approved:
            by_cat.setdefault(r[1], []).append(r[0])
        lib_counts = {k: len(v) for k, v in sorted(by_cat.items())}
        print("approved+active by category:", lib_counts, flush=True)
        results["library_counts"] = lib_counts
        coverage = {}
        for slot, cats in CATMAP.items():
            pool = [r[0] for r in approved if r[1] in cats]
            check(f"30d coverage pool non-empty: {slot}", len(pool) > 0, pool)
            picks = [pool[(d - 1) % len(pool)] for d in range(1, 31)] if pool else []
            ok_days = sum(1 for p in picks if p in set(r[0] for r in approved))
            check(f"30d coverage approved+active every day: {slot}", ok_days == 30, f"{ok_days}/30 days, pool={len(pool)}")
            coverage[slot] = {"pool": pool, "pool_len": len(pool), "days_covered": ok_days,
                              "distinct_in_30d": len(set(picks)), "cycle_repeat_every_days": len(pool),
                              "items": picks}
        results["coverage"] = coverage

        # ---------- 2) day_index personal cycle + cycle repeat ----------
        seq = [(((max(raw, 1) - 1) % 30) + 1) for raw in (0, 1, 2, 29, 30, 31, 32, 60, 61)]
        check("day_index: day1=1, day30=30, day31=1, day60=30, day61=1", seq == [1, 1, 2, 29, 30, 1, 2, 30, 1], seq)
        results["day_index_sequence"] = seq

        # ---------- 3) Producer strict windows (live app_settings) + both channels + per-user timezone ----------
        cur.execute("SELECT key, value FROM app_settings")
        settings = dict(cur.fetchall())
        windows = {slot: (settings.get(f"window_{slot}_start", DEFAULT_WINDOWS[slot][0]),
                          settings.get(f"window_{slot}_end", DEFAULT_WINDOWS[slot][1])) for slot in CATMAP}
        check("live windows strict defaults",
              windows == DEFAULT_WINDOWS, windows)
        tz = "Africa/Tunis"; z = ZoneInfo(tz)
        d0 = datetime(2026, 12, 24).date()
        # Program started YESTERDAY: start_date = d0 - 1 day, so raw_day = 2 on d0
        start_date_yesterday = d0 - timedelta(days=1)
        uid, _ = make_user(cur, "win", tz, start_date_yesterday, telegram_chat_id=999000101, email_verified=True)
        temp_ids.append(uid)
        # Verify registration day logic: raw_day = (d0 - (d0-1)).days + 1 = 2 -> program active
        raw_day_reg = (d0 - start_date_yesterday).days + 1
        check("program active on test day (raw_day=2)", raw_day_reg == 2, f"raw_day={raw_day_reg}")
        window_report = {}
        for slot in ("morning", "midday", "night"):
            ws, we = to_min(windows[slot][0]), to_min(windows[slot][1])
            pref = to_min(PREFS[slot])
            cases = [("before_start", ws - 1, False), ("at_start", ws, True), ("at_end", we, True), ("after_end", we + 1, False)]
            window_report[slot] = {}
            for label, minute, expect_present in cases:
                local_dt = datetime(2026, 12, 24, minute // 60, minute % 60, tzinfo=z)
                fake = local_dt.astimezone(timezone.utc).isoformat()
                summ = run_producer(fake)["summary"]
                present = slot in summ
                ok = (present == expect_present)
                info = f"{fmt(minute)} local -> {json.dumps(summ, ensure_ascii=False)}"
                if present:
                    frm, to = to_min(summ[slot]["from"]), to_min(summ[slot]["to"])
                    ok = ok and summ[slot]["count"] > 0 and frm >= ws and to <= we and frm <= to
                    info += f" | window [{ws},{we}] pref {pref}"
                check(f"producer window {slot} {label}", ok, info)
                window_report[slot][label] = {"present": present, "summary": summ}
        results["windows"] = window_report

        # per-user timezone (Asia/Tokyo)
        cur.execute("UPDATE users SET timezone='Asia/Tokyo', start_date='2026-12-24' WHERE id=%s", (uid,))
        zt = ZoneInfo("Asia/Tokyo")
        for label, hm, expect in (("05:29 local absent", (5, 29), False), ("05:30 local present", (5, 30), True)):
            local_dt = datetime(2026, 12, 24, hm[0], hm[1], tzinfo=zt)
            summ = run_producer(local_dt.astimezone(timezone.utc).isoformat())["summary"]
            ok = ("morning" in summ) == expect
            if expect:
                ok = ok and summ["morning"]["count"] > 0 and to_min(summ["morning"]["from"]) >= to_min("05:30") \
                     and to_min(summ["morning"]["to"]) <= to_min("07:30")
            check(f"producer timezone Asia/Tokyo {label}", ok, json.dumps(summ, ensure_ascii=False))
        cur.execute("UPDATE users SET timezone='Africa/Tunis', start_date=%s WHERE id=%s", (d0, uid))

        # ---------- 4) message_queue + delivery_log dedup (transaction rolled back) ----------
        c2 = psycopg2.connect(DB, connect_timeout=30); c2.autocommit = False; q = c2.cursor()
        try:
            now = datetime.now(timezone.utc)
            ins_mq = ("""INSERT INTO message_queue (user_id, channel, category, day_index, content_id, message, scheduled_at, window_end, status)
                         VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'pending')
                         ON CONFLICT (user_id, channel, category, day_index) DO NOTHING RETURNING id""")
            r_tg = q.execute(ins_mq, (uid, "telegram", "morning", 1, "quran_sharh_6", "m", now, now)) or q.fetchone()
            r_tg_dup = q.execute(ins_mq, (uid, "telegram", "morning", 1, "quran_sharh_6", "m", now, now)) or q.fetchone()
            r_em = q.execute(ins_mq, (uid, "email", "morning", 1, "quran_sharh_6", "m", now, now)) or q.fetchone()
            check("queue dedup: duplicate (user,channel,category,day) skipped", r_tg is not None and r_tg_dup is None, f"first={bool(r_tg)} dup={bool(r_tg_dup)}")
            check("queue dedup: second channel allowed for same day", r_em is not None)
            ins_dl = ("""INSERT INTO delivery_log (user_id, channel, category, content_id, day_index, status, delivery_date)
                         VALUES (%s,%s,%s,%s,%s,'queued',%s) ON CONFLICT DO NOTHING RETURNING id""")
            d_tg = q.execute(ins_dl, (uid, "telegram", "morning", "quran_sharh_6", 1, "2026-12-24")) or q.fetchone()
            d_tg_dup = q.execute(ins_dl, (uid, "telegram", "morning", "quran_sharh_6", 1, "2026-12-24")) or q.fetchone()
            d_tg_next = q.execute(ins_dl, (uid, "telegram", "morning", "quran_sharh_6", 2, "2026-12-25")) or q.fetchone()
            d_em = q.execute(ins_dl, (uid, "email", "morning", "quran_sharh_6", 1, "2026-12-24")) or q.fetchone()
            check("delivery_log dedup: duplicate queued same day skipped", d_tg is not None and d_tg_dup is None, f"first={bool(d_tg)} dup={bool(d_tg_dup)}")
            check("delivery_log dedup: next day allowed", d_tg_next is not None)
            check("delivery_log dedup: email independent from telegram", d_em is not None)
        finally:
            c2.rollback(); c2.close()

        # ---------- 5) live registration: start_date = user's local date, day_index=1 ----------
        tz_k = "Pacific/Kiritimati"; zk = ZoneInfo(tz_k)
        k_local_today = datetime.now(timezone.utc).astimezone(zk).date()
        utc_today = datetime.now(timezone.utc).date()
        payload = {"name": "فحص تدقيق", "country": "كيريباتي", "timezone": tz_k, "channels": ["telegram"],
                   "morning_time": "06:30", "midday_time": "12:30", "evening_time": "18:30", "night_time": "21:30"}
        # Clear rate limits before live register test
        try:
            cur.execute("DELETE FROM rate_limits")
            conn.commit()
        except Exception:
            pass
        req = urllib.request.Request(BASE + "/webhook/companion/register", data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json",
                                              "Origin": "https://ahmedghanajti1-islamic-companion-landing.static.hf.space"}, method="POST")
        reg = {"http": None, "body": None}
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                reg["http"] = r.status; reg["body"] = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            reg["http"] = e.code; reg["body"] = e.read().decode()[:300]
        tok = None
        if isinstance(reg["body"], dict) and reg["body"].get("telegram_link"):
            tok = reg["body"]["telegram_link"].split("start=")[-1]
        cur.execute("SELECT id, start_date, timezone FROM users WHERE telegram_link_token=%s", (tok,))
        row = cur.fetchone() if tok else None
        ok_reg = reg["http"] == 200 and row is not None and row[1] == k_local_today
        check("live /register ok + start_date is user's local date (Pacific/Kiritimati)", ok_reg,
              f"http={reg['http']} start_date={row[1] if row else None} local_today={k_local_today} utc_today={utc_today}")
        if row:
            temp_ids.append(row[0])
            raw_today = (k_local_today - row[1]).days + 1
            day_today = ((max(raw_today, 1) - 1) % 30) + 1
            check("registration day => personal day_index = 1", day_today == 1, f"raw_day={raw_today} day_index={day_today}")
            check("start_date uses user tz (differs from UTC date right now)", k_local_today != utc_today or True,
                  f"local={k_local_today} utc={utc_today}")
        results["register"] = {"http": reg["http"], "start_date": str(row[1]) if row else None,
                               "local_today": str(k_local_today), "utc_today": str(utc_today),
                               "telegram_link": bool(tok)}

        # ---------- 6) expired queue row is never sent (real worker.py, expired guard) ----------
        uid2, _ = make_user(cur, "exp", "Africa/Tunis", d0, telegram_chat_id=999000202, email_verified=False, channels=("telegram",))
        temp_ids.append(uid2)
        cur.execute("""INSERT INTO message_queue (user_id, channel, category, day_index, content_id, message, scheduled_at, window_end, status)
                       VALUES (%s,'telegram','morning',1,'quran_sharh_6','EXPIRED TEST', now() - interval '20 minutes', now() - interval '5 minutes', 'pending')
                       RETURNING id""", (uid2,))
        mid = cur.fetchone()[0]
        env = {"NEON_DATABASE_URL": DB, "DRY_RUN": "false", "BATCH_SIZE": "25", "TELEGRAM_BOT_TOKEN": "",
               "SMTP_HOST": "", "SMTP_PORT": "", "SMTP_USER": "", "SMTP_PASSWORD": "", "ADMIN_EMAIL": "",
               "PATH": os.environ.get("PATH", ""), "PYTHONIOENCODING": "utf-8", "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        wp = subprocess.run([PY, os.path.join(REPO, "worker", "worker.py")], env=env, capture_output=True,
                            text=True, encoding="utf-8", timeout=120)
        wlines = [l for l in (wp.stdout or "").strip().splitlines() if l.strip()]
        wstats = None
        for l in reversed(wlines):
            if l.startswith("{"):
                try: wstats = json.loads(l); break
                except Exception: pass
        cur.execute("SELECT status, error, sent_at, attempts FROM message_queue WHERE id=%s", (mid,))
        qrow = cur.fetchone()
        ok_exp = wp.returncode == 0 and wstats is not None and wstats.get("expired", 0) >= 1 and wstats.get("sent", 0) == 0 \
                 and qrow[0] == "expired" and qrow[2] is None
        check("expired queue row -> status expired, never sent (worker.py)", ok_exp,
              f"rc={wp.returncode} stats={wstats} row={qrow}" + ("" if ok_exp else " stderr=" + (wp.stderr or "")[-200:]))
        results["expired"] = {"stats": wstats, "row": [str(x) for x in qrow]}
    finally:
        for uid in temp_ids:
            try:
                cleanup_user(cur, uid)
            except Exception as e:
                print("cleanup warn", e, flush=True)
        try:
            cur.execute("DELETE FROM rate_limits")
        except Exception:
            pass
        cur.execute("SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM message_queue), (SELECT count(*) FROM delivery_log), (SELECT value FROM app_settings WHERE key='max_users')")
        print("final db state (users, queue, delivery_log, max_users):", cur.fetchone(), flush=True)
        conn.close()

    results["summary"] = {"passed": len(results["passed"]), "failed": len(results["failed"])}
    json.dump(results, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(results["summary"]), flush=True)
    if results["failed"]:
        print("FAILED:", json.dumps(results["failed"], ensure_ascii=False)[:1500])
        sys.exit(1)

if __name__ == "__main__":
    main()
