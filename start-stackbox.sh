#!/usr/bin/env bash
set -e

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"

echo "Starting stackBox..."

container_engine_ready() {
  local candidate="$1"
  command -v "$candidate" >/dev/null 2>&1 || return 1
  "$candidate" version >/dev/null 2>&1 || return 1
  "$candidate" compose version >/dev/null 2>&1 ||
    command -v "$candidate-compose" >/dev/null 2>&1
}

ENGINE="${CONTAINER_ENGINE:-}"
if [[ -n "$ENGINE" ]]; then
  if ! container_engine_ready "$ENGINE"; then
    echo "Container engine '$ENGINE' is unavailable or has no Compose support."
    read -r -p "Press Enter to close..."
    exit 1
  fi
elif [[ -f .stackbox-engine ]]; then
  IFS= read -r SAVED_ENGINE < .stackbox-engine
  if container_engine_ready "$SAVED_ENGINE"; then
    ENGINE="$SAVED_ENGINE"
  fi
fi

if [[ -z "$ENGINE" ]]; then
  for candidate in docker podman; do
    if container_engine_ready "$candidate"; then
      ENGINE="$candidate"
      break
    fi
  done
fi

if [[ -z "$ENGINE" ]]; then
  echo "No running container engine with Compose support was found."
  echo "Install or start a Docker-compatible container engine and try again."
  read -r -p "Press Enter to close..."
  exit 1
fi

if [[ "$ENGINE" == "podman" ]]; then
  if command -v systemctl >/dev/null 2>&1; then
    systemctl --user enable --now podman.socket >/dev/null 2>&1 || true
  fi
  DEFAULT_SOCKET="/run/user/$(id -u)/podman/podman.sock"
else
  DEFAULT_SOCKET="/var/run/docker.sock"
fi

if [[ "$ENGINE" == "docker" ]]; then
  if [[ -n "${DOCKER_HOST:-}" ]]; then
    case "$DOCKER_HOST" in
      unix://*) DEFAULT_SOCKET="${DOCKER_HOST#unix://}" ;;
      *)
        echo "Remote engine endpoints cannot be mounted into the controller."
        echo "Use a local Unix socket with CONTAINER_SOCKET."
        read -r -p "Press Enter to close..."
        exit 1
        ;;
    esac
  else
    CONTEXT_SOCKET="$("$ENGINE" context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null || true)"
    if [[ "$CONTEXT_SOCKET" == unix://* ]]; then
      DEFAULT_SOCKET="${CONTEXT_SOCKET#unix://}"
    elif [[ -n "$CONTEXT_SOCKET" ]]; then
      echo "Remote engine endpoints cannot be mounted into the controller."
      echo "Use a local Unix socket with CONTAINER_SOCKET."
      read -r -p "Press Enter to close..."
      exit 1
    fi
  fi
fi

if "$ENGINE" compose version >/dev/null 2>&1; then
  compose() { "$ENGINE" compose "$@"; }
elif command -v "$ENGINE-compose" >/dev/null 2>&1; then
  compose() { "$ENGINE-compose" "$@"; }
else
  echo "A Compose implementation for '$ENGINE' is required."
  read -r -p "Press Enter to close..."
  exit 1
fi

export CONTAINER_ENGINE="$ENGINE"
export CONTAINER_SOCKET="${CONTAINER_SOCKET:-$DEFAULT_SOCKET}"
if [[ -z "${CONTAINER_CLI:-}" ]]; then
  case "$ENGINE" in
    docker|podman) CONTAINER_CLI="$ENGINE" ;;
    *) CONTAINER_CLI=docker ;;
  esac
fi
export CONTAINER_CLI

if [[ ! -S "$CONTAINER_SOCKET" ]]; then
  echo "Container engine socket was not found at '$CONTAINER_SOCKET'."
  echo "Set CONTAINER_SOCKET to the engine's Docker-compatible API socket."
  read -r -p "Press Enter to close..."
  exit 1
fi

"$ENGINE" version >/dev/null
printf '%s\n' "$ENGINE" > .stackbox-engine

echo "Building the shared module image..."
"$ENGINE" build -f modules/base/Containerfile -t localhost/stackbox-module-base:latest modules/base

echo "Starting stackBox services..."
compose up -d --build --force-recreate

echo "Waiting for the dashboard..."
for _ in {1..30}; do
  if curl --fail --silent http://localhost:8080/ready >/dev/null 2>&1; then
    echo "stackBox is ready."
    if command -v xdg-open >/dev/null 2>&1; then
      xdg-open http://localhost:8080/ >/dev/null 2>&1 &
    fi
    exit 0
  fi
  sleep 1
done

echo "The dashboard or container-engine API did not become ready."
echo "Check the container engine socket and run './start-stackbox.sh' again."
read -r -p "Press Enter to close..."
exit 1
