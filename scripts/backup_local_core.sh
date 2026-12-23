#!/bin/sh
# Back up Priyo Helpdesk (local core): one PostgreSQL custom-format dump of the priyo_bridge database, which holds
# every ticket, message, customer and file. Checked after writing (pg_restore --list), checksummed, kept for
# KEEP_DAYS days. Run on the server from the project folder, by hand or from deploy/systemd/priyo-backup.timer.
#
#   scripts/backup_local_core.sh            # writes $BACKUP_DIR/priyo_bridge-<UTC time>.dump (+ .sha256)
#
# Copy the result off the server (OFFSITE_COMMAND below, or your own job): a backup on the same disk does not
# survive losing the server. BRIDGE_CORE_SECRET_KEY is NOT in the dump; keep a copy of it somewhere safe and
# separate, or encrypted mailbox, channel and two-step secrets cannot be read after a restore.
set -eu
DB_CONTAINER=${DB_CONTAINER:-priyo-cx-priyo-db-1}
DB_NAME=${DB_NAME:-priyo_bridge}
BACKUP_DIR=${BACKUP_DIR:-$HOME/backups/priyo_cx-nightly}
KEEP_DAYS=${KEEP_DAYS:-14}
OFFSITE_COMMAND=${OFFSITE_COMMAND:-}   # e.g. 'rclone copy "$FILE" remote:priyo-backups/' (run with FILE set)

umask 077
mkdir -p "$BACKUP_DIR"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
FILE="$BACKUP_DIR/$DB_NAME-$STAMP.dump"
TMP="$FILE.partial"

docker exec "$DB_CONTAINER" pg_dump -U postgres -Fc "$DB_NAME" > "$TMP"
TABLES=$(docker exec -i "$DB_CONTAINER" pg_restore --list < "$TMP" | grep -c "TABLE DATA" || true)
if [ "${TABLES:-0}" -lt 10 ]; then
  echo "backup check failed: only ${TABLES:-0} tables in $TMP" >&2
  exit 1
fi
mv "$TMP" "$FILE"
( cd "$BACKUP_DIR" && sha256sum "$(basename "$FILE")" > "$(basename "$FILE").sha256" )
echo "backup ok: $FILE ($TABLES tables, $(du -h "$FILE" | cut -f1))"

if [ -n "$OFFSITE_COMMAND" ]; then
  FILE="$FILE" sh -c "$OFFSITE_COMMAND"
  echo "copied off the server"
fi

find "$BACKUP_DIR" -name "$DB_NAME-*.dump*" -type f -mtime +"$KEEP_DAYS" -delete
