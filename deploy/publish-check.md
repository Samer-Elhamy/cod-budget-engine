# فحص الجاهزية للنشر (publish check)

تاريخ الفحص: 2026-12-25. الفحص تم بقراءة الملفات وتحليلها — **بدون Docker** (غير مثبّت على الجهاز)، وبدون تشغيل `docker compose up`.

## جاهز ✅ (تم إصلاحه في هذا المجلد)

| البند | الحالة |
|--------|--------|
| `deploy/backend.Dockerfile` | ✅ ينسخ الآن كل الحزم التي يستوردها الـ backend وقت التشغيل (`contracts`, `connectors`, `core`, `agents`, `gateway`, `privacy`, `sim`) + `alembic.ini`، ويشغّل `alembic upgrade head` قبل uvicorn |
| `deploy/frontend.Dockerfile` | ✅ بناء `npm ci && npm run build` ثم nginx 1.27 — صحيح مع بنية `frontend/` (Vite → `dist`) |
| `deploy/docker-compose.yml` | ✅ أمر Celery صُحّح إلى `backend.app.celery_app`، والمتغيرات مواءمة مع `backend/app/core/config.py` (`FRONTEND_HOST`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `CELERY_TASK_ALWAYS_EAGER=0`) بدل `REDIS_URL`/`CORS_ORIGINS` التي لا يقرأها الكود |
| `deploy/render.yaml` | ✅ نفس التصحيحات + health check `/api/v1/health` مطابق للكود |
| `deploy/fly.toml` | ✅ يشير إلى `deploy/backend.Dockerfile` والمنفذ 8000 |
| `deploy/nginx.conf` | ✅ proxy لـ `/api/` إلى `backend:8000` مع SPA fallback |
| `.github/workflows/ci.yml` | ✅ `uv sync` + `uv run pytest tests` (كان يجمع `tests tests/redteam` مرتين)، وفرونت `npm ci` + biome check (بدون `--write`) + typecheck + build |
| `.github/workflows/smoke.yml` | ✅ يستخدم `frontend/playwright.config.ts` (كان يشير إلى `tests/e2e/playwright.config.ts` غير موجود) و`PLAYWRIGHT_BASE_URL` بدل `BASE_URL` |
| `.github/workflows/deploy.yml` | ✅ يعمل ويتراجع بأمان لو `RENDER_DEPLOY_HOOK` غير معرّف |
| `frontend/package-lock.json` | ✅ وُلِّد (`npm install --package-lock-only`) — كان مفقودًا و`npm ci` سيفشل بدونه في CI وDocker |
| YAML | ✅ تم التحقق من التركيب بقراءة الملفات + parser متاح؛ لا حاجة لـ Docker |

## يحتاج تسجيل دخول/قرار من صاحب المشروع 🔑

1. **Netlify** (تسجيل دخول): ربط الريبو من GitHub، وتعديل `VITE_API_URL` في `netlify.toml` من `https://api.example.com` إلى رابط الـ API الفعلي بعد إنشائه على Render، وإدخال متغيرات البيئة في اللوحة.
2. **Render** (تسجيل دخول): إنشاء Blueprint من `deploy/render.yaml`، وتعبئة المتغيرات التي عليها `sync: false`: `FRONTEND_HOST` (رابط Netlify)، `CONNECTOR_CREDENTIALS_KEY`، `FIRST_SUPERUSER_EMAIL`/`PASSWORD`. ثم نسخ الـ Deploy hook إلى GitHub secret باسم `RENDER_DEPLOY_HOOK`.
3. **GitHub** (صلاحيات): إضافة `RENDER_DEPLOY_HOOK` (secret) و`PRODUCTION_URL` (variables) ليشتغل `deploy.yml` و`smoke.yml`.
4. **بدائل النشر**: VPS (يتطلب سيرفر + دومين + TLS) أو Fly.io (`fly auth login`) — الملفات جاهزة لكن القرار لصاحب المشروع.

## عوائق نشر حقيقية (خارج ملكية deploy/) ⛔

هذه لا تُحل من ملفات deploy/ ويجب معالجتها في كود التطبيق قبل اعتبار النشر مكتملًا:

1. **Celery لا يحمّل المهام:** `backend/app/celery_app.py` لا يعرّف `include=["backend.app.tasks"]` ولا `autodiscover_tasks()`، ولا يوجد `beat_schedule`. الـ worker سيعمل فارغًا — مهمة `weekly_plan_all_stores` لن تُنفَّذ مجدولة أبدًا. (إصلاح سطري واحد في كود الـ backend.)
2. **اختبارات Playwright تحتاج backend حيًا:** `frontend/tests` (auth.setup + specs) تتوقع API حقيقي (`/api/v1/...`) و`bun run dev` في `playwright.config.ts`. سيناريو `smoke.yml` ضد واجهة Netlify وحدها سيفشل؛ يعمل فقط ضد بيئة كاملة (Netlify + Render معًا) وبوجود مستخدمي بيانات التجربة.
3. **نموذج المحرك غير مجتاز:** بحسب `README.md`، نتائج `experiments/results/summary.json` أظهرت أن المحرك أسوأ من خط الأساس A وA2 — النشر التقني ممكن، لكن حالة "الجاهزية" الوظيفية للمحرك ليست مكتملة (قرار عمل وليس عائقًا تقنيًا للنشر).
4. **Docker غير مثبت محليًا:** لم يمكن اختبار `docker compose up` أو بناء الصور على هذا الجهاز — التحقق تم قرائيًا (YAML/Dockerfile syntax). أول بناء فعلي سيكون على Render/الـ VPS.

## أول إجراء موصى به بعد تسجيل الدخول

1. Render Blueprint → احصل على رابط الـ API → حدّث `netlify.toml` (`VITE_API_URL`) → Netlify راجع النشر.
2. جرّب `GET https://<api>/api/v1/health` ثم سجّل دخول بحساب الأدمن وغيّر كلمة المرور.
