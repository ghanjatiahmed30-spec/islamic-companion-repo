#!/usr/bin/env python3
"""Queue Worker for GitHub Actions (free capacity).
Claims a batch from message_queue with FOR UPDATE SKIP LOCKED (safe with other workers),
expires messages past their window, sends via Telegram or SMTP, updates state.

Night messages: one complete PDF (evening adhkar + story + lesson + sleep adhkar + tomorrow info)
sent as a Telegram document or email attachment.

Env:
  NEON_DATABASE_URL, TELEGRAM_BOT_TOKEN, SMTP_HOST, SMTP_PORT, SMTP_USER,
  SMTP_PASSWORD, ADMIN_EMAIL, BATCH_SIZE (default 25), DRY_RUN (true/false)
No secret is ever printed.
"""
import json, os, smtplib, ssl, sys, urllib.request, urllib.error
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from email.header import Header
from datetime import datetime, timezone

import psycopg2

DB = os.environ["NEON_DATABASE_URL"]
BATCH = max(1, min(int(os.environ.get("BATCH_SIZE", "25") or 25), 100))
DRY = str(os.environ.get("DRY_RUN", "true")).lower() == "true"

# PDF support (lazy import so DRY_RUN checks don't fail)
try:
    from make_pdf import generate_night_pdf, get_fasting_reminder
    PDF_AVAILABLE = True
except Exception:
    PDF_AVAILABLE = False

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
RETURNING q.id, q.user_id, q.channel, q.category, q.day_index, q.content_id, q.message, q.window_end,
  (SELECT u.telegram_chat_id FROM users u WHERE u.id=q.user_id) AS telegram_chat_id,
  (SELECT u.email FROM users u WHERE u.id=q.user_id) AS email,
  (SELECT u.email_verified FROM users u WHERE u.id=q.user_id) AS email_verified,
  (SELECT u.timezone FROM users u WHERE u.id=q.user_id) AS timezone
"""

def send_telegram_text(chat_id, text):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    body = json.dumps({"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    if not d.get("ok"):
        raise RuntimeError("telegram not ok")

def send_telegram_pdf(chat_id, pdf_path, caption):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    import uuid
    boundary = "----" + uuid.uuid4().hex

    parts = []
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat_id}\r\n")
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n{caption}\r\n")
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"document\"; filename=\"{os.path.basename(pdf_path)}\"\r\nContent-Type: application/pdf\r\n")

    header = "".join(parts).encode()
    footer = f"\r\n--{boundary}--\r\n".encode()

    with open(pdf_path, "rb") as f:
        file_data = f.read()

    body = header + file_data + footer
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendDocument", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
    if not d.get("ok"):
        raise RuntimeError("telegram pdf not ok")

def send_email(to, subject, text, pdf_path=None):
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "465") or 465)
    user = os.environ["SMTP_USER"]
    pwd = os.environ["SMTP_PASSWORD"]

    if pdf_path:
        msg = MIMEMultipart()
        msg["Subject"] = Header(subject, "utf-8")
        msg["From"] = user
        msg["To"] = to
        msg.attach(MIMEText(text, "plain", "utf-8"))
        with open(pdf_path, "rb") as f:
            part = MIMEApplication(f.read(), _subtype="pdf")
            part.add_header("Content-Disposition", "attachment", filename=os.path.basename(pdf_path))
            msg.attach(part)
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL(host, port, context=ctx, timeout=30) as s:
            s.login(user, pwd)
            s.sendmail(user, [to], msg.as_string())
    else:
        msg = MIMEText(text, "plain", "utf-8")
        msg["Subject"] = Header(subject, "utf-8")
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

    import datetime, tempfile
    now = datetime.datetime.now(datetime.timezone.utc)
    for row in claimed:
        (mid, uid, channel, cat, day_index, content_id, message, window_end, tg, email, verified, tz) = row
        try:
            if window_end and now > window_end:
                with conn.cursor() as cur:
                    cur.execute("UPDATE message_queue SET status='expired', error='window expired', processing_at=NULL WHERE id=%s", (mid,))
                    cur.execute("INSERT INTO delivery_log (user_id, channel, category, content_id, day_index, delivery_date, status, error) VALUES (%s,%s,%s,%s,%s,CURRENT_DATE,'expired','window expired') ON CONFLICT DO NOTHING", (uid, channel, cat, content_id, day_index))
                conn.commit(); stats["expired"] += 1; continue

            # ---------- NIGHT: send PDF ----------
            if cat == "night" and PDF_AVAILABLE:
                tz = ZoneInfo(tz or "Africa/Tunis")
                local_now = now.astimezone(tz)
                local_date = local_now.date()

                # Build PDF path
                pdf_path = os.path.join(tempfile.gettempdir(), f"night_{uid}_{day_index}.pdf")

                # We need the full story/adhkar data to build the PDF.
                # The message field already contains the composed text; we reconstruct
                # from content_library for proper PDF sections.
                cur2 = conn.cursor()
                cur2.execute("SELECT id, category, title, arabic_text, source, reference, grading, lesson, type, sort_order FROM content_library WHERE id=%s", (content_id,))
                story_row = cur2.fetchone()
                # Match producer's day_index-based selection for evening and sleep adhkar
                cur2.execute("SELECT id, category, title, arabic_text, source, reference, grading, type FROM content_library WHERE category='night_adhkar' AND type='dhikr' ORDER BY sort_order")
                evening_pool = cur2.fetchall()
                if evening_pool:
                    evening_row = evening_pool[(day_index - 1) % len(evening_pool)]
                    sleep_row = evening_pool[day_index % len(evening_pool)]
                else:
                    evening_row = None
                    sleep_row = None

                story_items = []
                lesson_texts = []
                if story_row:
                    story_items.append({
                        "id": story_row[0], "title": story_row[2], "arabic_text": story_row[3],
                        "source": story_row[4], "reference": story_row[5], "grading": story_row[6],
                        "type": story_row[8]
                    })
                    if story_row[7]:
                        lesson_texts.append(story_row[7])

                evening_item = None
                if evening_row:
                    evening_item = {"id": evening_row[0], "title": evening_row[2], "arabic_text": evening_row[3],
                                    "source": evening_row[4], "reference": evening_row[5], "grading": evening_row[6],
                                    "type": evening_row[8]}

                sleep_item = None
                if sleep_row:
                    sleep_item = {"id": sleep_row[0], "title": sleep_row[2], "arabic_text": sleep_row[3],
                                  "source": sleep_row[4], "reference": sleep_row[5], "grading": sleep_row[6],
                                  "type": sleep_row[8]}

                fasting = get_fasting_reminder(local_date)

                generate_night_pdf(
                    evening_item=evening_item,
                    story_items=story_items,
                    lesson_texts=lesson_texts,
                    sleep_item=sleep_item,
                    fasting_reminder=fasting,
                    day_index=day_index,
                    local_date=local_date,
                    user_tz=tz,
                    output_path=pdf_path,
                )

                caption = f"🌙 تذكير الليل — اليوم {day_index}\nالأذكار المسائية، قصة اليوم مع العبرة، وأذكار النوم."

                if channel == "telegram" and tg:
                    send_telegram_pdf(tg, pdf_path, caption)
                elif channel == "email" and email and verified:
                    send_email(email, f"تذكير الليل — اليوم {day_index} — الرفيق الإسلامي", caption, pdf_path=pdf_path)
                else:
                    with conn.cursor() as cur:
                        cur.execute("UPDATE message_queue SET status='failed', attempts=3, error='no verified destination', processing_at=NULL WHERE id=%s", (mid,))
                        cur.execute("INSERT INTO delivery_log (user_id, channel, category, content_id, day_index, delivery_date, status, error) VALUES (%s,%s,%s,%s,%s,CURRENT_DATE,'failed','no verified destination') ON CONFLICT DO NOTHING", (uid, channel, cat, content_id, day_index))
                    conn.commit(); stats["skipped"] += 1
                    try:
                        os.remove(pdf_path)
                    except Exception:
                        pass
                    continue

                try:
                    os.remove(pdf_path)
                except Exception:
                    pass

                with conn.cursor() as cur:
                    cur.execute("UPDATE message_queue SET status='sent', sent_at=now(), error=NULL, processing_at=NULL WHERE id=%s", (mid,))
                    cur.execute("INSERT INTO delivery_log (user_id, channel, category, content_id, day_index, delivery_date, status) VALUES (%s,%s,%s,%s,%s,CURRENT_DATE,'sent') ON CONFLICT DO NOTHING", (uid, channel, cat, content_id, day_index))
                conn.commit(); stats["sent"] += 1
                continue

            # ---------- MORNING / MIDDAY: text message ----------
            if channel == "telegram" and tg:
                send_telegram_text(tg, message or "")
            elif channel == "email" and email and verified:
                send_email(email, "🌿 برنامجك اليومي — الرفيق الإسلامي", message or "")
            else:
                with conn.cursor() as cur:
                    cur.execute("UPDATE message_queue SET status='failed', attempts=3, error='no verified destination', processing_at=NULL WHERE id=%s", (mid,))
                    cur.execute("INSERT INTO delivery_log (user_id, channel, category, content_id, day_index, delivery_date, status, error) VALUES (%s,%s,%s,%s,%s,CURRENT_DATE,'failed','no verified destination') ON CONFLICT DO NOTHING", (uid, channel, cat, content_id, day_index))
                conn.commit(); stats["skipped"] += 1
                continue

            with conn.cursor() as cur:
                cur.execute("UPDATE message_queue SET status='sent', sent_at=now(), error=NULL, processing_at=NULL WHERE id=%s", (mid,))
                cur.execute("INSERT INTO delivery_log (user_id, channel, category, content_id, day_index, delivery_date, status) VALUES (%s,%s,%s,%s,%s,CURRENT_DATE,'sent') ON CONFLICT DO NOTHING", (uid, channel, cat, content_id, day_index))
            conn.commit(); stats["sent"] += 1

        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            with conn.cursor() as cur:
                cur.execute("UPDATE message_queue SET attempts=attempts+1, error=%s, processing_at=NULL, status=CASE WHEN attempts+1>=3 THEN 'failed' ELSE 'pending' END WHERE id=%s", (str(e)[:300], mid))
                cur.execute("INSERT INTO delivery_log (user_id, channel, category, content_id, day_index, delivery_date, status, error) VALUES (%s,%s,%s,%s,%s,CURRENT_DATE,'failed',%s) ON CONFLICT DO NOTHING", (uid, channel, cat, content_id, day_index, str(e)[:300]))
            conn.commit(); stats["failed"] += 1
    conn.close()
    print(json.dumps(stats))

if __name__ == "__main__":
    main()