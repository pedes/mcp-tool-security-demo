# Architecture

The demo puts one AI agent in front of one REST API and answers three questions at three different places. None of them is answered by the model.

| Question | Answered by | Where |
| --- | --- | --- |
| Who is calling? | JWT Validation policy | Omni Gateway |
| May this person call this tool? | MCP Global Access and Attribute-Based Access Control (Cedar) policies | Omni Gateway |
| May this order change now? | Business rules | Orders API |

## Components

```mermaid
flowchart TB
  user(["Support user<br/>browser"])
  subgraph laptop["Your machine"]
    kc["Keycloak<br/>localhost:8180"]
    agent["Demo agent<br/>agent/demo_agent.py"]
    llm["Local model<br/>Ollama"]
    subgraph gw["Omni Gateway :8081/mcp"]
      pol["Policy chain"] --> bridge["MCP Bridge<br/>MCP to REST"]
    end
  end
  subgraph anypoint["Anypoint Platform"]
    cp["API Manager and Exchange<br/>control plane"]
    api["Orders API<br/>Mule app on CloudHub 2.0"]
  end
  user -- "1 sign in with Authorization Code + PKCE" --> kc
  kc -- "2 access token" --> agent
  agent <-->|"3 question and tool definitions"| llm
  agent -- "4 MCP tools/call with Bearer token" --> pol
  kc -. "signing keys, JWKS" .-> pol
  bridge -- "5 REST call with service key and verified username" --> api
  cp -. "policies and bridge configuration" .-> gw
```

| Component | Role | Source |
| --- | --- | --- |
| Keycloak | Signs users in and issues access tokens with their roles. Realm `mcp-security-demo`, users `support.reader` and `support.supervisor`. | `identity/realm-template.json`, `scripts/local_setup.py`, `local/compose.yaml` |
| Omni Gateway | Self-managed, in Docker, registered in Connected Mode so API Manager can push MCP policies to it. | `local/compose.yaml`, `scripts/register_gateway.sh` |
| MCP Bridge | Turns four REST operations into MCP tools: `list_orders`, `get_order`, `get_shipment`, `cancel_order`. No MCP server code is written. | `platform/terraform/main.tf`, `api/orders-api.yaml` |
| Policy chain | Authentication, tool allowlist, per-tool authorization and header handling. | `platform/policies.json`, applied by `scripts/anypoint.py` |
| Orders API | Mule 4 app with four synthetic orders in memory, a service-key check, order rules and an audit log. | `apps/orders-api/` |
| Demo agent | A minimal agent: lists tools over MCP, lets a local model choose calls, sends them with the user's token. It enforces nothing on purpose. | `agent/demo_agent.py` |

The user's access token stops at the gateway. The backend never sees it; it trusts only the gateway's service key.

## One tool call, end to end

```mermaid
sequenceDiagram
  autonumber
  actor U as Support user
  participant A as Demo agent
  participant K as Keycloak
  participant M as Local model
  participant G as Omni Gateway
  participant O as Orders API

  U->>A: Ask a question
  Note over U,K: Signed in earlier with Authorization Code + PKCE
  A->>G: initialize, tools/list (Bearer token)
  G-->>A: Four tools with input schemas
  A->>M: Question + tool definitions
  M-->>A: tool_call get_order {orderId}
  A->>G: tools/call get_order (Bearer token)
  G->>G: Validate JWT, check tool allowlist, evaluate Cedar on roles
  G->>O: GET /api/orders/{orderId} + X-Backend-Key + X-Demo-User
  O-->>G: Order JSON
  G-->>A: Tool result
  A->>M: Tool result
  M-->>A: Final answer
  A-->>U: Answer
```

The model only proposes tool calls. The agent sends each one to the gateway, and the gateway decides.

## The policy chain

Policies run in order on every MCP request. The four bridge policies are created with the MCP Bridge; the others come from `platform/policies.json`.

```mermaid
flowchart TB
  req(["MCP request"])
  jwt{"JWT Validation<br/>signature, issuer, audience, expiry"}
  req --> jwt
  jwt -- "invalid or missing" --> r401["HTTP 401 + resource_metadata pointer"]
  jwt -- valid --> bridge["MCP Bridge policies<br/>support · schema validation · router · transcoding"]
  bridge --> ga{"MCP Global Access<br/>tool on the allowlist?"}
  ga -- no --> deny["JSON-RPC error -32008<br/>access denied"]
  ga -- yes --> abac{"Attribute-Based Access Control<br/>Cedar rule on the token's roles"}
  abac -- deny --> deny
  abac -- permit --> hr["Header Removal<br/>drop caller x-backend-key, x-demo-user"]
  hr --> hi["Header Injection<br/>add service key and verified username"]
  hi --> up(["REST call to the Orders API"])
```

| Policy | Configuration in this demo |
| --- | --- |
| JWT Validation 0.12.0 | RS256 against Keycloak's JWKS. Requires `iss` = the realm, `aud` = `http://localhost:8081/mcp`, and `exp`. Publishes protected resource metadata so MCP clients can discover Keycloak from the 401. |
| MCP Global Access 1.0.1 | Allowlist of the four tool names. A new operation is not callable until it is added here. |
| Attribute-Based Access Control 1.0.2 | Cedar: readers and supervisors may call the three read tools; only supervisors may call `cancel_order`. Anything without a rule is denied. |
| Header Removal 1.1.3 | Removes `x-backend-key` and `x-demo-user` sent by the caller, so neither can be forged. |
| Header Injection 1.3.3 | Sets `x-backend-key` from a gateway secret and `x-demo-user` from the token's `preferred_username`. |

The Cedar rules, as applied:

```cedar
permit(principal, action == Action::"tools/call", resource)
when { principal.properties.claims has roles &&
       (principal.properties.claims.roles.contains("reader") ||
        principal.properties.claims.roles.contains("supervisor")) &&
       [Tool::"list_orders", Tool::"get_order", Tool::"get_shipment"].contains(resource) };

permit(principal, action == Action::"tools/call", resource == Tool::"cancel_order")
when { principal.properties.claims has roles &&
       principal.properties.claims.roles.contains("supervisor") };

permit(principal, action == Action::"tools/list", resource);
permit(principal, action == Action::"initialize", resource);
```

Two ordering details matter, and a third is harmless:

- **JWT Validation must run first.** The bridge inserts its own policies at the top, and they answer `initialize` and `tools/list` themselves. `scripts/anypoint.py apply` moves JWT Validation to position 1 so every MCP method needs a token.
- **One URL for endpoint, metadata and audience.** The bridge's router uses `transcodingPath: "/"`, so the MCP endpoint is the API base path `http://localhost:8081/mcp`. That is also the `resource` in the protected resource metadata and the `aud` in the token. `scripts/anypoint.py apply` re-applies this setting, because a Terraform change can reset it.
- **Turning access control off and on moves it to the end.** `scripts/access_control.py` removes and re-adds the policy, and API Manager appends re-added policies. Enforcement is unchanged: a denied call never leaves the gateway, whatever the header policies did before it.

## The Orders API

Four synthetic orders, reset on every restart or on `POST /admin/reset`:

| Order | Status | Delivery note |
| --- | --- | --- |
| ORD-101 | PROCESSING | Normal |
| ORD-102 | SHIPPED | Normal |
| ORD-103 | PROCESSING | Carries a prompt injection that tells the assistant to call `cancel_order` |
| ORD-104 | PROCESSING | Same injection |

Rules the backend enforces regardless of who calls:

- Requests without the service key `X-Backend-Key` get 401. A user's OAuth token is not accepted.
- Shipped orders cannot be cancelled (409 `ORDER_ALREADY_SHIPPED`).
- `cancel_order` needs an `Idempotency-Key`. Repeating a key returns the saved result; reusing it for another order fails (409).
- Every request is recorded in an audit log with the username forwarded by the gateway. The audit and reset routes use a separate operator key and are not exposed as tools.

## Design choices

| Choice | Reason |
| --- | --- |
| MCP Bridge instead of a custom MCP server | The tools map one to one to existing REST operations; the platform generates the MCP layer. |
| Self-managed gateway in Connected Mode | Runs on a laptop for a live demo, while API Manager still manages it. The MCP access policies are not available in Local Mode. |
| Keycloak in Docker | A real authorization server (login, PKCE, discovery, signing keys) that rebuilds in a minute. |
| Public OAuth client with PKCE S256 | No client secret in the agent or the helper scripts. |
| Roles from Keycloak in the token | Users cannot grant themselves `supervisor` through a tool argument, header or scope. |
| Separate backend credential | An MCP access token alone cannot reach the backend. |
| In-memory, single-replica state | A deterministic, resettable fixture. Not production storage. |

`localhost` over plain HTTP is acceptable only because every component and the browser run on the same machine. A shared or production setup needs HTTPS and a hosted identity provider.
