#!/bin/sh
set -eu
STAMP=$(date +%Y%m%d_%H%M%S)
FILE="/backups/cod_budget_${STAMP}.sql.gz"
pg_dump -h "${PGHOST}" -U "${PGUSER}" -d "${PGDATABASE}" | gzip > "$FILE"
find /backups -name 'cod_budget_*.sql.gz' -mtime +14 -delete