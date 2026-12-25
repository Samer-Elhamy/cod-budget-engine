FROM postgres:16-alpine
RUN apk add --no-cache dcron
COPY deploy/scripts/pg_backup.sh /usr/local/bin/pg_backup.sh
RUN chmod +x /usr/local/bin/pg_backup.sh
CMD sh -c 'echo "$BACKUP_CRON /usr/local/bin/pg_backup.sh" | crontab - && crond -f -l 8'