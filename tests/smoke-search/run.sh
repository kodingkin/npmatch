#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
# Fail closed on inherited service endpoints before starting any container.
check_env() {
  name=$1 value=$2 expected=$3
  if [ -n "$value" ] && [ "$value" != "$expected" ]; then
    echo "Refusing inherited $name; unset it before running the fixture" >&2
    exit 1
  fi
}
check_env DATABASE_CONNECTION_STRING "${DATABASE_CONNECTION_STRING:-}" 'postgresql://fixture:fixture@postgres:5432/fixture'
check_env QDRANT_URL "${QDRANT_URL:-}" 'http://qdrant:6333'
check_env OPENAI_BASE_URL "${OPENAI_BASE_URL:-}" 'http://provider:9000/v1'
check_env API_URL "${API_URL:-}" 'http://backend:8000'
# Never allow inherited Compose options or .env to select remote projects or hosts.
unset COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PROFILES COMPOSE_ENV_FILES DOCKER_HOST DOCKER_CONTEXT
socket=$(docker context inspect --format '{{.Endpoints.docker.Host}}')
case "$socket" in unix:///*) ;; *) echo "Docker must use a local Unix socket" >&2; exit 1 ;; esac
project="npmatch-smoke-$(openssl rand -hex 8)"
compose() { docker compose --env-file /dev/null -p "$project" -f tests/smoke-search/compose.yml "$@"; }
case "${1:-}" in
  prepare)
    compose pull postgres qdrant
    compose build provider seed backend frontend
    ;;
  run)
    cleanup() { compose down --volumes --remove-orphans; }
    trap cleanup EXIT HUP INT TERM
    start_stores() {
    compose up -d --no-build --pull never postgres qdrant provider
    # Qdrant has no healthcheck in its minimal image; check its actual HTTP endpoint.
    compose run --rm --no-deps --pull never provider python -c 'import time,urllib.request
for i in range(60):
 try:
  urllib.request.urlopen("http://qdrant:6333/readyz", timeout=2); break
 except OSError:
  time.sleep(1)
else: raise SystemExit("Qdrant readiness timed out")'
    }
    start_stores
    compose run --rm --pull never seed /app/ingestion/node_modules/.bin/tsx /app/ingestion/src/fixture-seed.ts legacy
    compose run --rm --no-deps --pull never -e INDEX_READER_MODE=legacy backend /app/.venv/bin/python -c 'import asyncio
from app.search import package_search
results = asyncio.run(package_search("orbit"))
assert [(p["name"], p["version"]) for p in results] == [("fixture-orbit", "1.0.0")], results
print("PASS: legacy search before revision schema exists")'
    # A separate project guarantees the new-install check starts with empty stores.
    compose down --volumes --remove-orphans
    project="npmatch-smoke-$(openssl rand -hex 8)"
    start_stores
    compose run --rm --pull never seed
    revision=$(compose exec -T postgres psql -U fixture -d fixture -Atc "SELECT revision FROM index_revisions WHERE state = 'ready'")
    [ -n "$revision" ] || { echo "Missing ready revision" >&2; exit 1; }
    [ "$(compose exec -T postgres psql -U fixture -d fixture -Atc 'SELECT count(*) FROM active_index WHERE revision IS NOT NULL')" = 0 ] || { echo "Ingestion unexpectedly selected a revision" >&2; exit 1; }
    compose run --rm --no-deps --pull never seed /app/ingestion/node_modules/.bin/tsx /app/ingestion/src/select-index.ts "$revision" none
    compose up -d --no-build --pull never backend frontend
    verify() { compose run --rm --no-deps --pull never verify python /fixture/verify.py "$1"; }
    seed() { compose run --rm --no-deps --pull never seed /app/ingestion/node_modules/.bin/tsx /app/ingestion/src/fixture-seed.ts "$1"; }
    verify 1
    seed failed
    seed reject-failed
    seed reject-incompatible
    verify 1
    seed b
    verify 1
    seed stale
    seed switch
    if verify 1; then echo "Wrong revision unexpectedly passed" >&2; exit 1; fi
    verify 2
    seed rollback
    verify 1
    ;;
  *) echo "Usage: $0 prepare|run" >&2; exit 2 ;;
esac
