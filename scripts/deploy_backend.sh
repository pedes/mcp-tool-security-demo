#!/usr/bin/env bash
# Publish the Orders app to Exchange and deploy it to CloudHub 2.0 in the Connected App's org.
# Secrets come from ~/.mcp-demo/anypoint.env and .local/demo.env and are passed only as environment variables.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
set -a
. "${ANYPOINT_ENV_FILE:-$HOME/.mcp-demo/anypoint.env}"
. "$root/.local/demo.env"
set +a
export ANYPOINT_ENV_NAME="${ANYPOINT_ENV_NAME:-Sandbox}"
export ANYPOINT_ORG_ID="${ANYPOINT_ORG_ID:-$(python3 "$root/scripts/anypoint.py" whoami | python3 -c 'import json,sys;print(json.load(sys.stdin)["organizationId"])')}"
export CH2_TARGET="${CH2_TARGET:-Cloudhub-US-East-2}"
export CH2_RUNTIME="${CH2_RUNTIME:-4.9.24:10-java17}"
export CH2_APP_NAME="${CH2_APP_NAME:-mcp-orders-api}"
# Exchange versions are immutable: bump <version> in pom.xml for every redeploy.
app_version="$(sed -n 's|.*<artifactId>mcp-security-orders-api</artifactId><version>\([^<]*\)</version>.*|\1|p' "$root/apps/orders-api/pom.xml" | head -1)"
settings="$(mktemp)"; trap 'rm -f "$settings"' EXIT
# Connected App authentication for Exchange publishing, written to a temporary file only.
cat > "$settings" <<XML
<settings><servers><server><id>anypoint-exchange-v3</id><username>~~~Client~~~</username><password>${ANYPOINT_CLIENT_ID}~?~${ANYPOINT_CLIENT_SECRET}</password></server></servers></settings>
XML
# Exchange requires the Maven groupId to be the organization id; use a temporary copy of the pom.
deploy_pom="$root/apps/orders-api/pom.deploy.xml"; trap 'rm -f "$settings" "$deploy_pom"' EXIT
sed "s|<groupId>com.andrespedes.demo</groupId>|<groupId>$ANYPOINT_ORG_ID</groupId>|" "$root/apps/orders-api/pom.xml" > "$deploy_pom"
# Two passes: in one run the mule deploy goal fires before maven-deploy-plugin uploads to Exchange.
mvn -B -ntp -s "$settings" -DskipMunitTests -P cloudhub2 -f "$deploy_pom" clean deploy
mvn -B -ntp -s "$settings" -DskipMunitTests -P cloudhub2 -f "$deploy_pom" mule:deploy -DmuleDeploy \
  -Dmule.artifact="$root/apps/orders-api/target/mcp-security-orders-api-$app_version-mule-application.jar"
echo "Deployed $CH2_APP_NAME to $CH2_TARGET. Set BACKEND_URL in .local/demo.env to its public endpoint."
