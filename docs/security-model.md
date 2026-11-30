# Security model

## Identities and roles

Keycloak authenticates two synthetic users with Authorization Code and PKCE (S256). Roles come from realm role assignments and are written to the access token as a `roles` array. No scope, tool argument or HTTP header can add a role.

| User | Roles | May call |
| --- | --- | --- |
| `support.reader` | `reader` | `list_orders`, `get_order`, `get_shipment` |
| `support.supervisor` | `reader`, `supervisor` | The read tools and `cancel_order` |
| Anyone else | none | Nothing |

The OAuth client `mcp-presentation-client` is public: no client secret, one exact redirect URI (`http://127.0.0.1:8765/callback`), PKCE S256 required. Password, implicit and anonymous-registration flows are disabled. Access tokens last 15 minutes and are issued for one audience, the MCP endpoint `http://localhost:8081/mcp`. An ID token is not an MCP access token.

## Where each decision is enforced

```mermaid
flowchart LR
  t["Token from Keycloak<br/>iss · aud · exp · roles"] --> a
  subgraph gateway["Omni Gateway"]
    a["Authentication<br/>JWT Validation"] --> b["Tool allowlist<br/>MCP Global Access"] --> c["Per-tool authorization<br/>Cedar on roles"]
  end
  c --> d
  subgraph backend["Orders API"]
    d["Service key check"] --> e["Business rules<br/>not shipped · idempotency"]
  end
```

- **Authentication.** JWT Validation checks signature, issuer, audience and expiry before any claim is used. It runs before the bridge's own policies, so even `initialize` and `tools/list` need a token.
- **Tool authorization.** MCP Global Access allowlists the tools; Attribute-Based Access Control evaluates Cedar rules against the verified claims for each `tools/call`. A denial is a JSON-RPC error `-32008` inside an HTTP 200, and the call never reaches the backend.
- **Discovery is not authorization.** `tools/list` returns all four tools to both users; only the call is enforced. Hiding a tool from a catalog is not a control.
- **Backend authentication.** The Orders API accepts only the gateway's service key (`X-Backend-Key`), compared in constant time and at least 32 characters. The gateway removes any caller-supplied value and injects the real one. A user's access token sent directly to the backend gets 401.
- **Business rules.** Shipped orders cannot be cancelled. `Idempotency-Key` is required; a repeated key returns the saved result, and a key reused for another order is rejected. Permission to call `cancel_order` never overrides order state.
- **Operator routes.** `/admin/reset` and `/admin/audit` use a separate operator key and are not part of the API contract, so the bridge never exposes them as tools.

## What the agent and model are trusted with

Nothing. The agent forwards whatever tool call the model proposes. The model reads untrusted text (order notes, carrier notes) and can be steered by it. Every decision that matters happens at the gateway or the backend, and the demo shows the model being fooled to make that point.

The backend records the username forwarded by the gateway (`X-Demo-User`) for the audit log only. It never grants access. It is trustworthy only because the gateway removes and replaces that header and only the gateway holds the service key.

## Secrets

| Secret | Where it lives |
| --- | --- |
| Connected App credentials | `~/.mcp-demo/anypoint.env`, outside the repository |
| Keycloak admin password, backend service key, operator key | `.local/demo.env`, ignored by Git |
| User passwords | `.local/users.json`, ignored by Git |
| Gateway registration | `.local/gateway/`, ignored by Git |
| Access tokens | `.local/tokens/`, owner-only, or inside Bruno |

Scripts never print secrets. Logs record correlation id, method, path, status and actor, never tokens or keys. Do not commit tokens, signing keys, passwords or the registration file.

## Limits of this demo

- Everything runs on `localhost` over plain HTTP. A shared or production setup needs HTTPS and a hosted identity provider.
- Orders live in memory in one replica and reset on restart. This is a deterministic fixture, not durable storage.
- The backend authenticates the gateway, not the end user. Per-customer ownership rules would need trusted identity propagation or token exchange.
- The supervisor can still be tricked into an allowed action. Least privilege limits who can be fooled; business rules and human confirmation for destructive actions limit the damage.

## Test coverage

| Layer | Tests |
| --- | --- |
| Business rules (Java) | `tests/java/OrdersServiceTest.java`, run by `bash scripts/test-java.sh` |
| OAuth helper, MCP parsing, HTTP safety | `tests/test_helpers.py` |
| Proof script logic against a fake gateway | `tests/test_demo_proof.py` |
| Mule wiring (MUnit) | `apps/orders-api/src/test/munit/`, needs MuleSoft private Maven access |
| Gateway enforcement | `scripts/demo_proof.py` against the running stack |

Unit tests cover helpers and business logic. Only the proof against a running gateway shows that the policies enforce anything.
