#!/usr/bin/env bash
# DeepDive Online — database backup.
#
# Faable's free plan has NO managed database and NO backups, so the data lives in
# an external Postgres (Neon free tier) and *you* are responsible for copies.
# This script dumps the whole database to a gzip file and keeps the last N days.
#
#   DATABASE_URL=postgresql://... ./scripts/backup.sh [backup_dir] [keep_days]
#
# Cron (any always-on machine, a laptop, or a GitHub Action at 03:00 UTC):
#   0 3 * * * cd /srv/deepdive/server && ./scripts/backup.sh /srv/backups 14
set -euo pipefail

DIR="${1:-./backups}"
KEEP="${2:-14}"
: "${DATABASE_URL:?DATABASE_URL must be set}"

# SQLAlchemy style URLs (postgresql+psycopg://) are not understood by pg_dump
PGURL="${DATABASE_URL/postgresql+psycopg:\/\//postgresql:\/\/}"
PGURL="${PGURL/postgresql+psycopg2:\/\//postgresql:\/\/}"

mkdir -p "$DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$DIR/deepdive-$STAMP.sql.gz"

echo "→ dumping to $OUT"
pg_dump --no-owner --no-privileges --clean --if-exists "$PGURL" | gzip -9 > "$OUT"

# quick sanity check: the dump must contain every core table
for t in players runs best_scores player_achievements; do
  gzip -dc "$OUT" | grep -q "CREATE TABLE public.$t" || { echo "!! dump is missing $t"; exit 1; }
done
echo "✓ $(du -h "$OUT" | cut -f1) $OUT"

# retention
find "$DIR" -name 'deepdive-*.sql.gz' -type f -mtime "+$KEEP" -print -delete
echo "✓ kept the last $KEEP days"
