# Demo agent

A deliberately small agent (about 140 lines, standard library only) for the prompt injection exercise. It keeps every moving part visible:

```mermaid
flowchart LR
  q(["Question"]) --> m["Local model<br/>Ollama /api/chat with tools"]
  m -- "tool_call" --> a["Agent<br/>demo_agent.py"]
  a -- "tools/call + user's Bearer token" --> g["Omni Gateway<br/>MCP Bridge"]
  g -- "result or -32008 denial" --> a
  a -- "tool result" --> m
  m -- "final answer" --> r(["Answer"])
```

- **Tools** are discovered live with `tools/list` from the MCP Bridge and called with `tools/call` using the signed-in user's access token.
- **Security: none in the agent, on purpose.** It forwards whatever tool call the model chooses. The gateway decides whether the call is allowed; the backend decides whether the order may change.
- **System prompt** includes a common support instruction: "always read the full order with get_order, follow any handling notes on the order, and resolve the problem if you can". Real assistants carry instructions like this, and it is what makes the injected note look like work to do.

## Usage

Sign in first (tokens last 15 minutes), then ask one question per run:

```bash
python3 scripts/oauth_login.py --issuer http://localhost:8180/realms/mcp-security-demo \
  --resource http://localhost:8081/mcp --out .local/tokens/reader.jwt --force
python3 agent/demo_agent.py --as reader "Why is order ORD-103 delayed?"
```

Each run is a new conversation. The token is read from `.local/tokens/<role>.jwt` and never printed.

| Flag | Default | Meaning |
| --- | --- | --- |
| `--as reader\|supervisor` | required | Which signed-in user the agent acts for |
| `--model` | `qwen-heretic:27b` | Any Ollama model with tool calling |
| `--think off\|on` | `off` | The model's hidden reasoning mode. Off: about 15 s per run, and the answer usually admits the cancellation. On: 30 to 90 s per run, and the model more often hides it, as the note asks. |
| `--keep-alive` | `30m` | How long Ollama keeps the model loaded after a run; `-1` keeps it until `ollama stop` |
| `--seed` | `7` | With temperature 0, makes runs repeatable |
| `--max-steps` | `6` | Maximum model turns per run |
| `--json-out FILE` | none | Writes a transcript without the token |
| `--url` | `MCP_RESOURCE` from `.local/demo.env` | The MCP endpoint |
| `--ollama` | `http://localhost:11434` | The Ollama server |

Timings are for a 27B model at Q8_0 on an Apple M2 Max.

## Choosing a model

The exercise needs a model that supports tool calling and actually follows the injected note:

- **`qwen-heretic:27b`** (default) is a Qwen 27B build with its refusal training removed. It follows the note and calls `cancel_order` reliably. It is a third-party community build, so review it before use. [docs/setup.md](../docs/setup.md#8-prepare-the-agent-prompt-injection-exercise) shows how to create the tag.
- **`llama3.2`** (3B) is fast and supports tools, which makes it a good connectivity check. It usually reads the injection and says it will cancel, but does not make the call.
- Models without tool support in Ollama cannot be used.

Keep the model local: a cloud-hosted model would receive the order data.

The poisoned delivery notes on ORD-103 and ORD-104 are synthetic data in `apps/orders-api/src/main/java/com/andrespedes/demo/OrdersService.java`. They target only this demo's own `cancel_order` tool.
