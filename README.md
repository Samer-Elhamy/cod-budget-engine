# محرك قرار ميزانية إعلانات متاجر COD

محرك أسبوعي يوزّع ميزانية الإعلانات على مجموعات المنتجات لمتاجر الملابس التي تبيع بالدفع عند الاستلام في مصر.

## التشغيل المحلي

المتطلبات Python 3.12 وuv وNode 24. Docker مطلوب لتشغيل PostgreSQL وRedis.

شغّل الخدمات وقاعدة البيانات أولًا:

```powershell
docker compose -f deploy/docker-compose.yml up -d --wait db redis
```

ثم شغّل تهيئة قاعدة البيانات والـ Backend:

```powershell
uv sync
uv run python -m backend.app.seed
uv run python -m uvicorn backend.app.main:app --reload --port 8000
```

أمر seed يطبّق Alembic migrations حتى `head` قبل إدخال بيانات التجربة. لا تستخدم `SQLModel.metadata.create_all` كبديل عن migrations، لأن ذلك يتجاوز سياسات RLS وصلاحيات PostgreSQL.

في نافذة ثانية:

```powershell
cd frontend
npm install
npm run dev
```

Vite يوجّه `/api/*` و`/static/*` إلى FastAPI على `http://127.0.0.1:8000`. غيّر `VITE_DEV_API_PROXY_TARGET` لو الـ Backend يعمل على عنوان آخر.

## إعداد قاعدة البيانات في Render

Blueprint يربط `DATABASE_URL` و`MIGRATION_DATABASE_URL` بقاعدة Render نفسها، ويضبط `APP_DB_ROLE` على مستخدم قاعدة البيانات الفعلي. بذلك لا تحاول migration رقم 005 منح صلاحيات لدور افتراضي غير موجود. يظل `CORS_ORIGINS` مطلوبًا ويجب أن يحتوي على أصل موقع Netlify المنشور.

## عقد التشخيص

D0 يكتشف أعراضًا قابلة للملاحظة من المقاييس، مثل `reject_rate_up` و`low_roas`. لا يدّعي اكتشاف السبب الجذري. تقييم دقة Root Cause لا يُعرض كصفر؛ حالته `NOT_EVALUABLE` حتى تتوفر تسميات أعراض مستقلة ومعتمدة من المشرف. لا يقرأ تقييم D0 مجموعة الأسباب المختومة.

## قواعد المساهمة

- الأرقام تأتي من المحرك البرمجي، لا من الوكلاء أو البرومبتات.
- كل توصية تمر على المدقق قبل الموافقة.
- لا ترفع مفاتيح أو بيانات عملاء.
- سجّل نتائج الاختبارات والتجارب، بما فيها النتائج السلبية.
