#!/usr/bin/env bash
# Start Keycloak and the local Omni Gateway with the private values from .local/demo.env.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "$root/.local/demo.env" ] || { echo "Run: python3 scripts/local_setup.py"; exit 1; }
services="${*:-keycloak gateway}"
if [[ "$services" == *gateway* ]] && [ ! -f "$root/.local/gateway/registration.yaml" ]; then
  echo "Gateway not registered yet. Run: bash scripts/register_gateway.sh"; exit 1
fi
docker compose --env-file "$root/.local/demo.env" -f "$root/local/compose.yaml" up -d --wait $services
docker compose --env-file "$root/.local/demo.env" -f "$root/local/compose.yaml" ps
