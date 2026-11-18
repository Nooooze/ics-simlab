#!/usr/bin/env bash
# Creates a compressed SQL dump of the ThingsBoard database (accounts, dashboards, devices, ...).
# Usage (from anywhere): scripts/backup_db.sh
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p backups
file="backups/thingsboard-$(date +%Y-%m-%d_%H%M).sql.gz"
docker compose exec -T postgres pg_dump -U postgres thingsboard | gzip > "$file"
echo "Backup written to $file"
