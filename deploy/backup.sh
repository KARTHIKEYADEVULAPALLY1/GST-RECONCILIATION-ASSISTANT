#!/bin/sh
# Daily PostgreSQL backups for docker-compose.prod.yml (service "db-backup").
# Connection details come from PGHOST / PGUSER / PGPASSWORD / PGDATABASE.
#   sh /backup.sh        run forever: back up now, then every BACKUP_INTERVAL_HOURS
#   sh /backup.sh once   take one backup and exit
set -eu

DIR=/backups
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
INTERVAL_HOURS="${BACKUP_INTERVAL_HOURS:-24}"
mkdir -p "$DIR"

backup() {
  stamp=$(date -u +%Y%m%d-%H%M%S)
  partial="$DIR/.gst-$stamp.dump.partial"
  # Custom format (-Fc): compressed, and pg_restore can restore it selectively.
  if pg_dump --format=custom --file="$partial"; then
    mv "$partial" "$DIR/gst-$stamp.dump"
    echo "$(date -u +%FT%TZ) backup ok: gst-$stamp.dump ($(du -h "$DIR/gst-$stamp.dump" | cut -f1))"
  else
    rm -f "$partial"
    echo "$(date -u +%FT%TZ) backup FAILED" >&2
    return 1
  fi
  # Retention: delete backups older than KEEP_DAYS days (the newest one is always kept).
  find "$DIR" -maxdepth 1 -type f -name 'gst-*.dump' -mtime +"$((KEEP_DAYS - 1))" \
    ! -name "gst-$stamp.dump" -print -delete | sed 's/^/removed old backup: /'
}

if [ "${1:-}" = "once" ]; then
  backup
  exit $?
fi

until pg_isready -q; do sleep 5; done
while true; do
  backup || true
  sleep "$((INTERVAL_HOURS * 3600))"
done
