#!/usr/bin/env bash
# Create or update the MCP Bridge on the local gateway with Terraform. Secrets go only through TF_VAR_* variables.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
command -v terraform >/dev/null || { echo "Install Terraform first: brew install hashicorp/tap/terraform"; exit 1; }
set -a; . "${ANYPOINT_ENV_FILE:-$HOME/.mcp-demo/anypoint.env}"; . "$root/.local/demo.env"; set +a
ids="$(python3 "$root/scripts/anypoint.py" whoami)"
export TF_VAR_client_id="$ANYPOINT_CLIENT_ID" TF_VAR_client_secret="$ANYPOINT_CLIENT_SECRET"
export TF_VAR_organization_id="$(printf '%s' "$ids" | python3 -c 'import json,sys;print(json.load(sys.stdin)["organizationId"])')"
export TF_VAR_environment_id="$(printf '%s' "$ids" | python3 -c 'import json,sys;print(json.load(sys.stdin)["environmentId"])')"
export TF_VAR_gateway_id="${GATEWAY_ID:?Set GATEWAY_ID in .local/demo.env to the registered gateway id}"
export TF_VAR_backend_url="$BACKEND_URL"
cd "$root/platform/terraform"
terraform init -input=false
terraform apply -input=false ${AUTO_APPROVE:+-auto-approve}
