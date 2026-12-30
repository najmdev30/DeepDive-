#!/usr/bin/env bash
# Restore a dump produced by backup.sh into an empty database.
#   DATABASE_URL=postgresql://... ./scripts/restore.sh backups/deepdive-XXXX.sql.gz
set -euo pipefail
FILE="${1:?usage: restore.sh <dump.sql.gz>}"
: "${DATABASE_URL:?DATABASE_URL must be set}"
PGURL="${DATABASE_URL/postgresql+psycopg:\/\//postgresql:\/\/}"
gunzip -c "$FILE" | psql "$PGURL"
echo "✓ restored $FILE"
