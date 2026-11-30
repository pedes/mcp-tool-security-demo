# MCP Tool Security with MuleSoft Omni Gateway

**Your AI agent can call your APIs. Should it?**

A hands-on demo that puts an AI agent in front of a REST API through MCP and shows where each security decision belongs. An existing Orders API becomes MCP tools through the **MCP Bridge**, and **Omni Gateway** policies decide who may call which tool. Then a prompt injection hidden in an order tricks the agent into cancelling it, and one gateway policy stops the attack without touching the agent, the model or the API.

Created by **[Andres Cespedes Morales](https://github.com/pedes)**.

## What you will see

![How the demo works: a support user signs in with Keycloak, the agent app sends tool calls with the user's token to Omni Gateway, which validates the token, authorizes the tool call and translates it to HTTP for the Orders API on CloudHub. A reader's cancellation stops at the gateway, so the backend audit shows no reader cancellation attempts.](docs/images/demo-architecture.png)

The same flow as a diagram you can edit:

```mermaid
flowchart TB
  user(["Support user"]) -- "sign in with OAuth + PKCE" --> kc["Keycloak"]
  kc -- "access token with roles" --> agent["AI agent + local model"]
  agent -- "MCP tools/call with the user's token" --> p1
  subgraph gw["Omni Gateway"]
    p1["1 Who is calling?<br/>JWT Validation"] --> p2["2 May they call this tool?<br/>MCP Global Access + Cedar rules"] --> br["MCP Bridge<br/>MCP to REST"]
  end
  br -- "REST call with the gateway's service key" --> api["Orders API on CloudHub<br/>3 May this order change now?"]
```

| Question | Answered by | Where |
| --- | --- | --- |
| Who is calling? | JWT Validation | Omni Gateway |
| May this person call this tool? | MCP Global Access and Attribute-Based Access Control | Omni Gateway |
| May this order change now? | Business rules | Orders API |

The model answers none of them. In the demo it is fooled every time, and what changes the outcome is the gateway.

## Two exercises

1. **The proof**: six scripted steps with no AI involved. A reader is denied `cancel_order` at the gateway; a supervisor cancels once, a retry is idempotent, and a shipped order is refused by the backend.
2. **The prompt injection**: two orders carry a delivery note that tells the assistant to cancel them. Without tool authorization the agent cancels both, one of them as a user who must never cancel. With one policy, whose key rule is two lines of Cedar, the same attack is denied.

Step-by-step instructions: [docs/demo.md](docs/demo.md).

## Topology

Everything except the Orders API runs on one machine:

| Component | Runs in | Purpose |
| --- | --- | --- |
| Keycloak 26 | Docker, `localhost:8180` | Login, tokens with roles |
| Omni Gateway 1.15 | Docker, `localhost:8081/mcp`, Connected Mode | MCP Bridge and policies |
| Orders API | Mule 4 on CloudHub 2.0 | Four synthetic orders, business rules, audit log |
| Demo agent | Python + Ollama | A minimal agent with a local model |
| Bruno collection | Bruno desktop app | Every call by hand, optional |

Details: [docs/architecture.md](docs/architecture.md).

## Get started

You need Docker, Python 3.12, Java 17 with Maven, Terraform, Ollama and an Anypoint Platform organization (a trial works). Follow **[docs/setup.md](docs/setup.md)** to build the stack once. After that:

```bash
bash scripts/local_up.sh                # start Keycloak and the gateway
for role in reader supervisor; do       # sign in as support.reader, then support.supervisor
  python3 scripts/oauth_login.py --issuer http://localhost:8180/realms/mcp-security-demo \
    --resource http://localhost:8081/mcp --out .local/tokens/$role.jwt --force
done
python3 scripts/demo_proof.py --pause   # the six-step proof
```

Tokens last 15 minutes. Recreating the Keycloak container issues new signing keys, so sign in again afterwards.

## Documentation

| Guide | Contents |
| --- | --- |
| [docs/setup.md](docs/setup.md) | Build the demo in your own Anypoint organization |
| [docs/demo.md](docs/demo.md) | Run the proof and the three-act prompt injection exercise |
| [docs/architecture.md](docs/architecture.md) | Components, request flow, the policy chain, design choices |
| [docs/security-model.md](docs/security-model.md) | Roles, enforcement points, secrets, limits |
| [agent/README.md](agent/README.md) | The demo agent and model choice |
| [bruno/README.md](bruno/README.md) | Calling every part by hand from Bruno |

## Repository layout

```
agent/            Demo agent (Ollama + MCP)
api/              OpenAPI contract of the Orders API, the source of the MCP tools
apps/orders-api/  Mule 4 application and its Java business logic
bruno/            Bruno collection: every request, one at a time
docs/             Guides
identity/         Keycloak realm template
local/            Docker Compose for Keycloak and Omni Gateway
platform/         Gateway policies, tool bindings, Terraform for the MCP Bridge
scripts/          Setup, OAuth login, MCP client, proof, policy toggle, backend helpers
tests/            Java and Python unit tests
```

## Checks

```bash
bash scripts/test-java.sh
python3 -m unittest discover -s tests -p 'test_*.py' -v
mvn -B -ntp -DskipMunitTests -f apps/orders-api/pom.xml clean package
```

MUnit tests (`mvn -f apps/orders-api/pom.xml clean verify`) need access to MuleSoft's private Maven repository. CI runs them only when `RUN_MUNIT` is set and repository credentials are configured.

## Safety notes

- All data is synthetic. The injected notes target only this demo's own `cancel_order` tool.
- Secrets stay out of Git: Connected App credentials in `~/.mcp-demo/`, everything generated in the ignored `.local/` folder. Never commit tokens, keys or the gateway registration.
- `localhost` over HTTP is acceptable only because every component runs on the same machine.
