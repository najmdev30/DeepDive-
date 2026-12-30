# تشغيل خادم DeepDive Online على Faable (الخطة المجانية) — دليل عملي

هذا الخادم مكتوب ليعمل فعليًا على خطة Faable المجانية. كل ما هنا مُختبر على
SQLite محليًا وعلى PostgreSQL (نفس المخطط يُولّد DDL صحيح لـ PostgreSQL:
`docs/schema_postgres.sql`).

---

## أولًا: ما تدعمه الخطة المجانية وما لا تدعمه (بصراحة)

| الشيء | الخطة المجانية | الحل المعتمد هنا |
|---|---|---|
| Python/FastAPI عبر buildpack | ✅ مدعوم | `main.py` + `runtime.txt (python-3.12)` + `faable.json` |
| قرص دائم (SQLite داخل التطبيق) | ❌ **الملفات تُمسح** عند كل نشر أو نوم/إيقاظ | قاعدة بيانات شبكية عبر `DATABASE_URL` |
| PostgreSQL/Redis مُدار من Faable | ❌ (Hobby بـ 10€/شهر) | **Neon Postgres مجاني** (EU) — أو أي Postgres خارجي |
| مهام مجدولة / cron / worker | ❌ | الفترات تُحسب **عند القراءة/الكتابة** (لا حاجة لمجدول)، والأرشفة عبر `POST /v1/admin/close-period` أو GitHub Action |
| تشغيل دائم بلا نوم | ❌ (ينام بعد 30 دقيقة خمول) | التطبيق يعيد المحاولة تلقائيًا؛ أول طلب بعد النوم يأخذ ثوانٍ قليلة |
| أكثر من عامل (workers) | ❌ (عامل واحد) | حدود المعدل داخل الذاكرة + تصميم بلا حالة (كل البيانات في القاعدة) |
| 1 GB ذاكرة / 0.5 vCPU / 10 GB نقل شهريًا | ✅ | الاستعلامات صغيرة ومفهرسة؛ اللعبة تُخزّن الردود ولا تطلب كل ثانية |

> **الأهم:** لا تضع أبدًا `sqlite:///./deepdive.db` في الإنتاج على Faable — سيبدو
> كل شيء سليمًا ثم تختفي كل البيانات عند أول إعادة نشر أو إيقاظ.

---

## ثانيًا: إنشاء قاعدة البيانات (Neon، مجاني)

1. سجّل في <https://neon.com> وأنشئ مشروعًا في منطقة **EU Central** (أقرب لمصر/EU).
2. انسخ سلسلة الاتصال (Connection string) بالشكل:
   ```
   postgresql://user:pass@ep-xxx.eu-central-1.aws.neon.tech/deepdive?sslmode=require
   ```
3. حوّلها إلى صيغة SQLAlchemy بإضافة `+psycopg`:
   ```
   postgresql+psycopg://user:pass@ep-xxx.eu-central-1.aws.neon.tech/deepdive?sslmode=require
   ```
4. لا حاجة لإنشاء الجداول يدويًا: الخادم ينشئها عند أول إقلاع
   (`Base.metadata.create_all`) ويُعيد زرع جداول الأوسمة والمهام.

> بديل: Turso/libSQL — مدعوم نظريًا لكن المخطط الحالي مبني على SQLAlchemy
> العلائقي، لذلك **Neon هو المسار المُختبر**.

---

## ثالثًا: النشر على Faable

```bash
# من مجلد server/
faable login
faable create deepdive-online --buildpack python     # أو من الواجهة
faable env add DATABASE_URL  "postgresql+psycopg://..."     # سلسلة Neon
faable env add JWT_SECRET    "$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')"
faable env add ADMIN_TOKEN   "$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')"
faable deploy
```

الملفات التي يجب أن تكون في جذر ما تنشره:

```
main.py            requirements.txt      runtime.txt      faable.json
app/               (الحزمة: config, db, models, periods, rules, security, service)
```

`requirements.txt` يثبت `fastapi`, `uvicorn`, `SQLAlchemy`, `PyJWT`,
`psycopg[binary]`. `runtime.txt` = `python-3.12`. `faable.json` يفرض buildpack
Python ويحدد `healthcheck: /health`.

بعد النشر:

```bash
curl https://<app>.faable.run/health
# {"ok":true,"storage":"postgres","players":0,"runs":0,"warnings":[]}
```

`warnings` يجب أن تكون فارغة. إن ظهر
`JWT_SECRET is missing or too short` أو `DATABASE_URL points at a local SQLite file`
فالخادم يعمل بإعداد تطويري — أصلح المتغيّرات قبل أن يلعب أحد.

---

## رابعًا: ربط تطبيق أندرويد بالخادم

لا يوجد أي سر داخل الـAPK. يكفي عنوان الخادم:

1. افتح اللعبة → **Online** → تبويب **Account**.
2. ضع العنوان: `https://<app>.faable.run` ثم **Connect**.
   (يُحفظ في `user://net.cfg`، ويبقى بعد إعادة التشغيل.)
3. يُنشأ حساب ضيف تلقائيًا ويظهر: رقم اللاعب، المستوى، الخبرة، الأوسمة، الترتيب.

لبناء نسخة يكون فيها العنوان مدمجًا (اختياري): عدّل
`DEFAULT_URL` في `scripts/net.gd` قبل البناء:

```gdscript
const DEFAULT_URL := "https://<app>.faable.run"
```

فحص آلي من الطرفية (بدون هاتف):

```bash
DEEPDIVE_SERVER=https://<app>.faable.run \
  godot --headless --path . res://tools/NetTest.tscn
# NetTest done — pass: 23 fail: 0
```

`NetTest` يجرّب فعليًا: إنشاء ضيف، إرسال نتيجة، إعادة إرسالها (تكرار)، محاولة
غش، الخمس لوحات، الملف الشخصي، الأوسمة، المهام، التحدي العالمي، الموسم،
البطولات، الإحصاءات، ترقية الضيف إلى حساب، ثم طابور عدم الاتصال وتفريغه.

---

## خامسًا: النسخ الاحتياطي (الخطة المجانية بلا نسخ احتياطي)

Faable المجاني لا يوفّر نسخًا احتياطية، لذلك:

```bash
# على أي جهاز/سيرفر، يوميًا 03:00 UTC
DATABASE_URL="postgresql://..." ./scripts/backup.sh /srv/backups 14
# → deepdive-YYYYmmddTHHMMSSZ.sql.gz  (يُتحقق من وجود الجداول الأساسية)
DATABASE_URL="postgresql://..." ./scripts/restore.sh /srv/backups/deepdive-....sql.gz
```

أو GitHub Action مجدول (بدون سيرفر):

```yaml
on:
  schedule: [{cron: "0 3 * * *"}]
jobs:
  dump:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: sudo apt-get update && sudo apt-get install -y postgresql-client
      - run: DATABASE_URL="${{ secrets.DATABASE_URL }}" ./server/scripts/backup.sh backups 14
      - uses: actions/upload-artifact@v4
        with: {name: deepdive-db, path: backups/*.sql.gz}
```

بالإضافة إلى ذلك، Neon نفسه يحفظ تاريخ التغييرات (فرع/PITR) في الخطة المجانية
لفترة قصيرة — استخدمه للحوادث السريعة، والملف المضغوط للنسخ الطويلة.

---

## سادسًا: المهام الإدارية (بدل cron)

| متى | الأمر |
|---|---|
| نهاية اليوم (UTC) | `POST /v1/admin/close-period {"period":"today","key":"2026-12-29"}` |
| نهاية الشهر | `close-period {"period":"month","key":"2026-12"}` ثم `close-season {"season_id":N}` |
| نهاية كأس اليوم/الأسبوع | `POST /v1/admin/close-tournament {"kind":"daily"}` / `"weekly"` |

```bash
curl -X POST https://<app>.faable.run/v1/admin/close-period \
  -H "X-Admin-Token: $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"period":"today","key":"2026-12-29"}'
```

الأرشفة تحفظ أفضل 100 وتُسجّل البطل في `champions` (تظهر في شاشة "قاعة المشاهير").
إن لم تُنفّذها، تبقى اللوحات تعمل طبيعيًا — الأرشفة للتاريخ فقط.

---

## سابعًا: التوسّع لاحقًا

الخادم بلا حالة، لذلك الترقية بسيطة:

1. **قاعدة أكبر** (Neon Scale) — لا تغيير في الكود.
2. **Hobby على Faable** → أضف `--workers 2` أو PostgreSQL مُدار + cron للأرشفة.
3. **حدود المعدل الموزّعة** → استبدل `app/security.py::_hit` بـ Redis لو صار
   أكثر من نسخة واحدة.
4. **فهارس إضافية** عند تجاوز ملايين الصفوف:
   `best_scores(period, period_key, score DESC)` موجود بالفعل، وأضف
   `runs(player_id, created_at)` إن لزم.

---

## ثامنًا: تشغيل محلي للتطوير

```bash
cd server
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env         # عدّل القيم
export $(grep -v '^#' .env | xargs)
uvicorn main:app --reload --port 8000
python -m pytest -q          # 29 اختبارًا على قاعدة حقيقية
```

`DATABASE_URL` غير المضبوط = SQLite محلي (`deepdive.db`) — مناسب للتطوير فقط.
