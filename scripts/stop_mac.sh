#!/usr/bin/env bash
#
# Stop FinAlly (macOS / Linux).
#
#   ./scripts/stop_mac.sh
#
# Idempotent: safe to run when nothing is running. The named data volume is
# never removed, so your portfolio, trades and chat history survive.

set -euo pipefail

CONTAINER_NAME="${FINALLY_CONTAINER:-finally}"
VOLUME_NAME="${FINALLY_VOLUME:-finally-data}"

die() {
    printf '\nError: %s\n\n' "$1" >&2
    exit 1
}

command -v docker >/dev/null 2>&1 \
    || die "Docker is not installed, so there is nothing to stop."

docker info >/dev/null 2>&1 \
    || die "Docker is installed but the daemon is not responding. Start Docker Desktop and try again."

if [[ -n "$(docker ps -aq --filter "name=^${CONTAINER_NAME}$")" ]]; then
    echo "Stopping FinAlly..."
    docker rm -f "$CONTAINER_NAME" >/dev/null
    echo "FinAlly stopped. Your data is still in the '${VOLUME_NAME}' volume."
else
    echo "FinAlly is not running. Nothing to do."
fi

echo ""
echo "To start again:            ./scripts/start_mac.sh"
echo "To erase saved data:       docker volume rm ${VOLUME_NAME}   (not done here)"
