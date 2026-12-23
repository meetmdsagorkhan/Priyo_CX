#!/bin/sh
# Deploy Priyo Helpdesk (local core) on the server, from the project folder, after the new commit is checked out
# (git fetch <bundle or remote> && git merge --ff-only FETCH_HEAD). Run it in the foreground: some shared hosts
# cut SSH sessions that leave background jobs. See docs/DEPLOY_PLAN.md.
#
#   scripts/deploy_local_core.sh
#
# 1. backs up the database (scripts/backup_local_core.sh) and stops if that fails;
# 2. keeps the running image as priyo-cx/bridge:rollback-<old commit> for a quick rollback;
# 3. builds and starts the new version (the migration runs first, forward only);
# 4. waits for the bridge to report ready, restarts the edge and prints the state.
set -eu
cd "$(dirname "$0")/.."
FILES="-f deploy/compose.priyo.yml"
if grep -q '^PRIYO_BEHIND_PROXY=true' .env 2>/dev/null; then FILES="$FILES -f deploy/compose.behind-proxy.yml"; fi
PROFILE=""
if grep -q '^BRIDGE_CLAMD_HOST=priyo-clamd' .env 2>/dev/null; then PROFILE="--profile attachment-scan"; fi
C="docker compose $PROFILE --project-directory $PWD --env-file .env $FILES"

NEW=$(git rev-parse --short HEAD)
OLD=$(docker inspect --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}' priyo-cx/bridge:0.3.0 2>/dev/null || true)
[ -n "$OLD" ] || OLD=previous-$(date -u +%Y%m%d%H%M)

echo "== 1/4 backup"
if docker inspect priyo-cx-priyo-db-1 >/dev/null 2>&1; then
  scripts/backup_local_core.sh
else
  echo "(first installation: no database yet, nothing to back up)"
fi

echo "== 2/4 keep the running image as priyo-cx/bridge:rollback-$OLD"
docker tag priyo-cx/bridge:0.3.0 "priyo-cx/bridge:rollback-$OLD" 2>/dev/null || echo "(no running image yet)"

echo "== 3/4 build and start $NEW"
LOG=$(mktemp)
if ! $C build --build-arg "PRIYO_REVISION=$NEW" priyo-bridge > "$LOG" 2>&1; then tail -20 "$LOG"; echo "build failed: nothing changed" >&2; exit 1; fi
if ! $C up -d > "$LOG" 2>&1; then tail -20 "$LOG"; echo "start failed: see above; rollback steps in docs/DEPLOY_PLAN.md" >&2; exit 1; fi
tail -4 "$LOG"; rm -f "$LOG"
docker logs priyo-cx-priyo-migrate-1 2>&1 | tail -1

echo "== 4/4 check"
for i in $(seq 1 30); do
  if [ "$(docker inspect --format '{{.State.Health.Status}}' priyo-cx-priyo-bridge-1 2>/dev/null)" = healthy ]; then break; fi
  sleep 4
done
$C restart priyo-edge 2>&1 | tail -1
docker ps --format '{{.Names}} {{.Status}}' | grep priyo-cx-priyo
echo "deployed $NEW; rollback image: priyo-cx/bridge:rollback-$OLD"
