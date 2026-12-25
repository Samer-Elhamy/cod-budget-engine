# النشر (deploy)

> **قاعدة صارمة:** كل الأسرار تُدار عبر متغيرات البيئة فقط (لوحة Netlify / Render أو `.env` على الـ VPS). **لا تُرفع أسرار إنتاج في Git إطلاقًا** — لا في `.env`، ولا في الـ workflows، ولا في ملفات هذا المجلد. `.env.example` فيه قيم تجريبية فقط.

خطة النشر (حسب `docs/PLAN.md`): **الواجهة على Netlify**، و**الـ API + Postgres + Redis على Render أو VPS**.

---

## 1. الواجهة (Frontend) — Netlify

الإعداد في `netlify.toml` بجذر الريبو:

- `base = "frontend"`، البناء `npm run build`، النشر من `frontend/dist`
- Node 24

الخطوات بالترتيب:

1. ادفع الريبو إلى GitHub.
2. في Netlify: **Add new site → Import an existing project** واختر الريبو.
3. Netlify يقرأ `netlify.toml` تلقائيًا (build command + publish dir + redirects لـ SPA).
4. عيّن متغيرات البيئة في **Site configuration → Environment variables**:
   - `VITE_API_URL` — الرابط العام للـ API (مثال: `https://cod-budget-api.onrender.com`). الإنتاج يأخذ القيمة من `[context.production.environment]` في `netlify.toml` — حدّثها من `https://api.example.com` إلى رابطك الفعلي قبل النشر.
   - `VITE_MOCK=0` في الإنتاج، `VITE_MOCK=1` في Deploy Previews (كما في `netlify.toml`).
   - اختياري: `VITE_WHATSAPP_NUMBER` لزر واتساب.
5. كل push على `main` = نشر إنتاج، وكل PR = Deploy Preview تلقائي.

ملاحظة: لا ترفع `frontend/.env` إلى Netlify — استخدم لوحة متغيرات البيئة.

## 2. الـ API — الخيار الأول: Render

`render.yaml` (Blueprint) يعرّف: web service + celery worker + Postgres 16 + Redis.

الخطوات:

1. في Render: **New → Blueprint** واختر الريبو — سيقرأ `deploy/render.yaml`.
2. املأ المتغيرات التي عليها `sync: false` من اللوحة:
   - `FRONTEND_HOST` — رابط موقع Netlify (مثل `https://<site>.netlify.app`) — يُستخدم لـ CORS.
   - `CONNECTOR_CREDENTIALS_KEY` — عبارة Fernet بطول 32+ حرفًا (ولّدها مثلاً بـ `python -c "import secrets; print(secrets.token_urlsafe(32))"`).
   - `FIRST_SUPERUSER_EMAIL` / `FIRST_SUPERUSER_PASSWORD` — حساب الأدمن الأول (بدّله فورًا بعد أول دخول).
3. `SECRET_KEY` يُولَّد تلقائيًا (`generateValue: true`). `DATABASE_URL` و`CELERY_BROKER_URL`/`CELERY_RESULT_BACKEND` تُربط تلقائيًا من Postgres/Redis.
4. الصحة (health check): `GET /api/v1/health`.
5. المهاجرات تُنفَّذ تلقائيًا قبل التشغيل: أمر بدء الخدمة هو `alembic upgrade head && uvicorn backend.app.main:app` (معرّف في `deploy/backend.Dockerfile`).
6. بعد أول نشر، خذ رابط الخدمة (مثل `https://cod-budget-api.onrender.com`) وضعه في:
   - `VITE_API_URL` على Netlify (خطوة 4 أعلاه).
   - GitHub secret باسم `RENDER_DEPLOY_HOOK` (من Render: Service → Deploy hook) حتى ينشر `deploy.yml` تلقائيًا بعد نجاح CI.

> **تنبيه (خارج نطاق deploy/):** وحدة Celery هي `backend/app/celery_app.py` ولا تسجّل المهام من `backend/app/tasks.py` (لا يوجد `include=`/autodiscover)، ولا يوجد `beat_schedule` معرّف. الـ worker سيعمل لكنه لن ينفّذ مهامًا مجدولة ولا مهام `tasks.py` قبل إصلاح ذلك في كود الـ backend.

## 3. الـ API — الخيار البديل: VPS بـ Docker Compose

```powershell
# على الـ VPS (Linux):
git clone <repo-url> && cd cod-budget-engine
cp .env.example .env   # ثم عدّل كل القيم — خاصة SECRET_KEY وCONNECTOR_CREDENTIALS_KEY وPOSTGRES_PASSWORD
docker compose -f deploy/docker-compose.yml up --build -d
```

- الواجهة + proxy للـ API: <http://<server-ip>:8080> (nginx يحوّل `/api/` إلى خدمة `backend`)
- الـ API مباشرة: <http://<server-ip>:8000> — لا تكشفه للإنترنت دون TLS؛ ضع nginx/Caddy أمام 8080 مع شهادة (certbot) وحدّث `FRONTEND_HOST` للدومين النهائي.
- المتغيرات المطلوبة قبل التشغيل: `POSTGRES_PASSWORD`، `SECRET_KEY` (في `.env` بجذر الريبو أو بيئة النظام).
- `docker compose -f deploy/docker-compose.yml --profile ollama up` لتشغيل Ollama اختياريًا.
- خدمة `pg_backup`: نسخ احتياطي يومي (افتراضي 03:00، `BACKUP_CRON`) في volume `backups`، احتفاظ 14 يومًا (سكربت `deploy/scripts/pg_backup.sh`).

على ويندوز للتطوير المحلي فقط:

```powershell
cd deploy
$env:POSTGRES_PASSWORD = "change-me"
$env:SECRET_KEY = "change-me-long"
docker compose up --build
```

## 4. Fly.io (بديل ثالث)

`fly.toml` جاهز لصورة الـ backend (`deploy/backend.Dockerfile`). من جذر الريبو:

```powershell
fly launch            # سيقرأ deploy/fly.toml
fly postgres create && fly postgres attach <pg-app>
fly redis create && fly secrets set CELERY_BROKER_URL="redis://..." CELERY_RESULT_BACKEND="redis://..."
fly secrets set SECRET_KEY=... CONNECTOR_CREDENTIALS_KEY=... FRONTEND_HOST=https://<site>.netlify.app
fly deploy
```

## 5. GitHub Actions

- `ci.yml`: باكند (uv + pytest ضد Postgres/Redis) + فرونت (`npm ci` → biome check → typecheck → build).
- `deploy.yml`: بعد نجاح CI على `main` يستدعي `RENDER_DEPLOY_HOOK` (Netlify ينشر عبر تكامل Git بدون hook).
- `smoke.yml`: Playwright يوميًا (أو يدويًا) ضد `vars.PRODUCTION_URL` — يحتاج تعريف `PRODUCTION_URL` في متغيرات الريبو على GitHub.
  - تنبيه: اختبارات Playwright في `frontend/tests` تتوقع backend حيًا (تسجيل دخول وبيانات). ضد واجهة Netlify وحدها ستفشل؛ شغّلها ضد بيئة كاملة (Render + Netlify) بعد توفرها.

## 6. متغيرات البيئة (مرجع كامل)

| متغير | الخدمة | الاستخدام | مطلوب للإنتاج |
|--------|--------|-----------|----------------|
| `DATABASE_URL` | backend/worker | اتصال Postgres (`postgresql+psycopg://...`) | نعم (Render يحقنها) |
| `SECRET_KEY` | backend/worker | توقيع JWT | نعم — عشوائي طويل |
| `CONNECTOR_CREDENTIALS_KEY` | backend/worker | تشفير بيانات اعتماد الموصلات (Fernet) | نعم — 32+ حرفًا |
| `FRONTEND_HOST` | backend | أصل CORS (رابط Netlify) | نعم |
| `CELERY_BROKER_URL` | backend/worker | Redis broker | نعم |
| `CELERY_RESULT_BACKEND` | worker | نتائج المهام | نعم |
| `CELERY_TASK_ALWAYS_EAGER` | backend/worker | يجب `0` في الإنتاج | نعم |
| `ENVIRONMENT` | backend | `production` على Render | يُنصح |
| `FIRST_SUPERUSER_EMAIL` / `FIRST_SUPERUSER_PASSWORD` | backend | الأدمن الأول | نعم |
| `POSTGRES_PASSWORD` (+ `POSTGRES_USER`/`POSTGRES_DB`) | Compose | قاعدة البيانات | نعم (VPS) |
| `VITE_API_URL` | فرونت (وقت البناء) | رابط الـ API | نعم |
| `VITE_MOCK` | فرونت (وقت البناء) | `0` إنتاج / `1` معاينة بدون API | حسب السياق |
| `VITE_WHATSAPP_NUMBER` | فرونت (وقت البناء) | زر واتساب | اختياري |
| `RENDER_DEPLOY_HOOK` | GitHub secret | نشر تلقائي بعد CI | للنشر التلقائي |
| `PRODUCTION_URL` | GitHub variables | هدف اختبار الدخان | لـ smoke.yml |
| بيانات الموصلات (`WOOCOMMERCE_*`، `SHOPIFY_ACCESS_TOKEN`، `META_MARKETING_API_TOKEN`، `BOSTA_API_KEY`، `EASYORDERS_API_KEY`، `GOOGLE_SHEETS_SERVICE_ACCOUNT_JSON`) | backend | تكاملات المتاجر | عند التفعيل |

## 7. قواعد الأسرار

- الأسرار تُدخل في: لوحة Netlify (فرونت)، لوحة Render أو `fly secrets`، أو ملف `.env` على الـ VPS (خارج Git — `.gitignore` يغطيه).
- **ممنوع:** كتابة أسرار في `render.yaml`/`netlify.toml`/الـ workflows، أو رفع `.env` للريبو، أو مشاركة نفس `SECRET_KEY` بين بيئات.
- بعد أول نشر: سجّل دخول بحساب الأدمن وغيّر كلمة المرور فورًا.
