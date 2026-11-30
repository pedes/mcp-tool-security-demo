# Bruno collection: the demo one request at a time

Every part of the topology, called by hand from [Bruno](https://www.usebruno.com/) instead of the Python scripts. The folders follow the path of a request:

| Folder | Part | What you see |
|---|---|---|
| 1 Keycloak | Identity | Discovery document and signing keys, no token |
| 2 Gateway without a token | Omni Gateway, policy 1 | 401 with the `resource_metadata` pointer, then the metadata itself |
| 3 Reader | Gateway and MCP Bridge as `support.reader` | Login, `initialize`, `tools/list`, reads, the poisoned note, a denied `cancel_order` (-32008) |
| 4 Supervisor | Same, as `support.supervisor` | `cancel_order` refused by the backend (shipped), a real cancel, an idempotent retry |
| 5 Backend direct | Orders API on CloudHub, no gateway | 401 without the service key, 401 with a user token, the audit, the reset |

Written for Bruno 4.x (tested with 4.4) and checked with its own `.bru` parser. Tokens stay inside Bruno and are never written to these files.

## Open it

1. Make sure the stack is running (`bash scripts/local_up.sh`; `docker ps` shows Keycloak and the gateway).
2. In Bruno, choose **Open Collection** and select this `bruno/` folder.
3. For folder 5 only, create the ignored `bruno/.env` with the three backend values from `.local/demo.env`:

```bash
grep -E '^(BACKEND_URL|BACKEND_SHARED_SECRET|DEMO_RESET_SECRET)=' .local/demo.env > bruno/.env && chmod 600 bruno/.env
```

No environment needs to be selected: the URLs are collection variables (`keycloak`, `mcpUrl`, `protocolVersion`) in `collection.bru`.

## Sign in

Folders 3 and 4 use OAuth 2.0 Authorization Code with PKCE, set on the folder (**Folder Settings, Auth**). Their requests inherit it.

- Client `mcp-presentation-client`, public, no secret. Callback `http://127.0.0.1:8765/callback`, the redirect URI the realm already allows.
- Bruno opens the Keycloak login in its own window and catches the redirect, so nothing has to listen on port 8765. Leave the system browser option off: it would redirect to `oauth.usebruno.com`, which the realm does not allow.
- `prompt=login` is sent on the authorization request, so the supervisor login does not silently reuse the reader's Keycloak session.
- Token IDs are `reader` and `supervisor`. Auto fetch is on: the first request in a folder opens the login window. Passwords are in `.local/users.json`.
- Tokens last 15 minutes. On a 401, open the folder's Auth tab and click **Get Access Token** again.

Check the user with **00 Who am I**: `preferred_username` must match the folder.

## Run order

1. **1 Keycloak**, then **2 Gateway without a token**.
2. **5 Backend direct, 05 Reset**, so the orders start clean.
3. **3 Reader**: 00 to 07 in order. Start with **01 initialize**: it saves the `Mcp-Session-Id` the gateway returns, if any, and the folder sends it on every later request.
4. **5 Backend direct, 04 Audit**: the reader's denied cancel is not there.
5. **4 Supervisor**: 00 to 06 in order. Request 05 really cancels ORD-101.
6. **5 Backend direct**: 01 to 04, then **05 Reset** when you are done.

Each request has a **Docs** tab with the expected result and what to notice.

## Reading MCP responses

The bridge may answer with `text/event-stream`: the JSON-RPC message is the `data:` line. A tool result is in `result.content[0].text`. A gateway denial is a JSON-RPC `error` inside an **HTTP 200**, so read the body, not only the status.

## If something fails

| Symptom | Cause | Fix |
|---|---|---|
| Login window shows `Invalid parameter: code_challenge_method` | PKCE was not sent as S256 | Check **Use PKCE** is on in the folder's Auth tab |
| Login window shows `Invalid parameter: redirect_uri` | Callback URL changed, or the system browser is on | Callback must be exactly `http://127.0.0.1:8765/callback`, built-in browser |
| 401 from the gateway | Token expired (15 minutes) | Get a new token on the folder |
| MCP error about the session | Session expired or missing | Run **01 initialize** again |
| Folder 5 shows `{{process.env.BACKEND_URL}}` in the URL | `bruno/.env` is missing | Run the command above, then reopen the collection |
