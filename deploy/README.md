# النشر (deploy)

كل الأسرار عبر متغيرات البيئة فقط — لا تُرفع في Git.

## Docker Compose (محلي / VPS)

```powershell
cd deploy
$env:POSTGRES_PASSWORD = "change-me"
$env:SECRET_KEY = "change-me-long"
$env:VITE_API_URL = "http://localhost:8000"
docker compose up --build
```

- الواجهة: <http://localhost:8080>
- API: <http://localhost:8000>
- Postgres 16، Redis، Celery worker/beat، nginx للواجهة
- `docker compose --profile ollama up` لتشغيل Ollama اختياريًا
- خدمة `pg_backup`: نسخ احتياطي يومي (افتراضي 03:00) في volume `backups`، احتفاظ 14 يومًا

## Netlify (الواجهة)

إعداد الجذر في `netlify.toml`: `base = frontend`، بناء `npm run build`، نشر `dist`.
عيّن `VITE_API_URL` لكل سياق (إنتاج / معاينة PR).

## Render

`render.yaml` يعرّف خدمة web + worker + Postgres + Redis. اربط الريبو من لوحة Render وعدّل `CORS_ORIGINS`.

## Fly.io

استخدم `fly.toml` كبديل؛ انشر الصورة من `deploy/backend.Dockerfile`.

## GitHub Actions

- `ci.yml`: باكند (uv + pytest مع postgres/redis) + فرونت (lint/typecheck/build)
- `deploy.yml`: بعد CI على `main` يستدعي `RENDER_DEPLOY_HOOK`
- `smoke.yml`: Playwright ضد `BASE_URL` بعد النشر

## متغيرات مطلوبة (مرجع)

| متغير | الاستخدام |
|--------|-----------|
| `POSTGRES_PASSWORD` | Compose / DB |
| `SECRET_KEY` | JWT FastAPI |
| `DATABASE_URL` | Render/Fly |
| `REDIS_URL` | Celery |
| `VITE_API_URL` | بناء الواجهة |
| `VITE_MOCK` | `1` لتشغيل MSW بدون API |
| `VITE_WHATSAPP_NUMBER` | رابط wa.me |
| `RENDER_DEPLOY_HOOK` | GitHub secret للنشر |