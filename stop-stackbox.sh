#!/usr/bin/env bash
set -e

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"

if podman compose version >/dev/null 2>&1; then
  podman compose down
elif command -v podman-compose >/dev/null 2>&1; then
  podman-compose down
else
  podman ps --format '{{.Names}}' | grep -E '^stackbox-(controller|edge-proxy)$' | xargs -r podman rm -f
fi

echo "stackBox stopped."
