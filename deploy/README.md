# Deployment

Keep secrets in platform environment variables. Never commit credentials or production data.

## Render backend and infrastructure

The Render Blueprint is `deploy/render.yaml`. When creating the Blueprint in Render, select this file as the Blueprint path.

It provisions:
- `cod-budget-api` — FastAPI web service, with `/api/v1/health` health checks.
- `cod-budget-worker` — Celery worker that consumes queued connector and background tasks.
- `cod-budget-beat` — single-instance Celery Beat scheduler for the configured weekly planning schedule.
- `cod-budget-redis` — private Key Value (Redis) service.
- `cod-budget-db` — PostgreSQL database.

The API, worker, and Beat scheduler receive one `REDIS_URL` connection string from the same private Redis service. Backend settings derive Celery broker database `/0` and result-backend database `/1` from that URL, matching the local Docker Compose layout. The worker and Beat scheduler inherit the API's generated production secrets and required account-password settings so their production configuration validates consistently. Keep exactly one Beat instance to avoid duplicate periodic task dispatch.

The API, worker, and Beat services deploy from `main` only after GitHub checks pass (`autoDeployTrigger: checksPass`). Confirm the Render Blueprint is connected to this repository and that its selected path is `deploy/render.yaml`.

Set `CORS_ORIGINS` on the Render API service to the exact public Netlify site origin, for example `https://your-site.netlify.app`. Add any production custom domain as another comma-separated origin. Do not include API paths.

The API Blueprint forces `GATEWAY_MODE=real` so missing provider credentials cannot silently switch customer requests to the deterministic fake LLM. Add at least one provider key directly to the Render API service as a secret: `GEMINI_API_KEY` or `GOOGLE_API_KEY`, `OPENAI_API_KEY`, or `DEEPSEEK_API_KEY`. For Anthropic, also set `ANTHROPIC_API_KEY` and explicitly configure `GATEWAY_MODELS` with an Anthropic model. The gateway tries its configured model cascade; ensure the selected model has a matching provider credential. Do not put provider keys in Git or in a `VITE_*` variable. LLM requests will fail closed until a valid provider key and compatible model are configured.

## Netlify frontend

The repository `netlify.toml` defines:
- Base directory: `frontend`
- Build command: `npm run build`
- Publish directory: `dist`
- Production mocks disabled and deploy-preview/branch-deploy mocks enabled.

In Netlify Production build environment variables, set:
- `VITE_API_URL` = the Render API origin, for example `https://cod-budget-api.onrender.com` (origin only; the client adds `/api/v1`).
- `VITE_MOCK` = `0`.

`VITE_API_URL` is embedded into the built frontend. It is a public endpoint, not a secret. Never put credentials or private keys in a `VITE_*` variable.

The Netlify site origin must also be present in the Render API's `CORS_ORIGINS` setting. A correct API URL without matching CORS configuration will still fail in the browser.

E-commerce and data-source connectors (WooCommerce, Shopify, EasyOrders, Bosta, and CSV/report imports) use per-store credentials configured from the application. The backend encrypts connector credentials before persisting them; configure and test each connector from its store settings after deployment. Meta, Google Ads, and TikTok CSV/report flows are upload-based where the connector does not support direct sync.

## Production smoke checks

Create these GitHub Actions repository variables (Settings → Secrets and variables → Actions → Variables):
- `PRODUCTION_URL` — the Netlify site origin, such as `https://your-site.netlify.app`.
- `API_BASE_URL` — the Render API origin, such as `https://cod-budget-api.onrender.com`.

Both must be HTTPS origins without a path. `API_BASE_URL` must match Netlify's `VITE_API_URL`.

After a successful CI run on `main`, the Playwright smoke test opens the production frontend and calls the Render `/api/v1/health` endpoint from the browser. This verifies the public frontend, API health, and browser CORS connection without logging into a demo account or changing production data. The scheduled and manual smoke runs use the same production endpoints.

If either GitHub variable is missing, the workflow records a warning and skips the live smoke test. It never falls back to the local mock app. Once both origins are configured, the next successful main CI run (or a manual Smoke E2E run) performs the browser-to-API check.

## Docker Compose (local / VPS)

From the repository root, provide private values in your shell or a local ignored `.env` file, then run:

```bash
docker compose -f deploy/docker-compose.yml up --build
```

Services include PostgreSQL, Redis, FastAPI, Celery worker/beat, nginx frontend, and daily PostgreSQL backups. See `.env.example` for variable names. Do not reuse example values in production.

## GitHub Actions

- `ci.yml`: PostgreSQL-backed backend/integration tests, frontend lint/typecheck/build, and cross-platform prompt freeze checks.
- `smoke.yml`: non-mutating end-to-end check against the actual Netlify and Render origins.
- Render deploys are controlled by the Render Blueprint's Git integration after checks pass. Netlify deploys are controlled by the Netlify Git integration.
