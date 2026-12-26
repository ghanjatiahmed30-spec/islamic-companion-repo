# الرفيق الإسلامي اليومي (Global Islamic Companion) — نسخة مجانية 100%

خدمة خيرية مجانية بلا إعلانات ولا بيع ولا تتبّع: صفحة تسجيل عربية (RTL) بثلاثية أبعاد خفيفة، تذكيرات يومية (أذكار صباح/مساء، حديث الظهر، أذكار النوم، قرآن، دعاء) عبر تيليجرام والبريد، بعدّاد أيام فردي لكل مستخدم وطابور رسائل ذكي يتحمّل الاستضافة المجانية الصغيرة.

## الروابط الحيّة
- صفحة الهبوط (Hugging Face Static Space): https://ahmedghanajti1-islamic-companion-landing.static.hf.space/
- خدمة n8n (Render Free): https://islamic-companion-repo.onrender.com
- السعة: `GET /webhook/companion/capacity` → `{"current":0,"max":800,"full":false,"remaining":800}` مع `Cache-Control: public, max-age=30`
- التسجيل: `POST /webhook/companion/register`
- بوت تيليجرام: https://t.me/DailyIslamicCompanionBot
- الصحة: `GET /healthz` → `{"status":"ok"}` (رد أدنى فقط)

## المعمارية المجانية
| المكوّن | الدور | الحالة |
|---|---|---|
| Render Free (n8n) | Workflow 8 (الهبوط/السعة/التسجيل)، Workflow 1 (جامع تيليجرام)، Workflow 6 (تأكيد الإيميل والتفضيلات) | نشط |
| Railway (worker فقط) | Worker الطابور | غير نشط/غير مُرسل |
| GitHub Actions | `queue-producer.yml` كل 15 دقيقة + `queue-worker.yml` (matrix ×3) كل 5 دقائق | Dry-run افتراضياً (`DRY_RUN=true`) |
| Neon Postgres | قاعدة البيانات الدائمة (المستخدمون، المحتوى، الطابور، `delivery_log`، `rate_limits`) | نشط |
| HF Static Space | صفحة الهبوط الثابتة | نشط |
| UptimeRobot | فحص `/healthz` كل 14 دقيقة لإبقاء Render مستيقظاً | إعداد يدوي |

> **الإرسال الحقيقي معطّل حالياً**: `workflow_9_queue_worker` (n8n) و Railway و GitHub Actions (producer + worker) في وضع dry-run، والافتراضي في ملفي GitHub Actions هو `DRY_RUN=true`. لا يُفعّل الإرسال الحقيقي إلا يدوياً بعد ربط بوت تيليجرام وSMTP والتحقق من المحتوى.

## السعة والحد الأقصى — `MAX_USERS=300`
- الحد الأقصى يُقرأ من `app_settings.max_users` (القيمة الحالية `800`) مع قيمة احتياطية `800` في عقد n8n إن غاب الإعداد.
- اختبار الحمل على Neon (`deploy/load_test.py`: مستخدمون وهميون → producer حقيقي في الطابور → claim للـworker → حذف): زمن تشغيل الـproducer الكلي شمل اتصال Neon وكتابة الطابور:

| المستخدمون | الزمن الكلي (ثانية) | الحالة |
|---|---|---|
| 200 | 1.11 | أقل من 800 |
| 500 | 1.31 | أقل من 800 |
| 800 | 1.48 | عند الحد المختار |
| 1000 | 1.49 | فوق الحد (اختُبر للأمان) |

- اختير `800` بهامش أمان تحت 1000 مستخدم مُختبَرين؛ الـworkflow يوزّع الرسائل داخل النوافذ مع Jitter حتمي ومهلة تقديرية `ceil(pending/BATCH_SIZE) * 1.5` دقيقة.
- عند اكتمال العدد: `capacity` يعيد `full:true, remaining:0`، و`register` يعيد **HTTP 409** بالرسالة الحرفية:
  `عذراً، اكتمل العدد حالياً (800/800). سيتم فتح أماكن جديدة قريباً إن شاء الله. تابعنا للانطلاق القادم.`
  مع `full:true, current, max, remaining:0` و`Cache-Control: no-store`، وتُخفى الاستمارة في الصفحة وتظهر حالة الاكتمال وعدّاد الأماكن المتبقية.

## نقاط النهاية
### `GET /webhook/companion/capacity`
- `200`: `{"current": <int>, "max": 800, "full": <bool>, "remaining": <int>}`، `Cache-Control: public, max-age=30`.
- `429`: `{"ok":false,"error":"RATE_LIMITED","message":"محاولات كثيرة، أعد المحاولة بعد دقيقة."}` مع `no-store`.
- CORS: `Access-Control-Allow-Origin` محصور بنطاق HF فقط؛ `OPTIONS` → 204 (`OPTIONS, GET`).

### `POST /webhook/companion/register`
- الحقول: `name, country, timezone, channels[] (telegram|email), email, morning_time, midday_time, evening_time, night_time`.
- نجاح: `{"ok":true,"telegram_link":"https://t.me/DailyIslamicCompanionBot?start=...","email_pending":<bool>,"start_date":"YYYY-MM-DD"}` (رابط تيليجرام فقط إن اختيرت القناة؛ ملاحظة بريد إن اختير البريد).
- `400`: `{"ok":false,"message":"البيانات ناقصة أو غير صحيحة.","errors":[...]}` للأسباب: `no_channel`, `bad_email`, `too_large`, `bad_time`/`bad_input`.
- `409`: رسالة الاكتمال أعلاه.
- `429`: `{"ok":false,"message":"محاولات كثيرة من نفس الجهاز، انتظر دقيقة ثم حاول مجدداً.","errors":["RATE_LIMITED"]}` مع `no-store`.
- `start_date` يُحسب بتوقيت المستخدم المحلي `(now() AT TIME ZONE timezone)::date`، لذا يكون `day_index = 1` في يوم تسجيله أياً كان فرق التوقيت.

## حدود المعدل (Postgres — ذرّية)
`globalThis` في Code nodes لا يدوم بين التنفيذات، لذلك الحدود مطبّقة في جدول `rate_limits` عبر استعلام ذرّي واحد (`INSERT ... ON CONFLICT DO UPDATE` مع نافذة 60 ثانية وتنظيف الصفوف الأقدم من يوم):
- `/register`: **10 طلبات/دقيقة/IP**.
- `/capacity`: **30 طلب/دقيقة/IP**.
- استخراج IP: `cf-connecting-ip` ← `true-client-ip` ← أول hop في `x-forwarded-for` ← `x-real-ip`.
- نتائج الاختبار الحيّ: دفعة 48 طلب capacity متزامنة → 30×200 ثم 18×429 (أول 429 بعد الطلب 31)؛ دفعة register 14 → 10×400 ثم 4×429؛ وبعد 60 ثانية عادت الخدمة 200/400 طبيعية.

## الأمان
- **CORS**: `allowedOrigins` في n8n محصور في `https://ahmedghanajti1-islamic-companion-landing.static.hf.space` فقط (preflight 204 مع `Access-Control-Allow-Methods: OPTIONS, GET` للسعة و`OPTIONS, POST` للتسجيل و`Access-Control-Allow-Headers: content-type`).
- **التحقق من المدخلات**: حد جسم 8KB (`too_large`)، قصّ `name`/`country` إلى 80، `email` إلى 254 مع تحقق regex، `timezone` إلى 64 مع تحقق `Intl.DateTimeFormat` واحتياطي `Africa/Tunis`، `channels` قائمة بيضاء بلا تكرار، أوقات `HH:MM` مع احتياطي آمن.
- **SQL**: كل الاستعلامات مُعامَلة (parameterized) عبر `queryReplacement`، لا حقن.
- **الأسرار**: لا مفاتيح/كلمات مرور داخل عقد الـworkflows؛ اتصالات Postgres في مخزن اعتمادات n8n، والبريد/تيليجرام عبر متغيرات البيئة. إن ظهر أي مفتاح (Neon URL، توكن HF...) في لقطة شاشة أو سجل سابق فيجب تدويره قبل الإنتاج.
- **n8n**: `N8N_SECURE_COOKIE=true` و`N8N_CONCURRENCY_PRODUCTION_LIMIT=2` و`N8N_RUNNERS_ENABLED=false` و`EXECUTIONS_DATA_PRUNE` داخل `Dockerfile` (وأيضاً في `render.yaml`)، كلمة مرور مالك قوية، لا نقاط نهاية إدارة/تصحيح عامة، `/healthz` برد أدنى.
- **الإرسال**: لا إرسال حقيقي في الوضع الحالي (انظر أعلاه)؛ رسائل البريد لا تُرسل إلا لبريد مؤكد `email_verified=true`.

## الطابور الذكي والنوافذ الصارمة
- النوافذ بتوقيت المستخدم (قابلة للتعديل من `app_settings`): `morning 05:30→07:30`، `midday 11:30→13:30`، `evening 17:00→19:30`، `night 20:30→22:30`.
- الـproducer لا يدرج رسالة إلا إذا كان الوقت المحلي داخل نافذة الفئة؛ `scheduled_at` يوزّع بين بداية النافذة و`(الوقت المفضل − المهلة)` مع Jitter حتمي ≤ 15 دقيقة، و`window_end` = نهاية النافذة بتوقيت المستخدم.
- **العدّاد الفردي**: `raw_day = (التاريخ المحلي − start_date).days + 1`، ثم `day_index = ((max(raw_day,1) − 1) % 30) + 1`، مع `cycle_repeat=true` (إعادة الدورة كل 30 يوماً) أو التوقف بعد 30 يوماً عند تعطيله.
- **منع التكرار**: قيد فريد على `message_queue(user_id, channel, category, day_index)` (مطبّق في `db/migration_queue_channel.sql`) + فهارس `delivery_log` الفريدة الجزئية لكل قناة/فئة/يوم (`queued` و`sent`)، مع `ON CONFLICT DO NOTHING`. القناتان مستقلتان: مستخدم فعّل تيليجرام وبريداً مؤكداً يصله الإشعار عبر القناتين دون حجب إحداهما للأخرى.
- **المنتهي لا يُرسل أبداً**: الـworker يفحص `now() > window_end` قبل أي إرسال ويعلّم الرسالة `expired` (`error='window expired'`) دون استدعاء تيليجرام أو SMTP.

## المحتوى والتحقق من تغطية 30 يوماً
- الإرسال فقط للعناصر `review_status='approved' AND active=true`؛ كل نص يحمل المصدر والمرجع ودرجة الحديث، ولا يُختلق نص ديني.
- المكتبة الحالية (7 عناصر معتمدة ونشطة): `morning_adhkar` 1، `quran` 2، `midday_hadith` 1، `evening_adhkar` 1، `dua` 1، `night_adhkar` 1.
- سيناريو التحقق `scripts/validate_30day.py` (حي على Neon/Render، 37 فحصاً ناجحاً بلا فشل):
  - **التغطية**: لكل فئة من الفئات الأربع، كل يوم من 1 إلى 30 يُسند إلى عنصر معتمد ونشط (30/30 يوم):
    | الفئة | بركة المحتوى | التغطية | دورة التكرار |
    |---|---|---|---|
    | morning | 3 عناصر (أذكار الصباح + آيتان) | 30/30 | تتكرر البركة كل 3 أيام |
    | midday | عنصر واحد | 30/30 | يومياً |
    | evening | عنصران (أذكار المساء + دعاء) | 30/30 | كل يومين |
    | night | عنصر واحد | 30/30 | يومياً |
  - **العدّاد**: اليوم 1→1، اليوم 30→30، اليوم 31→1، اليوم 60→30 (تكرار الدورة)، واليوم 61→1.
  - **النوافذ**: اختبار حقيقي للـproducer عند `البداية−دقيقة` (مستبعد)، `البداية` (مدرج)، `النهاية` (مدرج)، `النهاية+دقيقة` (مستبعد) للفئات الأربع، وكل التوزيعات داخل النافذة وتحت الوقت المفضل؛ واختبار منطقة زمنية أخرى (`Asia/Tokyo`).
  - **التسجيل الحيّ**: مستخدم اختباري بمنطقة `Pacific/Kiritimati` (UTC+14) → `start_date` = التاريخ المحلي (2026-12-25) بينما UTC 2026-12-24 → `day_index=1` يوم التسجيل، ثم حُذف المستخدم.
  - **Dedup**: تكرار نفس (مستخدم، قناة، فئة، يوم) يُتجاهل في `message_queue` و`delivery_log`، مع السماح باليوم التالي وبالقناة الأخرى.
  - **المنتهي**: صف منتهي النافذة اختُبر بـ`worker.py` الحقيقي → `status='expired'`، `sent=0`، `sent_at=NULL`.
- ملاحظة صريحة: عمق المكتبة الحالي صغير (7 عناصر)، لذا يتكرر المحتوى ضمن الدورة حسب طول البركة أعلاه. التغطية مضمونة يومياً، لكن يُنصح بتوسيع المكتبة عبر `scripts/import_content.py` (مراجعة + مصدر + مرجع) قبل التوسع في المستخدمين.

## النشر والترحيل
1. طبّق ترحيلات `db/` على Neon بما فيها `db/migration_queue_channel.sql` (قيد فريد يشمل القناة) و`db/migration_windows.sql` (حالة `expired` و`window_end` و`app_settings`).
2. استورد الـworkflows من `workflows/` واربط اعتمادات Postgres/Telegram/SMTP. فعّل فقط: WF8، WF1، WF6 (مع إبقاء WF9 وWF4 وRailway غير نشطة).
3. GitHub Actions: أضف الأسرار (`NEON_DATABASE_URL`, `TELEGRAM_BOT_TOKEN`, `SMTP_*`, `ADMIN_EMAIL`) والمتغير `DRY_RUN=true` (الافتراضي في الملفات `true` أيضاً). لتفعيل الإرسال لاحقاً بعد الاختبار: `DRY_RUN=false` أو تشغيل يدوي مع `dry_run=false`.
4. صفحة الهبوط: ارفع `landing/index.html` إلى HF Static Space (CORS نطاق HF مثبت في WF8).
5. إعداد UptimeRobot: مراقبة `https://islamic-companion-repo.onrender.com/healthz` كل 14 دقيقة.

## الملفات والاختبارات
- `worker/producer.py` / `worker/worker.py`: إنتاج الطابور (مع `FAKE_NOW_UTC` للاختبار و`DRY_RUN`) والعامل (SKIP LOCKED، نافذة صارمة `expired`).
- `scripts/validate_30day.py`: التحقق الشامل (37 فحصاً).
- `scripts/import_content.py` + `content_template.csv`: استيراد المحتوى الصارم.
- `db/`: المخطط والترحيلات (منها `migration_queue_channel.sql`).
- `landing/index.html`: صفحة الهبوط العربية RTL (Three.js، بدون أخطاء console على 1440×900 و360×740).
- `DEPLOY_FREE_AR.md` / `RAILWAY_DEPLOY_AR.md`: ملاحظات النشر المجاني.

## الخصوصية
- بيانات محدودة: اسم/بلد/توقيت/تفضيلات/معرّف تيليجرام أو بريد. لا تتبّع ولا إعلانات.
- روابط إلغاء الاشتراك وتأكيد البريد برموز عشوائية مخزّنة كـSHA-256.
- لا تُرسل رسائل لمستخدم لم يبدأ المحادثة مع البوت، ومحادثات تيليجرام 1:1 خاصة.
- المسائل الفقهية تُحال لعالم مختص، والتقويم الهجري تقريبي حسب رؤية الهلال.
