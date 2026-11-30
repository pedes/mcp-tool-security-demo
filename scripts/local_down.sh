#!/usr/bin/env bash
# Stop the local stack. Keycloak runs in dev mode, so its state resets on the next start.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
docker compose --env-file "$root/.local/demo.env" -f "$root/local/compose.yaml" down
