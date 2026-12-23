# الرفيق الإسلامي اليومي (Global Islamic Companion) — حزمة النشر

خدمة مجانية 100% (بلا بيع، بلا إعلانات، بلا تتبّع) للتذكير اليومي وتعلّم الإسلام تدريجياً.

## المحتويات
- `workflows/` : 8 workflows جاهزة للاستيراد (كلها غير مفعّلة).
- `db/schema.sql` و `db/migration_personal_counter.sql` : هيكل PostgreSQL.
- `docker-compose.yml` : للتشغيل المحلي (n8n + PostgreSQL + Gotenberg).
- `docker-compose.prod.yml` : للإنتاج (HTTPS عبر proxy/Tunnel).
- `landing/index.html` : صفحة التسجيل الذاتية بالعربية.
- `pdf/` : مولّد PDF عربي مزيّن + خط Amiri (OFL).
- `.env.example` : فارغ تماماً — عبّيه محلياً فقط.
- `csv-template.csv` : قالب بيانات.
- `docs/DEPLOY_Free_AR.md` : خيارات النشر المجاني.

## البدء السريع
1. `cp .env.example .env` وعبّي القيم (مفتاح تشفير قوي، كلمة سر قاعدة البيانات...).
2. `docker compose up -d`
3. افتح http://localhost:5678 وأنشئ حساب المالك.
4. استورد الـ workflows من `workflows/`.
5. اربط الاعتمادات (Telegram / Google Sheets أو PostgreSQL / SMTP / Gemini).
6. راجع المحتوى الديني واعتمده قبل التفعيل.

## قواعد المحتوى الديني
- لا اختراع آيات أو أحاديث، وكل نص مع مصدره ومرجعه ودرجته.
- المسائل الفقهية تُحال لعالم مختص.
- معلومات التقويم الهجري تقريبية وقد تختلف باختلاف رؤية الهلال.

## الأمان
- لا تضع أي توكن في هذه الملفات أو في Git.
- احفظ مفتاح `N8N_ENCRYPTION_KEY` في مكان آمن.
