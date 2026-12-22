#!/usr/bin/env bash
# Dump the PostgreSQL library schema, check that the dump is readable, keep the newest copies.
# Exits non-zero on any failure, so systemd marks the unit as failed.
set -euo pipefail
umask 077

BACKUP_DIR=${UTH_BACKUP_DIR:?Set UTH_BACKUP_DIR}
CONTAINER=${UTH_BACKUP_CONTAINER:-uth-library-postgres-1}
DB_USER=${UTH_BACKUP_USER:-uth_app}
DB_NAME=${UTH_BACKUP_DB:-uth_library}
KEEP=${UTH_BACKUP_KEEP:-14}
MIN_FREE_MB=${UTH_BACKUP_MIN_FREE_MB:-500}

mkdir -p "$BACKUP_DIR"
exec 9>"$BACKUP_DIR/.lock"
flock -n 9 || { echo "Another backup is running" >&2; exit 1; }

free_mb=$(df -Pm "$BACKUP_DIR" | awk 'NR==2 {print $4}')
[ "$free_mb" -ge "$MIN_FREE_MB" ] || { echo "Only ${free_mb} MB free, need ${MIN_FREE_MB} MB" >&2; exit 1; }

out="$BACKUP_DIR/uth-library-$(date -u +%Y%m%d-%H%M%S).dump"
trap 'rm -f "$out.part"' EXIT
docker exec "$CONTAINER" pg_dump -U "$DB_USER" -d "$DB_NAME" --format=custom --schema=uth_library \
  --no-owner --no-privileges > "$out.part"

# Reading every table back catches a truncated dump. A table of contents alone does not.
tables=$(docker exec -i "$CONTAINER" pg_restore --list < "$out.part" | grep -c 'TABLE DATA' || true)
[ "$tables" -ge 20 ] || { echo "Backup check failed: only $tables tables" >&2; exit 1; }
docker exec -i "$CONTAINER" pg_restore --file=/dev/null < "$out.part"
mv "$out.part" "$out"

# Only files this script names are ever removed, and only after a good new dump exists.
ls -1t "$BACKUP_DIR"/uth-library-*.dump | tail -n +"$((KEEP + 1))" | xargs -r rm -f
echo "BACKUP_OK $(basename "$out") $(du -h "$out" | cut -f1) tables=$tables kept=$(ls -1 "$BACKUP_DIR"/uth-library-*.dump | wc -l)"
