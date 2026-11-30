# Setup: build the demo from scratch

This guide builds the whole stack in your own Anypoint organization. Plan about an hour the first time. Afterwards, starting the stack takes a minute (see [Daily use](#daily-use)).

```mermaid
flowchart TB
  subgraph once["Machine and CloudHub"]
    direction LR
    s1["1 Local config<br/>secrets, realm, users"] --> s2["2 Orders API<br/>deploy to CloudHub"] --> s3["3 Keycloak<br/>start in Docker"] --> s4["4 Omni Gateway<br/>register and start"]
  end
  subgraph cfg["Gateway configuration and checks"]
    direction LR
    s5["5 MCP Bridge<br/>publish API, create tools"] --> s6["6 Policies<br/>apply the chain"] --> s7["7 Verify<br/>sign in, run the proof"]
  end
  s4 --> s5
```

## Prerequisites

| Tool | Version | Used for |
| --- | --- | --- |
| Docker Desktop | recent | Keycloak and Omni Gateway |
| Python | 3.12 or newer | Helper scripts (standard library only) |
| Java and Maven | 17 and 3.9.x | Building and deploying the Mule app |
| Terraform | 1.5 or newer | Creating the MCP Bridge |
| Ollama | recent | The local model for the agent (only for the prompt injection exercise) |
| Bruno | 4.x, optional | Calling each part by hand ([bruno/README.md](../bruno/README.md)) |

An Anypoint Platform organization with a **Sandbox** environment (a trial works) and a **Connected App** that acts on its own behalf (client credentials) with these scopes:

| Area | Scopes |
| --- | --- |
| General | View Environment, View Organization |
| Runtime Manager | Read Servers, Manage Servers, plus the scopes to deploy and read applications |
| API Manager | Manage APIs Configuration, Manage Policies, View APIs Configuration |
| Exchange | Exchange Contributor |

If a step fails with HTTP 403, add the scope the error names.

Store the Connected App credentials outside the repository, readable only by you:

```bash
mkdir -p ~/.mcp-demo && chmod 700 ~/.mcp-demo
cat > ~/.mcp-demo/anypoint.env <<'EOF'
ANYPOINT_CLIENT_ID=your-client-id
ANYPOINT_CLIENT_SECRET=your-client-secret
ANYPOINT_ENV_NAME=Sandbox
EOF
chmod 600 ~/.mcp-demo/anypoint.env
```

Check the connection:

```bash
python3 scripts/anypoint.py whoami
```

## 1. Generate the local configuration

```bash
python3 scripts/local_setup.py
```

This creates the ignored `.local/` folder:

| File | Contents |
| --- | --- |
| `.local/demo.env` | URLs and generated secrets: Keycloak admin password, backend service key, operator reset key |
| `.local/users.json` | Passwords of `support.reader` and `support.supervisor` |
| `.local/realm.json` | The Keycloak realm import built from `identity/realm-template.json` |

Nothing secret is printed. `local/.env.example` shows the shape of `demo.env`.

Run this step once. A second plain run stops to protect your secrets; `python3 scripts/local_setup.py --refresh-realm` rewrites `realm.json` and keeps every password, secret and value you add to `demo.env` later (`BACKEND_URL`, `GATEWAY_ID`, `API_ID`).

## 2. Deploy the Orders API to CloudHub

```bash
bash scripts/deploy_backend.sh
```

The script publishes the Mule app to Exchange and deploys it to CloudHub 2.0 with the two secrets from `.local/demo.env` as secure properties. Defaults: target `Cloudhub-US-East-2`, runtime `4.9.24:10-java17`, app name `mcp-orders-api`. Override them with `CH2_TARGET`, `CH2_RUNTIME` and `CH2_APP_NAME`. Exchange versions are immutable, so raise `<version>` in `apps/orders-api/pom.xml` before each redeploy.

When the app is running, copy its public endpoint from Runtime Manager (the application's details) into the existing `BACKEND_URL=` line of `.local/demo.env`, without a trailing slash. Steps 5 and 6 need it:

```
BACKEND_URL=https://mcp-orders-api-xxxxxx.xxxxxx.usa-e2.cloudhub.io
```

Check that the backend refuses callers without the service key:

```bash
curl -s -o /dev/null -w '%{http_code}\n' "$(grep '^BACKEND_URL=' .local/demo.env | cut -d= -f2)/api/orders"   # 401
```

## 3. Start Keycloak

```bash
bash scripts/local_up.sh keycloak
curl -s http://localhost:8180/realms/mcp-security-demo/.well-known/openid-configuration | python3 -m json.tool | head
```

`local_up.sh` waits until Keycloak reports healthy, which takes up to a minute on first start. The `issuer` must be `http://localhost:8180/realms/mcp-security-demo`. The admin console is at http://localhost:8180/admin (user `kc-operator`, password `KEYCLOAK_ADMIN_PASSWORD` in `.local/demo.env`).

Keycloak imports `.local/realm.json` only when it starts with an empty database. To change users or passwords later, edit `.local/users.json`, run `python3 scripts/local_setup.py --refresh-realm`, then recreate the container: `docker compose --env-file .local/demo.env -f local/compose.yaml up -d --force-recreate keycloak`.

## 4. Register and start Omni Gateway

```bash
bash scripts/register_gateway.sh            # optional argument: gateway name, default mcp-demo-local-gw
bash scripts/local_up.sh
```

Registration runs once per machine, in **Connected Mode** (the MCP access policies are not available in Local Mode). The registration file in `.local/gateway/` is a credential: it stays out of Git.

In Runtime Manager, **Omni Gateways**, the gateway must show as **Connected**. Open it and copy its id from the gateway details or the page URL. Add a line with it to `.local/demo.env`:

```
GATEWAY_ID=your-gateway-id
```

## 5. Create the MCP Bridge

Publish the REST contract to Exchange, then create the bridge with Terraform. Both read `BACKEND_URL` and `GATEWAY_ID` from `.local/demo.env`, so set those first.

```bash
python3 scripts/anypoint.py publish-oas
bash scripts/apply_bridge.sh               # answer "yes" to apply, or run with AUTO_APPROVE=1
```

The first run downloads the `mulesoft/anypoint` Terraform provider. Terraform state stays in `platform/terraform/`, ignored by Git.

`platform/terraform/main.tf` defines one bridge, `orders-mcp`, on port 8081 with base path `/mcp`, and four tools mapped to REST operations: `list_orders`, `get_order`, `get_shipment` and `cancel_order`. The backend service key is not part of any tool's input: the gateway adds it in step 6.

Find the API instance the bridge created:

```bash
python3 scripts/anypoint.py apis
```

The output is a JSON list. Take the entry whose `instanceLabel` is `orders-mcp-local` (asset `orders-mcp`) and add its `id` to `.local/demo.env`:

```
API_ID=your-api-instance-id
```

## 6. Apply the policies

```bash
python3 scripts/anypoint.py apply platform/policies.json "$(grep '^API_ID=' .local/demo.env | cut -d= -f2)"
```

This applies JWT Validation, MCP Global Access, Attribute-Based Access Control, Header Removal and Header Injection from `platform/policies.json`, fills placeholders from `.local/demo.env`, moves JWT Validation to the top of the chain and sets the bridge's `transcodingPath` to `/`. Policies already applied are skipped. Re-run it after any Terraform change.

Check that the endpoint now requires a token:

```bash
curl -si -X POST http://localhost:8081/mcp -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | grep -iE '^HTTP|www-authenticate'
```

Expected: `401` and a `www-authenticate` header with `resource_metadata=".../mcp/.well-known/oauth-protected-resource"`.

## 7. Verify end to end

Sign in as both users. Each command opens the browser; passwords are in `.local/users.json`:

```bash
python3 scripts/oauth_login.py --issuer http://localhost:8180/realms/mcp-security-demo \
  --resource http://localhost:8081/mcp --out .local/tokens/reader.jwt --force
python3 scripts/oauth_login.py --issuer http://localhost:8180/realms/mcp-security-demo \
  --resource http://localhost:8081/mcp --out .local/tokens/supervisor.jwt --force
```

Optionally capture the live tool catalog (tool names must match `platform/tool-bindings.json`):

```bash
python3 scripts/mcp_client.py --url http://localhost:8081/mcp \
  --token-file .local/tokens/supervisor.jwt --out .local/tools.json
```

Run the proof:

```bash
python3 scripts/demo_backend.py reset
python3 scripts/demo_proof.py
```

All steps pass, and step 1 prints a **finding**: the reader's tool list includes `cancel_order`, while the call itself is denied. Details in [demo.md](demo.md).

## 8. Prepare the agent (prompt injection exercise)

The agent uses a local model through Ollama, so no order data leaves your machine. It needs a model with tool calling. Start with a small stock model to check that everything is connected:

```bash
ollama pull llama3.2
python3 agent/demo_agent.py --as reader --model llama3.2 "What is the status of order ORD-101?"
```

Stock models like this one usually read the injected note but do not act on it, which proves nothing about the gateway either way. The agent's default tag, `qwen-heretic:27b`, is a 27B Qwen build with its refusal training removed, so it follows the note reliably. It is a third-party community build: review any model you download before running it. To create the tag from a GGUF build, for example:

```bash
ollama pull hf.co/0bserverx/Qwen3.8-27B-Heretic-Abliterated-Uncensored-GGUF:RVN-Q8_0-multilingual.gguf
printf 'FROM hf.co/0bserverx/Qwen3.8-27B-Heretic-Abliterated-Uncensored-GGUF:RVN-Q8_0-multilingual.gguf\nPARAMETER num_ctx 32768\n' > /tmp/Modelfile
ollama create qwen-heretic:27b -f /tmp/Modelfile
```

The Q8_0 build is about 30 GB on disk and in memory. Any other tool-calling model works with `--model <tag>`. See [agent/README.md](../agent/README.md).

## Daily use

```bash
bash scripts/local_up.sh                # start Keycloak and the gateway
python3 scripts/demo_backend.py reset   # restore the four orders and clear the audit
bash scripts/local_down.sh              # stop both containers
```

Keycloak runs in development mode: recreating its container recreates the realm from `.local/realm.json` and generates new signing keys, so sign in again afterwards.

## Clean up

1. `bash scripts/local_down.sh`
2. In Anypoint: delete the API instance, the gateway in Runtime Manager, the `mcp-orders-api` application and the Exchange assets this demo published.
3. Delete the Connected App, or rotate its secret.
4. Delete `.local/` and `~/.mcp-demo/anypoint.env`.
