# Railway — Queue Worker فقط (Worker-Only)

هذه النسخة تشغّل **Workflow 9 (Queue Worker)** فقط، وتشارك نفس قاعدة Neon مع نسخة Render.
بفضل `FOR UPDATE SKIP LOCKED`، العاملان لا يرسلان نفس الرسالة أبداً.

## الملفات
- `Dockerfile` — صورة n8n الرسمية، `WORKER_ONLY=true`، المنفذ من `$PORT`.
- `worker-entrypoint.sh` — يضبط Neon، يستورد WF9 فقط، يعطّل الـ production webhooks، ولا يشغّل أي producer.
- `.env.example` — فارغ (عبّيه في Railway Variables فقط).

## خطوات النشر
1. Railway → New Project → Deploy from GitHub repo `islamic-companion-repo`.
2. Settings → Root Directory = `railway` (حتى يستعمل هذا الـ Dockerfile).
3. Variables:
   - `NEON_DATABASE_URL` (نفس القيمة)
   - `N8N_ENCRYPTION_KEY` (نفس المفتاح بالضبط!)
   - `BATCH_SIZE=25`, `MAX_USERS=200`, `N8N_CONCURRENCY_PRODUCTION_LIMIT=1`
   - اختياري: `ACTIVATE_WORKER=true` لتفعيل WF9 تلقائياً بعد الاختبار.
4. Generate Domain غير مطلوب (عامل بلا واجهة عامة).
5. Deploy.

## تحذيرات مهمة
- **مشاركة نفس قاعدة البيانات بين نسختين n8n (Render + Railway) غير موصى بها رسمياً** إلا في وضع Queue Mode (Redis + workers). راقب تضارب المهام والجدولة.
- لا تفعّل في نسخة Railway أي workflow غير WF9، ولا تفعّل Telegram triggers فيها (تعارض webhook مع Render).
- للاختبار: اترك `ACTIVATE_WORKER` غير مضبوط حتى تراجع السجلات.
