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
# Never allow inherited Compose options or .env to select remote projects or hosts.
unset COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PROFILES COMPOSE_ENV_FILES DOCKER_HOST DOCKER_CONTEXT
socket=$(docker context inspect --format '{{.Endpoints.docker.Host}}')
case "$socket" in unix:///*) ;; *) echo "Docker must use a local Unix socket" >&2; exit 1 ;; esac
project="npmatch-bench-$(openssl rand -hex 8)"
compose() { docker compose --env-file /dev/null -p "$project" -f tests/bench-search/compose.yml "$@"; }
case "${1:-}" in
  prepare)
    compose pull postgres qdrant
    compose build bench
    ;;
  run)
    cleanup() { compose down --volumes --remove-orphans; }
    trap cleanup EXIT HUP INT TERM
    compose up -d --no-build --pull never postgres qdrant
    # Qdrant has no healthcheck in its minimal image; check its actual HTTP endpoint.
    compose run --rm --no-deps --pull never bench python -c 'import time,urllib.request
for i in range(60):
 try:
  urllib.request.urlopen("http://qdrant:6333/readyz", timeout=2); break
 except OSError:
  time.sleep(1)
else: raise SystemExit("Qdrant readiness timed out")'
    compose run --rm --no-deps --pull never bench
    ;;
  *) echo "Usage: $0 prepare|run" >&2; exit 2 ;;
esac
