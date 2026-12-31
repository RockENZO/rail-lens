#!/bin/sh
# Only stop the Compose service this invocation started. Never remove data.
set -eu
mode=$1
shift
if [ "$mode" = test ]; then
    if [ -n "${RAIL_LENS_TEST_DATABASE_URL:-}" ]; then
        export RAIL_LENS_DATABASE_URL="$RAIL_LENS_TEST_DATABASE_URL"
        exec "$@"
    fi
    export COMPOSE_PROJECT_NAME=rail-lens-validation
    export RAIL_LENS_DB_PORT="${RAIL_LENS_VALIDATION_PORT:-55433}"
elif [ -n "${RAIL_LENS_DATABASE_URL:-}" ]; then
    exec "$@"
fi
export RAIL_LENS_DATABASE_URL="postgresql://rail:rail-local@127.0.0.1:${RAIL_LENS_DB_PORT:-55432}/rail"
if [ "$mode" = test ]; then
    export RAIL_LENS_TEST_DATABASE_URL="$RAIL_LENS_DATABASE_URL"
fi
existing=$(docker compose ps -q --status running db)
if [ -z "$existing" ]; then
    trap 'docker compose stop db' EXIT
    trap 'exit 130' INT TERM
    docker compose up -d --wait db
fi
"$@"
