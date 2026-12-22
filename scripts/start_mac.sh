#!/usr/bin/env bash
#
# Start FinAlly (macOS / Linux).
#
#   ./scripts/start_mac.sh                # build if needed, run, open browser
#   ./scripts/start_mac.sh --build        # force a rebuild first
#   ./scripts/start_mac.sh --no-browser   # do not open a browser
#
# Idempotent: running it twice replaces the container and leaves the data
# volume untouched.

set -euo pipefail

IMAGE_NAME="${FINALLY_IMAGE:-finally}"
CONTAINER_NAME="${FINALLY_CONTAINER:-finally}"
VOLUME_NAME="${FINALLY_VOLUME:-finally-data}"
PORT="${PORT:-8000}"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

die() {
    printf '\nError: %s\n\n' "$1" >&2
    exit 1
}

usage() {
    sed -n '3,11p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
    exit 0
}

FORCE_BUILD=0
OPEN_BROWSER=1
for arg in "$@"; do
    case "$arg" in
        --build)      FORCE_BUILD=1 ;;
        --no-browser) OPEN_BROWSER=0 ;;
        -h|--help)    usage ;;
        *)            die "Unknown option: $arg (try --help)" ;;
    esac
done

# --- preflight ------------------------------------------------------------

command -v docker >/dev/null 2>&1 \
    || die "Docker is not installed. Install Docker Desktop: https://docs.docker.com/get-docker/"

docker info >/dev/null 2>&1 \
    || die "Docker is installed but the daemon is not responding. Start Docker Desktop, wait for the whale icon to settle, then run this script again."

if [[ ! -f .env ]]; then
    die ".env not found in $REPO_ROOT.
       Create it and add your OpenRouter key:
           cp .env.example .env
           \$EDITOR .env"
fi

if grep -Eq '^[[:space:]]*OPENROUTER_API_KEY=[[:space:]]*(your-openrouter-api-key-here)?[[:space:]]*$' .env; then
    printf 'Warning: OPENROUTER_API_KEY is not set in .env — everything works except the AI chat panel.\n\n'
fi

# --- build ----------------------------------------------------------------

if [[ "$FORCE_BUILD" -eq 1 ]] || ! docker image inspect "$IMAGE_NAME" >/dev/null 2>&1; then
    echo "Building the $IMAGE_NAME image (first build takes a few minutes)..."
    docker build -t "$IMAGE_NAME" . || die "Docker build failed — see the output above."
fi

# --- run ------------------------------------------------------------------

# Idempotent: remove any container of this name, running or not. The named
# volume is deliberately left alone, so the database survives.
if [[ -n "$(docker ps -aq --filter "name=^${CONTAINER_NAME}$")" ]]; then
    echo "Replacing the existing $CONTAINER_NAME container (data volume kept)..."
    docker rm -f "$CONTAINER_NAME" >/dev/null
fi

echo "Starting FinAlly..."
if ! docker run -d \
        --name "$CONTAINER_NAME" \
        -p "${PORT}:8000" \
        -v "${VOLUME_NAME}:/app/db" \
        --env-file .env \
        --restart unless-stopped \
        "$IMAGE_NAME" >/dev/null; then
    die "Could not start the container. If the message above mentions the port,
       something else is already listening on ${PORT}. Free it, or run:
           PORT=8080 ./scripts/start_mac.sh"
fi

# --- wait for the app to answer -------------------------------------------

health_ok() {
    if command -v curl >/dev/null 2>&1; then
        curl -fsS --max-time 2 "http://localhost:${PORT}/api/health" >/dev/null 2>&1
    elif command -v python3 >/dev/null 2>&1; then
        python3 -c "import urllib.request,sys; urllib.request.urlopen('http://localhost:${PORT}/api/health', timeout=2)" >/dev/null 2>&1
    else
        return 0   # no probe available; assume it came up
    fi
}

printf 'Waiting for the app to come up'
for _ in $(seq 1 60); do
    if health_ok; then
        READY=1
        break
    fi
    if [[ -z "$(docker ps -q --filter "name=^${CONTAINER_NAME}$")" ]]; then
        printf '\n\nThe container exited. Last 40 log lines:\n\n'
        docker logs --tail 40 "$CONTAINER_NAME" || true
        die "FinAlly failed to start."
    fi
    printf '.'
    sleep 1
done
printf '\n\n'

if [[ "${READY:-0}" -ne 1 ]]; then
    printf 'The container is running but /api/health did not answer within 60s.\nLast 40 log lines:\n\n'
    docker logs --tail 40 "$CONTAINER_NAME" || true
    die "FinAlly did not become healthy."
fi

echo "FinAlly is running at http://localhost:${PORT}"
echo "Stop it with: ./scripts/stop_mac.sh"
echo ""

if [[ "$OPEN_BROWSER" -eq 1 ]]; then
    if command -v open >/dev/null 2>&1; then
        open "http://localhost:${PORT}" || true
    elif command -v xdg-open >/dev/null 2>&1; then
        xdg-open "http://localhost:${PORT}" >/dev/null 2>&1 || true
    fi
fi
