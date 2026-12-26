#!/usr/bin/env python3
"""Render-hosted Night Queue Worker for Islamic Companion.

Replaces GitHub Actions night delivery entirely. Runs on Render inside the
existing n8n container, invoked by WF9's night branch every minute.

Claims ONLY pending night rows with FOR UPDATE SKIP LOCKED, generates the
Arabic RTL PDF with make_pdf.py (Amiri font), sends Telegram document and/or
Gmail email with PDF attachment, and marks status='sent' only after confirmed
delivery. Expires late jobs; retries transient failures safely.
"""
import json, os, smtplib, ssl, sys, tempfile, urllib.request
from datetime import datetime, timezone
from email.header import Header
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from zoneinfo import ZoneInfo

import psycopg2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_pdf import generate_night_pdf, get_fasting_reminder

def resolve_db_url():
    if os.environ.get("NEON_DATABASE_URL"):
        return os.environ["NEON_DATABASE_URL"].strip()
    host = os.environ.get("DB_POSTGRESDB_HOST")
    if host:
        user = os.environ.get("DB_POSTGRESDB_USER", "")
        pwd = os.environ.get("DB_POSTGRESDB_PASSWORD", "")
        port = os.environ.get("DB_POSTGRESDB_PORT", "5432")
        name = os.environ.get("DB_POSTGRESDB_DATABASE", "neondb")
        from urllib.parse import quote_plus
        return f"postgresql://{quote_plus(user)}:{quote_plus(pwd)}@{host}:{port}/{name}?sslmode=require"
    raise RuntimeError("No database connection configured")

DB = resolve_db_url()
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "465"))
SMTP_USER = os.environ.get("SMTP_USER") or os.environ.get("ADMIN_EMAIL", "ghanjatiahmed30@gmail.com")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
BATCH = max(1, min(int(os.environ.get("BATCH_SIZE", "5") or 5), 25))

CLAIM = """
WITH claimed AS (
  SELECT id FROM message_queue
  WHERE status='pending' AND category='night' AND scheduled_at <= now()
  ORDER BY scheduled_at
  LIMIT %s
  FOR UPDATE SKIP LOCKED
)
UPDATE message_queue q
SET status='processing', processing_at=now()
FROM claimed c
WHERE q.id = c.id
RETURNING q.id, q.user_id, q.channel, q.category, q.day_index, q.content_id, q.message, q.window_end,
  (SELECT u.telegram_chat_id FROM users u WHERE u.id=q.user_id) AS telegram_chat_id,
  (SELECT u.email FROM users u WHERE u.id=q.user_id) AS email,
  (SELECT u.email_verified FROM users u WHERE u.id=q.user_id) AS email_verified,
  (SELECT u.timezone FROM users u WHERE u.id=q.user_id) AS timezone
"""


def telegram_document(chat_id, pdf_path, caption):
    if not BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN not configured on Render")
    import uuid
    boundary = "----" + uuid.uuid4().hex
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat_id}\r\n",
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n{caption}\r\n",
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"document\"; filename=\"{os.path.basename(pdf_path)}\"\r\nContent-Type: application/pdf\r\n\r\n",
    ]
    with open(pdf_path, "rb") as f:
        payload = "".join(parts).encode() + f.read() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendDocument",
        data=payload,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
    if not d.get("ok"):
        raise RuntimeError("telegram sendDocument not ok")
    return d["result"]["message_id"]


def gmail_attachment(to, subject, text, pdf_path):
    if not SMTP_PASSWORD:
        raise RuntimeError("SMTP_PASSWORD not configured on Render")
    msg = MIMEMultipart()
    msg["Subject"] = Header(subject, "utf-8")
    msg["From"] = SMTP_USER
    msg["To"] = to
    msg.attach(MIMEText(text, "plain", "utf-8"))
    with open(pdf_path, "rb") as f:
        part = MIMEApplication(f.read(), _subtype="pdf")
        part.add_header("Content-Disposition", "attachment", filename=os.path.basename(pdf_path))
        msg.attach(part)
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ctx, timeout=30) as s:
        s.login(SMTP_USER, SMTP_PASSWORD)
        s.sendmail(SMTP_USER, [to], msg.as_string())
    return "delivered"


def build_pdf(conn, uid, day_index, content_id, tz_name, local_date, pdf_path):
    cur = conn.cursor()
    cur.execute("SELECT id, title, arabic_text, source, reference, grading, lesson, type FROM content_library WHERE id=%s", (content_id,))
    story_row = cur.fetchone()
    cur.execute("SELECT id, title, arabic_text, source, reference, grading, type FROM content_library WHERE category='night_adhkar' AND type='dhikr' ORDER BY sort_order")
    pool = cur.fetchall()
    if pool:
        evening_row = pool[(day_index - 1) % len(pool)]
        sleep_row = pool[day_index % len(pool)]
    else:
        evening_row = sleep_row = None

    story_items, lessons = [], []
    if story_row:
        story_items.append({"id": story_row[0], "title": story_row[1], "arabic_text": story_row[2],
                            "source": story_row[3], "reference": story_row[4], "grading": story_row[5], "type": story_row[7]})
        if story_row[6]:
            lessons.append(story_row[6])

    def item(row):
        if not row:
            return None
        return {"id": row[0], "title": row[1], "arabic_text": row[2], "source": row[3], "reference": row[4], "grading": row[5], "type": row[6]}

    generate_night_pdf(
        evening_item=item(evening_row),
        story_items=story_items,
        lesson_texts=lessons,
        sleep_item=item(sleep_row),
        fasting_reminder=get_fasting_reminder(local_date),
        day_index=day_index,
        local_date=local_date,
        user_tz=ZoneInfo(tz_name or "Africa/Tunis"),
        output_path=pdf_path,
    )
    if not os.path.exists(pdf_path) or os.path.getsize(pdf_path) < 500:
        raise RuntimeError("PDF generation failed")
    with open(pdf_path, "rb") as f:
        if not f.read(5).startswith(b"%PDF-"):
            raise RuntimeError("invalid PDF header")


def main():
    conn = psycopg2.connect(DB, connect_timeout=30)
    conn.autocommit = False
    try:
        with conn.cursor() as hc:
            hc.execute("INSERT INTO app_settings (key, value, updated_at) VALUES ('render_night_worker_heartbeat', now()::text, now()) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value, updated_at=now()")
        conn.commit()
    except Exception:
        conn.rollback()
    try:
        with conn.cursor() as cur:
            cur.execute(CLAIM, (BATCH,))
            claimed = cur.fetchall()
        conn.commit()
    except Exception:
        conn.rollback(); conn.close(); raise

    stats = {"claimed": len(claimed), "sent": 0, "failed": 0, "expired": 0, "skipped": 0}
    now = datetime.now(timezone.utc)
    for row in claimed:
        (mid, uid, channel, cat, day_index, content_id, message, window_end, tg, email, verified, tz) = row
        pdf_path = os.path.join(tempfile.gettempdir(), f"render_night_{mid}.pdf")
        try:
            if window_end and now > window_end:
                with conn.cursor() as cur:
                    cur.execute("UPDATE message_queue SET status='expired', error='window expired', processing_at=NULL WHERE id=%s", (mid,))
                    cur.execute("INSERT INTO delivery_log (user_id, channel, category, content_id, day_index, delivery_date, status, error) VALUES (%s,%s,%s,%s,%s,CURRENT_DATE,'expired','window expired') ON CONFLICT DO NOTHING", (uid, channel, cat, content_id, day_index))
                conn.commit(); stats["expired"] += 1; continue

            tz_name = tz or "Africa/Tunis"
            local_date = now.astimezone(ZoneInfo(tz_name)).date()
            build_pdf(conn, uid, day_index, content_id, tz_name, local_date, pdf_path)
            caption = f"🌙 تذكير الليل — اليوم {day_index}\nالأذكار المسائية، قصة اليوم مع العبرة، وأذكار النوم."
            subject = f"تذكير الليل — اليوم {day_index} — الرفيق الإسلامي"

            if channel == "telegram" and tg:
                telegram_document(tg, pdf_path, caption)
            elif channel == "email" and email and verified:
                gmail_attachment(email, subject, caption, pdf_path)
            else:
                with conn.cursor() as cur:
                    cur.execute("UPDATE message_queue SET status='failed', attempts=3, error='no verified destination', processing_at=NULL WHERE id=%s", (mid,))
                    cur.execute("INSERT INTO delivery_log (user_id, channel, category, content_id, day_index, delivery_date, status, error) VALUES (%s,%s,%s,%s,%s,CURRENT_DATE,'failed','no verified destination') ON CONFLICT DO NOTHING", (uid, channel, cat, content_id, day_index))
                conn.commit(); stats["skipped"] += 1; continue

            with conn.cursor() as cur:
                cur.execute("UPDATE message_queue SET status='sent', sent_at=now(), error=NULL, processing_at=NULL WHERE id=%s", (mid,))
                cur.execute("INSERT INTO delivery_log (user_id, channel, category, content_id, day_index, delivery_date, status) VALUES (%s,%s,%s,%s,%s,CURRENT_DATE,'sent') ON CONFLICT DO NOTHING", (uid, channel, cat, content_id, day_index))
            conn.commit(); stats["sent"] += 1
        except Exception as e:
            conn.rollback()
            with conn.cursor() as cur:
                cur.execute("UPDATE message_queue SET attempts=attempts+1, error=%s, processing_at=NULL, status=CASE WHEN attempts+1>=3 THEN 'failed' ELSE 'pending' END WHERE id=%s", (str(e)[:300], mid))
                cur.execute("INSERT INTO delivery_log (user_id, channel, category, content_id, day_index, delivery_date, status, error) VALUES (%s,%s,%s,%s,%s,CURRENT_DATE,'failed',%s) ON CONFLICT DO NOTHING", (uid, channel, cat, content_id, day_index, str(e)[:300]))
            conn.commit(); stats["failed"] += 1
        finally:
            try: os.remove(pdf_path)
            except Exception: pass
    conn.close()
    print(json.dumps(stats))


if __name__ == "__main__":
    if "--loop" in sys.argv:
        import time
        while True:
            try:
                main()
            except Exception as e:
                print("night worker error:", str(e)[:200], flush=True)
            time.sleep(60)
    else:
        main()
