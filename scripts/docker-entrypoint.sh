#!/bin/sh
# Seed the SQLite database on first boot, then start the app.
#
# The repository is public, so the database snapshot is committed encrypted.
# Set DB_SEED_KEY in Northflank (or locally) to the key used to create it.
set -eu

umask 077

DB_PATH="${SQLITE_DB_PATH:-/app/data/resumer.db}"
DB_DIR="$(dirname "$DB_PATH")"
SEED_PATH="${DB_SEED_PATH:-/app/deploy/resumer.db.enc}"

mkdir -p "$DB_DIR"

seed_database() {
    if [ ! -s "$SEED_PATH" ]; then
        echo "No database seed at $SEED_PATH; starting with an empty database." >&2
        return 0
    fi

    if [ -z "${DB_SEED_KEY:-}" ]; then
        echo "WARNING: $DB_PATH is missing but DB_SEED_KEY is not set." >&2
        echo "Starting with an empty database; set DB_SEED_KEY and redeploy to restore the seed." >&2
        return 0
    fi

    echo "Decrypting database seed from $SEED_PATH..."
    tmp_path="${DB_PATH}.seed.tmp"
    rm -f "$tmp_path"

    if ! openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 \
        -in "$SEED_PATH" -out "$tmp_path" -pass env:DB_SEED_KEY; then
        rm -f "$tmp_path"
        echo "ERROR: could not decrypt $SEED_PATH. Check DB_SEED_KEY." >&2
        exit 1
    fi

    # A stale WAL/SHM pair from a previous database must never be paired with
    # the freshly seeded file.
    rm -f "${DB_PATH}-wal" "${DB_PATH}-shm"
    mv "$tmp_path" "$DB_PATH"
    chmod 600 "$DB_PATH"
    echo "Database seeded at $DB_PATH."
}

if [ "${DB_SEED_FORCE:-false}" = "true" ] || [ ! -s "$DB_PATH" ]; then
    seed_database
else
    echo "Using existing database at $DB_PATH."
fi

# exec keeps uvicorn as PID 1 so the platform's SIGTERM reaches it directly.
exec uvicorn api.index:app \
    --host 0.0.0.0 \
    --port "${PORT:-8080}" \
    --proxy-headers \
    --forwarded-allow-ips="*"
