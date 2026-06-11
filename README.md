# servicenow-mcp

An [MCP](https://modelcontextprotocol.io) server that exposes ServiceNow ITSM, CMDB, and Knowledge Base to AI clients. Drop-in for Claude Desktop, Claude Code, Cursor, or any MCP-compatible client. Read-only by default; writes are off until you opt in.

## What it exposes

32 tools across 7 ServiceNow surfaces.

### CMDB
- `query_cmdb_ci` — filtered list of configuration items
- `get_cmdb_ci` — fetch a single CI by sys_id or name
- `get_ci_relationships` — upstream and downstream dependencies
- `search_cis_full_text` — global text search across CIs
- `list_business_services` — top-level business services
- `get_ci_outages` — outage history for a CI
- `get_ci_full_context` — CI + relationships + open incidents + open changes in a single call

### Incidents
- `list_incidents`, `get_incident` (read)
- `create_incident`, `update_incident`, `add_incident_comment`, `resolve_incident` (write, gated)

### Problems
- `list_problems`, `get_problem` (read)
- `create_problem` (write, gated)

### Changes
- `list_change_requests`, `get_change_request`, `list_change_tasks`, `get_task_affected_cis` (read)
- `create_change_request` (write, gated)

### Users and groups
- `get_user`, `find_users`, `get_user_group`, `find_assignment_groups`, `get_oncall_for_group`

### Knowledge base
- `search_kb`, `get_kb_article`, `list_knowledge_bases`

### Generic
- `query_table` — direct Table API query, restricted to an allowlist (CMDB, ITSM, KB, users and groups, event management by default)
- `get_record_by_sys_id`
- `list_event_mgmt_alerts`

## Design choices

- **Write-protected by default.** Set `SERVICENOW_MCP_ALLOW_WRITES=1` to enable create / update / resolve tools. Each write tool hardcodes the table it operates on, so even with writes on, the AI can only mutate `incident`, `problem`, and `change_request`.
- **Table allowlist on `query_table`.** Prevents the escape hatch from reading `sys_user_role`, `sys_security_acl`, and other privileged tables unless explicitly opted in.
- **Bearer auth on inbound.** When transport is `streamable-http`, every request to `/mcp` must carry `Authorization: Bearer $SERVICENOW_MCP_BEARER_TOKEN`. Constant-time compare. Required at boot — server refuses to start without it.
- **TLS via Caddy sidecar.** The MCP container is internal-only; a Caddy sidecar terminates TLS and reverse-proxies to it. Uses Caddy's internal CA by default (swap in real certs for production).
- **OAuth client credentials recommended.** Basic auth supported for local development only.
- **JSON response + stateless by default.** The server responds with plain `application/json` (not SSE) and treats every request as independent (no `mcp-session-id` bookkeeping), so any HTTP client — including ones that don't speak SSE or sit behind buffering load balancers / corporate proxies — can talk to it. Flip via env if you need streaming.
- **Two transports.** `streamable-http` (HTTP, default, Docker-friendly; POST to `/mcp` per the MCP Streamable HTTP spec) and `stdio` (subprocess, local development).
- **One transparent retry on transient errors.** Outbound calls to ServiceNow retry once on 5xx / 429 / network errors with a brief backoff — enough to ride out the occasional SNOW blip without burning latency on persistent failures.
- **Bounded outbound concurrency.** A semaphore caps in-flight calls to ServiceNow so a fan-out from the caller can't blow past SNOW's own rate limits.
- **Correlation IDs.** `X-Request-Id` is accepted from inbound (or minted), echoed on responses, forwarded to ServiceNow, and stamped on every log line for end-to-end tracing.
- **Liveness probe at `/healthz`.** Returns 200 if uvicorn is alive. Used by the Docker healthcheck.

## Quick start

### 1. Configure

```bash
cp .env.example .env
# edit .env: ServiceNow instance URL, OAuth client id/secret,
# and SERVICENOW_MCP_BEARER_TOKEN (e.g. `openssl rand -hex 32`)
```

In ServiceNow, create an OAuth Application Registry entry with grant type "Client Credentials" and copy the client id and secret.

### 2. Run with Docker

```bash
./run.sh up         # builds, starts MCP + Caddy; HTTPS on :8443/mcp
./run.sh test       # connectivity smoke test
./run.sh logs       # tail logs
./run.sh down       # stop
```

Two containers come up:
- **`servicenow-mcp`** — the MCP server, bound to the internal Docker network only.
- **`servicenow-mcp-caddy`** — the reverse proxy, publishing `$SERVICENOW_MCP_TLS_PORT` (default 8443) with TLS via Caddy's internal CA.

### 3. Connect from an MCP client

All callers must send `Authorization: Bearer $SERVICENOW_MCP_BEARER_TOKEN` on every request to `/mcp`. Requests without it get `401`.

While testing with Caddy's internal CA, clients must trust the Caddy root certificate (in `docker volume caddy_data`) or skip cert validation (`curl -k`). For production, replace `tls internal` in the `Caddyfile` with a real cert/key path.

**Claude Desktop** — add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "servicenow": {
      "type": "http",
      "url": "https://localhost:8443/mcp",
      "headers": { "Authorization": "Bearer YOUR_TOKEN_HERE" }
    }
  }
}
```

**Claude Code** — `claude mcp add --transport http -H "Authorization: Bearer YOUR_TOKEN_HERE" servicenow https://localhost:8443/mcp`

**Other MCP clients / direct curl** — POST to `/mcp` with the bearer header:

```bash
curl -k -X POST https://localhost:8443/mcp \
  -H 'Authorization: Bearer YOUR_TOKEN_HERE' \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  --data '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"probe","version":"0.0.0"}}}'
```

For local subprocess use, run the stdio transport via `python -m servicenow_mcp` with `SERVICENOW_MCP_TRANSPORT=stdio` (no bearer needed, no TLS sidecar needed).

## Port handling

There are two ports, both configurable in `.env`:

| Env var | Default | Used by |
|---|---|---|
| `SERVICENOW_MCP_PORT` | `8080` | the MCP container's uvicorn listener, the in-container `/healthz` healthcheck, the `expose:` in compose, the Caddy upstream target |
| `SERVICENOW_MCP_TLS_PORT` | `8443` | the published port on the host, mapped to container port 8443 where Caddy listens |

**Important**: The Caddy container always listens on port 8443 internally. The `SERVICENOW_MCP_TLS_PORT` variable controls which HOST port maps to that container port. For example:
- `SERVICENOW_MCP_TLS_PORT=8443` → host:8443 maps to container:8443
- `SERVICENOW_MCP_TLS_PORT=443` → host:443 maps to container:8443
- `SERVICENOW_MCP_TLS_PORT=9443` → host:9443 maps to container:8443

Both the internal MCP port and the external TLS port are fully configurable via `.env` — no code changes needed.

## Cloud deployment

See [ALIBABA_CLOUD_DEPLOYMENT.md](ALIBABA_CLOUD_DEPLOYMENT.md) for detailed instructions on deploying to Alibaba Cloud ECS and connecting to IBM systems, including:
- Security group configuration
- TLS certificate setup (self-signed, Let's Encrypt, or custom)
- IBM integration requirements
- Network architecture
- Troubleshooting guide

## Configuration reference

All config via environment variables (see `.env.example`).

| Variable | Required | Default | Notes |
|---|---|---|---|
| `SERVICENOW_INSTANCE_URL` | yes | | e.g. `https://dev12345.service-now.com` |
| `SERVICENOW_AUTH_MODE` | yes | `oauth` | `oauth` or `basic` |
| `SERVICENOW_CLIENT_ID` | oauth | | |
| `SERVICENOW_CLIENT_SECRET` | oauth | | |
| `SERVICENOW_USERNAME` | basic | | |
| `SERVICENOW_PASSWORD` | basic | | |
| `SERVICENOW_MCP_ALLOW_WRITES` | | `0` | `1` enables write tools |
| `SERVICENOW_MCP_DEFAULT_LIMIT` | | `25` | for list-style tools |
| `SERVICENOW_MCP_REQUEST_TIMEOUT` | | `30` | seconds, per outbound SNOW call |
| `SERVICENOW_MCP_TABLE_ALLOWLIST` | | built-in | csv, overrides default |
| `SERVICENOW_MCP_TRANSPORT` | | `streamable-http` | `streamable-http` or `stdio` |
| `SERVICENOW_MCP_HOST` | | `0.0.0.0` | streamable-http only |
| `SERVICENOW_MCP_PORT` | | `8080` | streamable-http; the internal container port |
| `SERVICENOW_MCP_PATH` | | `/mcp` | streamable-http only; URL path |
| `SERVICENOW_MCP_BEARER_TOKEN` | streamable-http | | shared secret; callers send `Authorization: Bearer <token>` |
| `SERVICENOW_MCP_JSON_RESPONSE` | | `true` | `true` -> plain JSON; `false` -> SSE framing |
| `SERVICENOW_MCP_STATELESS` | | `true` | `true` -> no session id required per request |
| `SERVICENOW_MCP_TLS_PORT` | | `8443` | external HTTPS port published by the Caddy sidecar on the host |
| `SERVICENOW_MCP_TLS_HOST` | | `localhost` | hostname for TLS certificate; set to your domain in production |
| `SERVICENOW_MCP_LOG_LEVEL` | | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |

## Local development without Docker

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env  # fill in
python -m servicenow_mcp.test_connection
python -m servicenow_mcp
pytest                 # run the test suite
```

## Project layout

```
src/servicenow_mcp/
├── __main__.py         # entry point: settings, middleware stack, /healthz, lifespan
├── server.py           # FastMCP wiring
├── client.py           # ServiceNow REST client (httpx, retry, concurrency cap, write allowlist)
├── config.py           # env-loaded Config dataclass
├── auth.py             # inbound bearer auth middleware
├── request_context.py  # X-Request-Id contextvar + middleware + log filter
├── test_connection.py  # ./run.sh test
└── tools/              # one module per ServiceNow surface
    ├── cmdb.py
    ├── incidents.py
    ├── problems.py
    ├── changes.py
    ├── users.py
    ├── knowledge.py
    └── generic.py      # query_table + event management

tests/                  # pytest suite (auth, config, client retry/allowlist, request id, tools)
Caddyfile               # TLS terminator + reverse proxy
```

## License

MIT — see `LICENSE`.
