# النشر الدائم المجاني (Free Permanent Deployment)

> ملاحظة صادقة: لا يوجد ضمان لاستضافة مجانية 24/7 خالدة. الخيارات هنا معروفة الحدود.

## الخيار 1: Oracle Cloud Always Free (أنسب لخدمة مجانية دائمة)
- Oracle Free Tier يعطي VMs ARM Ampere A1 مجاناً دائماً (مع حدود). تحقق من الشروط الحالية قبل الاعتماد.
- الخطوات:
  1. أنشئ حساب Oracle Cloud ومجاني VM (Ubuntu 22.04 أو 24.04).
  2. افتح المنافذ 80/443 فقط في Security List (لا تفتح 5678 للعالم).
  3. ثبّت Docker + Compose على السيرفر.
  4. انسخ المشروع: `docker-compose.prod.yml` + `db/` + `workflows/` + `.env`.
  5. ضع دومين مجاني (مثلاً DuckDNS) ووجّهه لـ IP السيرفر.
  6. شغّل: `docker compose -f docker-compose.prod.yml up -d`.
  7. HTTPS عبر Caddy (موجود كتعليق في الملف) أو Cloudflare Tunnel.

## الخيار 2: VPS رخيص + Cloudflare Tunnel + HTTPS
- أي VPS صغير (1 GB RAM) أو جهازك مع Cloudflare Tunnel.
- Cloudflare Tunnel المجاني يعطيك HTTPS بدون فتح منافذ:
  1. أنشئ Tunnel في Cloudflare Zero Trust.
  2. خذ التوكن وضعه في `.env` كـ `CLOUDFLARE_TUNNEL_TOKEN`.
  3. فعّل خدمة `cloudflared` في `docker-compose.prod.yml`.
  4. اربط دومينك بالتونل (Public Hostname → `http://n8n:5678`).

## الخيار 3: Hugging Face Space (تجربة/ديمو — ليس 24/7 مضمون)
- Space مجاني قد يدخل في نوم (sleep) ويتوقف مؤقتاً.
- التخزين مؤقت: بيانات n8n يجب أن تكون في Postgres خارجي (مثلاً Neon) وليس في قرص الـSpace.
- لا تعتمد عليه لخدمة إنتاجية دائمة بدون مراقبة.

## إبقاء Space مستيقظاً (UptimeRobot)
1. أنشئ حساب مجاني في https://uptimerobot.com.
2. Add New Monitor → نوع HTTP(s).
3. الـ URL: رابط الـSpace، كل 5 دقائق.
4. ⚠️ تحذير: الضغط الدوري قد يخالف شروط خدمة Hugging Face. راجع الشروط قبل الاستخدام، والأفضل استعمال VPS دائم.

## ملاحظات أمنية قبل الإنتاج
- لا ترفع `.env` أو أي توكن إلى Git.
- احفظ `N8N_ENCRYPTION_KEY` في مكان آمن: بدونه لا تفتح الاعتمادات.
- استعمل كلمة سر قوية لـ Postgres، ولا تعرض قاعدة البيانات للعالم.
- عمل نسخ احتياطي يومي: `pg_dump`.
- فعّل الـ workflows فقط بعد الاختبار الكامل.
