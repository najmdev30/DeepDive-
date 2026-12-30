# DeepDive Online — خادم اللعبة (جاهز للنشر على Faable)

هذا المستودع هو خادم **DeepDive** بالكامل: حسابات، تحقّق من النتائج، لوحات عالمية
(اليوم/الأسبوع/الشهر/السنة/كل الأوقات)، خبرة ومستويات، أوسمة، مهام يومية وأسبوعية،
هدية يومية، أصدقاء ومنافسون وقبائل، مواسم وبطولات، تحدٍّ عالمي مشترك، وإحصاءات حيّة.

* مرجع الـAPI كامل: [`docs/API.md`](docs/API.md)
* خطوات Neon بالتفصيل: [`docs/NEON-AR.md`](docs/NEON-AR.md)
* النشر على Faable بالتفصيل: [`docs/DEPLOY-AR.md`](docs/DEPLOY-AR.md)

---

## 1) ارفع الملفات على GitHub

من جهازك، داخل مجلد هذا المشروع:

```bash
git init
git add .
git commit -m "DeepDive online server"
git branch -M main
# أنشئ مستودعًا فارغًا على GitHub باسم deepdive-server ثم:
git remote add origin https://github.com/<اسمك>/deepdive-server.git
git push -u origin main
```

> إن أردت رفعه من لوحة GitHub مباشرة: **Add file → Upload files** واسحب
> **كل محتويات هذا المجلد** (لا المجلد نفسه). المهم أن يكون `main.py` و
> `requirements.txt` في **جذر** المستودع، لا داخل مجلد فرعي.

تحقّق سريع قبل الرفع (اختياري لكنه يوفّر وقتًا):

```bash
pip install -r requirements-dev.txt
python -m pytest -q          # 29 اختبارًا — يجب أن تنجح كلها
```

---

## 2) فعّل قاعدة بيانات Neon (مجانية)

1. افتح <https://neon.com> → **Sign up** (بريد أو GitHub). لا حاجة لبطاقة بنكية.
2. **Create project**:
   * Name: `deepdive`
   * Postgres version: اتركها الافتراضية (أحدث نسخة مستقرة)
   * Region: **AWS eu-central-1 (Frankfurt)** — الأقرب لمصر وأوروبا
3. بعد الإنشاء، اضغط **Connect** في الشريط الجانبي.
4. اضبط في النافذة: **Branch** = `main`، **Database** = `neondb`، **Role** = الدور
   الافتراضي، و**Connection pooling = ON**.
5. انسخ السلسلة. ستكون بالشكل:

   ```
   postgresql://neondb_owner:AbC123@ep-cool-name-123456-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require
   ```

6. حوّلها إلى صيغة SQLAlchemy بإضافة `+psycopg` بعد `postgresql`:

   ```
   postgresql+psycopg://neondb_owner:AbC123@ep-cool-name-123456-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require
   ```

   هذه هي قيمة `DATABASE_URL`. لا تحتاج لإنشاء جداول: الخادم ينشئ 21 جدولًا
   تلقائيًا عند أول إقلاع ويزرع جداول الأوسمة والمهام.

7. اختبر الاتصال من جهازك قبل النشر:

   ```bash
   DATABASE_URL="postgresql+psycopg://...-pooler...neon.tech/neondb?sslmode=require" \
   JWT_SECRET="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')" \
   ADMIN_TOKEN="$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')" \
   python scripts/check_db.py
   ```

   المتوقع:
   ```
   storage      : postgres
   server       : PostgreSQL 17.x ...
   tables       : 21
   OK — database is ready.
   ```

**حدود Neon المجانية (واقعيًا كافية تمامًا):** 100 مشروع، 100 ساعة-حوسبة لكل
مشروع شهريًا، 1 GB تخزين، 5 GB نقل شهريًا، وإيقاف تلقائي للحوسبة بعد 5 دقائق
خمول (يستيقظ في أقل من ثانية). لا تحذف البيانات عند تجاوز الحدود — توقف الكتابة
فقط حتى الشهر التالي.

---

## 3) انشر على Faable واربط المتغيرات

من لوحة Faable:

1. **New Project → Deploy from GitHub** → اختر مستودع `deepdive-server`
   (فرع `main`). Faable سيكتشف Python تلقائيًا بفضل `requirements.txt` +
   `runtime.txt` + `faable.json`.
2. **Environment / Secrets** → أضف ثلاثة متغيّرات:

   | الاسم | القيمة |
   |---|---|
   | `DATABASE_URL` | سلسلة Neon بصيغة `postgresql+psycopg://...` |
   | `JWT_SECRET` | `python3 -c 'import secrets;print(secrets.token_urlsafe(48))'` |
   | `ADMIN_TOKEN` | `python3 -c 'import secrets;print(secrets.token_urlsafe(24))'` |

   (اختياري: `MAX_SCORE_PER_SECOND`, `RL_SUBMIT_PER_MINUTE` … كلها في `.env.example`.)
3. **Deploy**. أمر التشغيل يُكتشف تلقائيًا: `uvicorn main:app --host 0.0.0.0 --port $PORT`
   (و`Procfile` موجود كاحتياط).
4. اختبر:

   ```bash
   curl https://<اسم-تطبيقك>.faable.run/health
   # {"ok":true,"storage":"postgres","players":0,"runs":0,"warnings":[]}
   ```

   `"storage":"postgres"` و`"warnings":[]` = نجاح. أي تحذير آخر يعني إعدادًا ناقصًا.
   وثائق الـAPI التفاعلية على `https://<اسم-تطبيقك>.faable.run/docs`.

---

## 4) اربط اللعبة بالخادم

1. ثبّت `DeepDive-0.7.0.apk`.
2. من القائمة الرئيسية: **Online** → تبويب **Account**.
3. ضع العنوان `https://<اسم-تطبيقك>.faable.run` → **Connect**.
4. سيُنشأ حساب ضيف تلقائيًا وتظهر بياناتك الحقيقية: رقم اللاعب، المستوى، الخبرة،
   الأوسمة، ترتيبك، عدد اللاعبين، التحدي العالمي.

لتضمين العنوان داخل التطبيق بدلًا من كتابته: عدّل `DEFAULT_URL` في
`scripts/net.gd` داخل مشروع اللعبة ثم أعد بناء الـAPK.

---

## 5) النسخ الاحتياطي (لا نسخ احتياطي في الخطة المجانية)

```bash
DATABASE_URL="postgresql://...neon.tech/neondb?sslmode=require" \
  ./scripts/backup.sh ./backups 14        # pg_dump مضغوط + احتفاظ 14 يومًا
./scripts/restore.sh ./backups/deepdive-XXXX.sql.gz
```

أو تلقائيًا بلا سيرفر عبر `.github/workflows/backup.yml` (مضمّن): أضف السر
`DATABASE_URL` في إعدادات المستودع → يعمل كل يوم 03:00 UTC ويرفع النسخة كـArtifact.

> ملاحظة: استخدم سلسلة Neon **المباشرة** (بدون `-pooler`) مع `pg_dump` — البولّار
> لا يدعم نسخًا احتياطية متسقة عبر المعاملات. السكربت يزيل `+psycopg` تلقائيًا؛
> إن استخدمت سلسلة البولّار، أزل `-pooler` من الاسم يدويًا.

---

## 6) المهام الإدارية (بديل cron في الخطة المجانية)

```bash
curl -X POST https://<app>.faable.run/v1/admin/close-period \
  -H "X-Admin-Token: $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"period":"today","key":"2026-12-29"}'
```

`period` ∈ `today|week|month|year` و`key` بالمفاتيح: `2026-12-29` / `2026-W53` /
`2026-12` / `2026`. الأرشفة تحفظ أفضل 100 وتُسجّل البطل في «قاعة المشاهير».
كذلك: `close-season {"season_id":N}` و`close-tournament {"kind":"daily"}`.

---

## 7) حل المشكلات

| العرض | السبب | الحل |
|---|---|---|
| `/health` يطبع `"storage":"sqlite"` وتحذير | `DATABASE_URL` غير مضبوط | أضف متغيّر Neon وأعد النشر |
| `cannot connect: OperationalError ... sslmode` | سلسلة بدون `?sslmode=require` | أضفها، أو استخدم `verify-full` |
| `invalid connection option "channel_binding"` | عميل قديم لا يدعمه | احذف `&channel_binding=require` وأبقِ `sslmode=require` |
| `OperationalError: Connection refused` ثم ينجح لاحقًا | Neon كان نائمًا (5 دقائق خمول) | طبيعي: الخادم يعيد المحاولة، وأول طلب يأخذ ثانية |
| أول طلب بعد ساعة بطيء | Faable ينام بعد 30 دقيقة خمول | طبيعي في الخطة المجانية |
| `429 rate_limited` في الاختبار السريع | حد المعدل لكل IP | انتظر دقيقة أو ارفع `RL_*` في المتغيرات |
| `403 admin_disabled` | `ADMIN_TOKEN` فارغ | أضفه في الأسرار |
| نسيان كلمة مرور لاعب | لا نظام بريد | يُنشئ حسابًا جديدًا؛ التقدّم القديم يبقى على الضيف السابق |

---

## ما لا تسمح به الخطة المجانية (بصراحة)

| الشيء | الحل هنا |
|---|---|
| قرص دائم (SQLite داخل التطبيق) | ❌ ممنوع — كل البيانات في Neon عبر `DATABASE_URL` |
| قاعدة بيانات مُدارة من Faable | ❌ (Hobby 10€/شهر) → Neon الخارجي المجاني |
| cron / مهام مجدولة | ❌ → الفترات تُحسب عند القراءة/الكتابة، والأرشفة عبر admin أو GitHub Action |
| تشغيل دائم بلا نوم | ❌ → اللعبة تعيد المحاولة وتحتفظ بالنتائج محليًا |
| أكثر من عامل (workers) | ❌ → حدود المعدل لكل عملية، والتصميم بلا حالة |
