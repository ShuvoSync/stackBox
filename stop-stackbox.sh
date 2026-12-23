#!/usr/bin/env bash
set -e

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"

ENGINE="${CONTAINER_ENGINE:-}"
if [[ -z "$ENGINE" && -f .stackbox-engine ]]; then
  IFS= read -r ENGINE < .stackbox-engine
fi
if [[ -z "$ENGINE" ]]; then
  if command -v docker >/dev/null 2>&1; then
    ENGINE=docker
  elif command -v podman >/dev/null 2>&1; then
    ENGINE=podman
  else
    echo "No supported container engine was found."
    exit 1
  fi
fi

if ! command -v "$ENGINE" >/dev/null 2>&1; then
  echo "Container engine '$ENGINE' is not installed or is not on PATH."
  exit 1
fi

if "$ENGINE" compose version >/dev/null 2>&1; then
  "$ENGINE" compose down
elif command -v "$ENGINE-compose" >/dev/null 2>&1; then
  "$ENGINE-compose" down
else
  echo "A Compose implementation for '$ENGINE' is required to stop stackBox."
  exit 1
fi

echo "stackBox stopped."
