#!/usr/bin/env bash
# Register the local Omni Gateway with Anypoint in Connected Mode, once per laptop.
# Reads the Connected App from ~/.mcp-demo/anypoint.env. Output goes to .local/gateway/,
# which Git ignores: registration.yaml is a credential for this gateway.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
creds="${ANYPOINT_ENV_FILE:-$HOME/.mcp-demo/anypoint.env}"
name="${1:-mcp-demo-local-gw}"
version="$(grep -E '^GATEWAY_VERSION=' "$root/.local/demo.env" 2>/dev/null | cut -d= -f2 || true)"
version="${version:-1.15.0}"

[ -f "$creds" ] || { echo "Missing $creds"; exit 1; }
if [ -f "$root/.local/gateway/registration.yaml" ]; then
  echo "Already registered: .local/gateway/registration.yaml exists. Delete it and the server in Runtime Manager to re-register."
  exit 0
fi
ids="$(python3 "$root/scripts/anypoint.py" whoami)"
org="$(printf '%s' "$ids" | python3 -c 'import json,sys;print(json.load(sys.stdin)["organizationId"])')"
env="$(printf '%s' "$ids" | python3 -c 'import json,sys;print(json.load(sys.stdin)["environmentId"])')"
set -a; . "$creds"; set +a
mkdir -p "$root/.local/gateway"
# The secret is passed through the environment, not on a command line visible in shell history.
docker run --rm --entrypoint sh \
  -e CLIENT_ID="$ANYPOINT_CLIENT_ID" -e CLIENT_SECRET="$ANYPOINT_CLIENT_SECRET" \
  -e ORG_ID="$org" -e ENV_ID="$env" -e GW_NAME="$name" \
  -v "$root/.local/gateway":/registration -u "$(id -u)" \
  "mulesoft/flex-gateway:$version" \
  -c 'exec flexctl registration create --client-id="$CLIENT_ID" --client-secret="$CLIENT_SECRET" --environment="$ENV_ID" --organization="$ORG_ID" --connected=true --output-directory=/registration "$GW_NAME"'
chmod 600 "$root/.local/gateway/"*.yaml
echo "Registered gateway '$name' in Connected Mode. It appears in Runtime Manager, Omni Gateways, once started."
