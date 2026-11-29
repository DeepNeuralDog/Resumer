#!/usr/bin/env bash
# Build deploy/resumer.db.enc from a local SQLite database.
#
# The snapshot is encrypted because this repository is public. The same key
# must be set as DB_SEED_KEY on the Render service.
set -euo pipefail

cd "$(dirname "$0")/.."

SOURCE_DB="${1:-resumer.db}"
SEED_DIR="deploy"
SNAPSHOT="$SEED_DIR/resumer.db"
SEED_FILE="$SEED_DIR/resumer.db.enc"
KEY_FILE=".db_seed_key"

if [[ ! -f "$SOURCE_DB" ]]; then
    echo "Database not found: $SOURCE_DB" >&2
    exit 1
fi

mkdir -p "$SEED_DIR"
rm -f "$SNAPSHOT" "$SNAPSHOT-wal" "$SNAPSHOT-shm"
trap 'rm -f "$SNAPSHOT" "$SNAPSHOT-wal" "$SNAPSHOT-shm" "${TMP_CHECK:-}"' EXIT

# VACUUM INTO produces a consistent, WAL-free copy without the source's
# journal files.
uv run python - "$SOURCE_DB" "$SNAPSHOT" <<'PY'
import sqlite3
import sys

source, target = sys.argv[1], sys.argv[2]
conn = sqlite3.connect(source)
conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
conn.execute("VACUUM INTO ?", (target,))
conn.close()

check = sqlite3.connect(target)
print("integrity:", check.execute("PRAGMA integrity_check").fetchone()[0])
for table in ("users", "skills", "skill_versions", "projects"):
    try:
        count = check.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        print(f"{table}: {count}")
    except sqlite3.Error:
        pass
check.close()
PY

if [[ ! -s "$KEY_FILE" ]]; then
    openssl rand -hex 32 > "$KEY_FILE"
    chmod 600 "$KEY_FILE"
    echo "Generated $KEY_FILE"
fi

openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 -salt \
    -in "$SNAPSHOT" -out "$SEED_FILE" -pass "file:$KEY_FILE"

TMP_CHECK="$(mktemp)"
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 \
    -in "$SEED_FILE" -out "$TMP_CHECK" -pass "file:$KEY_FILE"
cmp -s "$SNAPSHOT" "$TMP_CHECK"
echo "Wrote $SEED_FILE"
echo "DB_SEED_KEY=$(cat "$KEY_FILE")"
echo
echo "Commit $SEED_FILE, then set DB_SEED_KEY on Render."
echo "Set DB_SEED_FORCE=true for one deploy to overwrite an existing disk database."
