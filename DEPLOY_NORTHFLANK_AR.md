# نشر Northflank (n8n فقط)

## 1) الصورة
- `C:\n8n\Dockerfile` يستعمل الصورة الرسمية `docker.n8n.io/n8nio/n8n:latest`.
- n8n يستمع على المنفذ **5678** (`ENV N8N_PORT=5678`، و`EXPOSE 5678`).

## 2) Build & push
```bash
# من مجلد C:\n8n
docker build -t <registry>/islamic-companion-n8n:latest .
docker push <registry>/islamic-companion-n8n:latest
```
(أو اربط Northflank مباشرة بمستودع GitHub وسيبني من الـ Dockerfile.)

## 3) إعدادات Northflank
- Service type: **Deployment** (دائم، ليس Job).
- Port: **5678** (HTTP).
- Health check: `GET /healthz` على 5678.
- Volume (اختياري): `/home/node/.n8n` (وإن استعملت Neon، n8n نفسه يمكن أن يعتمد عليها).

### Environment Variables (تُضبط في لوحة Northflank، لا داخل الصورة)
- `N8N_ENCRYPTION_KEY` (سر) — نفس المفتاح المحلي.
- `NEON_DATABASE_URL` (سر) — لربط قواعد المعطيات.
- `WEBHOOK_URL` = `https://<your-northflank-domain>/`
- `N8N_HOST` = `<your-northflank-domain>` (بدون https)
- `N8N_PROTOCOL` = `https`
- `TELEGRAM_BOT_TOKEN` (سر) لـ Telegram nodes عبر env أو اعتماد n8n الداخلي.
- `SMTP_HOST` / `SMTP_PORT` / `SMTP_PASSWORD` / `ADMIN_EMAIL` للبريد.

> الاعتمادات الأفضل إدارتها داخل n8n Credentials، والمتغيرات هنا للـ nodes التي تقرأ env فقط.

## 4) ملاحظات أمنية
- لا ترفع `.env`, `local-secrets.txt`, `deploy-secrets.txt` إلى GitHub (مستثناة في `.dockerignore` و`.gitignore`).
- احفظ `N8N_ENCRYPTION_KEY`: بدونه لا تفتح الاعتمادات.
- فعّل HTTPS دومين Northflank (مشمول عادة)، ولا تفتح 5678 للعالم مباشرة إلا عبر الدومين.
- لا تفعّل أي workflow قبل الاختبار.

## 5) بعد النشر
- افتح `https://<domain>/` → أنشئ Owner.
- استورد الـ workflows من `public-release/workflows/`.
- اربط الاعتمادات وأجرِ اختبارات Dry-run قبل التفعيل.
