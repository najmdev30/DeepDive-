# تفعيل قاعدة بيانات Neon (خطوة بخطوة)

الهدف: قاعدة PostgreSQL مجانية ودائمة يحفظ فيها الخادم كل شيء، لأن قرص Faable
المجاني مؤقت (يُمحى عند كل نشر أو نوم).

## 1. إنشاء الحساب
1. <https://neon.com> → **Sign up**.
2. سجّل بالبريد أو بحساب GitHub/Google (لا بطاقة بنكية، الخطة المجانية دائمة).

## 2. إنشاء المشروع
1. **Create project**.
2. **Name**: `deepdive`
3. **Region**: `AWS eu-central-1 (Frankfurt)` — الأقرب لمصر.
4. **Postgres version**: الافتراضية.
5. **Create**. سيُنشأ تلقائيًا: فرع `main` + قاعدة `neondb` + دور مالك.

## 3. نسخ سلسلة الاتصال
1. اضغط **Connect** (أعلى لوحة المشروع).
2. اختر: **Branch** = `main`، **Database** = `neondb`، **Role** = المالك،
   و**Connection pooling = ON** (موصى به لتطبيق ويب).
3. انسخ السلسلة:

```
postgresql://USER:PASSWORD@ep-xxxx-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require
```

## 4. تحويلها لصيغة SQLAlchemy
أضف `+psycopg` بعد `postgresql` فقط:

```
postgresql+psycopg://USER:PASSWORD@ep-xxxx-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require
```

هذه هي قيمة `DATABASE_URL` في Faable. (الكود يقبل أيضًا `postgres://` و
`postgresql://` ويحوّلها بنفسه، لكن الصيغة أعلاه هي الأنظف.)

## 5. اختبار الاتصال قبل النشر
```bash
pip install -r requirements.txt
DATABASE_URL="postgresql+psycopg://..." \
JWT_SECRET="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')" \
ADMIN_TOKEN="$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')" \
python scripts/check_db.py
```

النتيجة الصحيحة:
```
storage      : postgres
server       : PostgreSQL 17.x ...
tables       : 21
players      : 0
OK — database is ready.
```

## 6. ماذا يحدث في الجداول؟
لا تحتاج إلى SQL يدوي. الخادم عند أول إقلاع:
* ينشئ 21 جدولًا (`players`, `runs`, `best_scores`, `player_achievements`,
  `seasons`, `tournaments`, `challenges`, `clans` …),
* يزرع 24 وسامًا و6 مهام في `achievement_defs` و`quest_defs`.
المخطط الكامل للمراجعة: `docs/schema_postgres.sql`.

## 7. البولّار (Connection pooling) — ما تحتاج معرفته
* عنوان البولّار يحتوي `-pooler` ويعمل بـPgBouncer في وضع transaction.
* الكود يكتشفه تلقائيًا ويعطّل psycopg's prepared statements
  (`prepare_threshold=None`) لتجنّب أخطاء البولّار.
* استخدم السلسلة **المباشرة** (بدون `-pooler`) لأمرين فقط: `pg_dump` والنسخ
  الاحتياطي/الاستعادة. كل شيء آخر عبر البولّار.

## 8. حدود الخطة المجانية (مهمة عمليًا)
| المورد | الحد | ماذا يعني للتطبيق |
|---|---|---|
| مشاريع | 100 لكل حساب | لا يهم |
| حوسبة | 100 ساعة-CU لكل مشروع شهريًا | 0.25 CU ≈ 400 ساعة تشغيل — أكثر من كافٍ لخادم صغير |
| تخزين | 1 GB لكل مشروع (20 GB للحساب) | ملايين الجولات؛ كل جولة ~200 بايت |
| نقل | 5 GB لكل مشروع شهريًا | الردود صغيرة، واللعبة تُخزّن آخر لوحة |
| خمول | إيقاف بعد 5 دقائق | يستيقظ في أقل من ثانية؛ `pool_pre_ping` يتعامل معه |
| استعادة | نافذة 6 ساعات | للحوادث السريعة فقط → استخدم `scripts/backup.sh` للنسخ الطويلة |

لا تُحذف بياناتك عند تجاوز الحدود: تتوقّف الكتابة حتى بداية الشهر التالي.

## 9. بعد التحديث أو تغيير كلمة المرور
* إن أعدت إنشاء الفرع/الدور: انسخ سلسلة جديدة وحدّث `DATABASE_URL` في Faable ثم
  أعد النشر (Redeploy).
* **لا تضع** سلسلة الاتصال في الكود أو في المستودع أبدًا — فقط في أسرار Faable.
