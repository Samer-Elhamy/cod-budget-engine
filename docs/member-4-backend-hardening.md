# Member 4 — Backend, Data, Security and Connector Hardening

## Implemented in this branch

- Added production settings validation for PostgreSQL, private secrets, a stable PII salt, disabled demo data, non-default initial account passwords, and non-eager Celery execution.
- Added recursive PII scrubbing for nested dictionaries, lists and tuples, including private customer contact fields.
- Added migration `006_store_membership_scoped_rls` to constrain store-scoped records to explicit store membership, including users who belong to only one store within a tenant.
- Added canonical ingestion validation for identities, dates, numeric values, quantities, product economics and incomplete pagination responses.
- Made snapshot updates happen only after a complete bundle passes validation. Failed uploads and connector syncs leave the previous snapshot untouched and create an ingestion record.
- Added idempotent upserts for orders, products, shipments, inventory and ad-spend records. Duplicate inventory and ad spend within a source batch are aggregated.
- Aligned backend response shapes for stores, dashboard, plans, recommendations, changelog, Ask Team, system status and the frontend's `text` message payload.
- Added a dedicated creative execution path and tenant-aware gateway calls.
- Reworked state history to count order/product facts once and use the latest shipment event rather than every shipment status row.
- Reworked reporting so that missing delivery, cash-collection, return/refund or product-cost evidence is exposed as unavailable rather than silently estimated.
- Restricted connector URL destinations and disabled unexpected redirect-following where provider credentials could otherwise be forwarded to another host.

## Connector support and constraints

| Connector | Behavior | Constraint |
|---|---|---|
| WooCommerce | REST v3, Link-header pagination, page-count consistency check | Requires HTTPS outside localhost; rejects private IP destinations and redirects; size is unknown unless an explicit size attribute is present. |
| Shopify | REST Admin API with Link pagination and version-fallback detection | Defaults to API version 2026-10. REST is a legacy API; migrate to GraphQL for a new long-lived integration. |
| EasyOrders | Partner Apps orders endpoint with cursor pagination | Vendor endpoint covers only the last 14 days and at most 500 orders. OAuth token refresh is not implemented in this adapter. |
| Bosta | v2 deliveries endpoint and CSV upload | Direct API pagination has not been verified. A full 100-row response is rejected as potentially incomplete. |
| Meta / Google / TikTok | CSV report ingestion | Direct ad-platform API sync is not enabled in this branch. |

## Production rollout requirements

Do not deploy this branch to a production database until the following are completed:

1. Set `ENVIRONMENT=production`.
2. Set unique private values for `SECRET_KEY`, `CONNECTOR_CREDENTIALS_KEY` and `PII_SALT`. Use at least 32 characters for each, keep them in the deployment secret manager and back them up securely.
3. Use PostgreSQL and set `ALLOW_DEMO_DATA=false`.
4. Replace all initial account passwords with private values.
5. Set `CELERY_TASK_ALWAYS_EAGER=false` and configure `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND` to the managed Redis service.
6. Run Alembic migrations with a migration owner role. Run the application with the restricted non-superuser role and verify RLS in PostgreSQL.
7. Test every connector with a dedicated store, real provider credentials and the required read scopes. Check pagination, webhook/event status mapping and data reconciliation against the provider export.
8. Before activating a live planning workflow, reconcile at least one real store's orders, line items, inventory, ad spend, shipping statuses, costs and cash collection against its source systems.

## Reporting integrity

- Sales are not shown as a complete delivered-sales value when shipment-state coverage is incomplete.
- Cash collected is unavailable unless every delivered order has an actual cash-collected value.
- Profit is unavailable when return/refund evidence is incomplete or when required product economics and order line items are missing.
- Stockouts avoided and holdout comparison remain unavailable until event-level evidence and a valid experiment dataset are stored for the store.
- These controls are intentional. A blank or unavailable KPI is safer than a fabricated financial result.

## Ownership hand-off

- Member 5 should update frontend types and render states for nullable sales, cash and weekly profit fields. The frontend's upload type should include products and Google Ads uploads, and its upload result should read the `rows` field.
- Member 6 should add the production environment variables and Redis/Celery settings to Render, ensure the migration runs before web and worker boot, and validate the deployment hook.
- A PostgreSQL environment is required to execute the RLS integration test. SQLite does not exercise PostgreSQL policies.
