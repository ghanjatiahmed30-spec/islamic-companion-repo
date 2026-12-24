#!/usr/bin/env python3
"""Queue Worker for GitHub Actions (free capacity).
Claims a batch from message_queue with FOR UPDATE SKIP LOCKED (safe with other workers),
expires messages past their window, sends via Telegram or SMTP, updates state.

Env:
  NEON_DATABASE_URL, TELEGRAM_BOT_TOKEN, SMTP_HOST, SMTP_PORT, SMTP_USER,
  SMTP_PASSWORD, ADMIN_EMAIL, BATCH_SIZE (default 25), DRY_RUN (true/false)
No secret is ever printed.
"""
import json, os, smtplib, ssl, sys, urllib.request, urllib.error
from email.mime.text import MIMEText
from email.header import Header

import psycopg2

DB = os.environ["NEON_DATABASE_URL"]
BATCH = max(1, min(int(os.environ.get("BATCH_SIZE", "25") or 25), 100))
DRY = str(os.environ.get("DRY_RUN", "false")).lower() == "true"

CLAIM = """
WITH claimed AS (
  SELECT id FROM message_queue
  WHERE status='pending' AND scheduled_at <= now()
  ORDER BY scheduled_at
  LIMIT %s
  FOR UPDATE SKIP LOCKED
)
UPDATE message_queue q
SET status='processing', processing_at=now()
FROM claimed c
WHERE q.id = c.id
RETURNING q.id, q.user_id, q.channel, q.category, q.message, q.window_end,
  (SELECT u.telegram_chat_id FROM users u WHERE u.id=q.user_id) AS telegram_chat_id,
  (SELECT u.email FROM users u WHERE u.id=q.user_id) AS email,
  (SELECT u.email_verified FROM users u WHERE u.id=q.user_id) AS email_verified
"""

def send_telegram(chat_id, text):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    body = json.dumps({"chat_id": chat_id, "text": text}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    if not d.get("ok"):
        raise RuntimeError("telegram not ok")

def send_email(to, text):
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "465") or 465)
    user = os.environ["SMTP_USER"]
    pwd = os.environ["SMTP_PASSWORD"]
    msg = MIMEText(text, "plain", "utf-8")
    msg["Subject"] = Header("🌙 برنامجك اليومي — الرفيق الإسلامي", "utf-8")
    msg["From"] = user
    msg["To"] = to
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL(host, port, context=ctx, timeout=30) as s:
        s.login(user, pwd)
        s.sendmail(user, [to], msg.as_string())

def main():
    conn = psycopg2.connect(DB, connect_timeout=30)
    conn.autocommit = False
    claimed = []
    try:
        with conn.cursor() as cur:
            cur.execute(CLAIM, (BATCH,))
            claimed = cur.fetchall()
        conn.commit()
    except Exception:
        conn.rollback(); conn.close(); raise

    stats = {"claimed": len(claimed), "sent": 0, "failed": 0, "expired": 0, "skipped": 0}
    if DRY:
        for row in claimed:
            print("DRY_RUN would process id", row[0], "channel", row[2])
        with conn.cursor() as cur:
            cur.execute("UPDATE message_queue SET status='pending', processing_at=NULL WHERE id = ANY(%s)", ([r[0] for r in claimed],))
        conn.commit(); conn.close()
        print(json.dumps(stats))
        return

    import datetime
    now = datetime.datetime.now(datetime.timezone.utc)
    for row in claimed:
        (mid, uid, channel, cat, message, window_end, tg, email, verified) = row
        try:
            if window_end and now > window_end:
                with conn.cursor() as cur:
                    cur.execute("UPDATE message_queue SET status='expired', error='window expired', processing_at=NULL WHERE id=%s", (mid,))
                conn.commit(); stats["expired"] += 1; continue
            if channel == "telegram" and tg:
                send_telegram(tg, message or "")
            elif channel == "email" and email and verified:
                send_email(email, message or "")
            else:
                with conn.cursor() as cur:
                    cur.execute("UPDATE message_queue SET status='failed', attempts=3, error='no verified destination', processing_at=NULL WHERE id=%s", (mid,))
                conn.commit(); stats["skipped"] += 1; continue
            with conn.cursor() as cur:
                cur.execute("UPDATE message_queue SET status='sent', sent_at=now(), error=NULL, processing_at=NULL WHERE id=%s", (mid,))
            conn.commit(); stats["sent"] += 1
        except Exception as e:
            with conn.cursor() as cur:
                cur.execute("UPDATE message_queue SET attempts=attempts+1, error=%s, processing_at=NULL, status=CASE WHEN attempts+1>=3 THEN 'failed' ELSE 'pending' END WHERE id=%s", (str(e)[:300], mid))
            conn.commit(); stats["failed"] += 1
    conn.close()
    print(json.dumps(stats))

if __name__ == "__main__":
    main()
