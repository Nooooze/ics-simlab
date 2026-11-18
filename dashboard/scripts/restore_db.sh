#!/usr/bin/env bash
# Restores a dump created by backup_db.sh. DELETES the current ThingsBoard database first!
# Usage: scripts/restore_db.sh backups/thingsboard-YYYY-MM-DD_HHMM.sql.gz
set -euo pipefail
cd "$(dirname "$0")/.."
file="${1:?Usage: scripts/restore_db.sh <backup-file.sql.gz>}"
[ -f "$file" ] || { echo "File not found: $file"; exit 1; }
read -r -p "This replaces ALL current ThingsBoard data with $file. Type 'yes' to continue: " answer
[ "$answer" = "yes" ] || { echo "Aborted."; exit 1; }
docker compose stop thingsboard-ce
docker compose exec -T postgres psql -U postgres -d postgres -c "DROP DATABASE IF EXISTS thingsboard;"
docker compose exec -T postgres psql -U postgres -d postgres -c "CREATE DATABASE thingsboard;"
gunzip -c "$file" | docker compose exec -T postgres psql -U postgres -d thingsboard
docker compose start thingsboard-ce
echo "Restore finished. ThingsBoard needs a few minutes to start."
