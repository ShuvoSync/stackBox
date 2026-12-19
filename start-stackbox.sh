#!/usr/bin/env bash
set -e

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"

echo "Starting stackBox..."

if ! command -v podman >/dev/null 2>&1; then
  echo "Podman is not installed."
  echo "Install Podman from https://podman.io/docs/installation, then run this launcher again."
  read -r -p "Press Enter to close..."
  exit 1
fi

systemctl --user enable --now podman.socket >/dev/null 2>&1 || true

if podman compose version >/dev/null 2>&1; then
  compose() {
    podman compose "$@"
  }
elif command -v podman-compose >/dev/null 2>&1; then
  compose() {
    podman-compose "$@"
  }
else
  echo "Podman Compose is not installed."
  echo "Install 'podman compose' or 'podman-compose', then run this launcher again."
  read -r -p "Press Enter to close..."
  exit 1
fi

export CONTAINER_SOCKET="/run/user/$(id -u)/podman/podman.sock"
export CONTAINER_ENGINE=podman

echo "Building the shared module image..."
podman build -f modules/base/Containerfile -t localhost/stackbox-module-base:latest modules/base

echo "Starting stackBox services..."
compose up -d --build

echo "Waiting for the dashboard..."
for _ in {1..30}; do
  if curl --fail --silent http://localhost:8080/health >/dev/null 2>&1; then
    echo "stackBox is ready."
    if command -v xdg-open >/dev/null 2>&1; then
      xdg-open http://localhost:8080/ >/dev/null 2>&1 &
    fi
    exit 0
  fi
  sleep 1
done

echo "The dashboard did not become ready."
echo "Run 'podman ps' or './start-stackbox.sh' again to check the containers."
read -r -p "Press Enter to close..."
exit 1
