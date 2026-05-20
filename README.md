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

- **Write-protected by default.** Set `SERVICENOW_MCP_ALLOW_WRITES=1` to enable create / update / resolve tools. An AI client cannot accidentally mutate ServiceNow.
- **Table allowlist on `query_table`.** Prevents the escape hatch from reading `sys_user_role`, `sys_security_acl`, and other privileged tables unless explicitly opted in.
- **OAuth client credentials recommended.** Basic auth supported for local development only.
- **Two transports.** `sse` (HTTP, default, Docker-friendly) and `stdio` (subprocess, local development).
- **Built-in connection test.** Runs a real auth + Table API round-trip so you can verify config before exposing to an AI client.

## Quick start

### 1. Configure

```bash
cp .env.example .env
# edit .env with your ServiceNow instance URL + OAuth client id/secret
```

In ServiceNow, create an OAuth Application Registry entry with grant type "Client Credentials" and copy the client id and secret.

### 2. Run with Docker

```bash
./run.sh up         # builds, starts; SSE on :8080
./run.sh test       # connectivity smoke test
./run.sh logs       # tail logs
./run.sh down       # stop
```

### 3. Connect from an MCP client

**Claude Desktop** — add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "servicenow": {
      "url": "http://localhost:8080/sse"
    }
  }
}
```

**Claude Code** — `claude mcp add servicenow http://localhost:8080/sse`

**Other MCP clients** — point at the SSE endpoint `http://localhost:8080/sse`, or run the stdio transport via `python -m servicenow_mcp` with `SERVICENOW_MCP_TRANSPORT=stdio`.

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
| `SERVICENOW_MCP_REQUEST_TIMEOUT` | | `30` | seconds |
| `SERVICENOW_MCP_TABLE_ALLOWLIST` | | built-in | csv, overrides default |
| `SERVICENOW_MCP_TRANSPORT` | | `sse` | `sse` or `stdio` |
| `SERVICENOW_MCP_HOST` | | `0.0.0.0` | sse only |
| `SERVICENOW_MCP_PORT` | | `8080` | sse only |
| `SERVICENOW_MCP_LOG_LEVEL` | | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |

## Local development without Docker

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env  # fill in
python -m servicenow_mcp.test_connection
python -m servicenow_mcp
```

## Project layout

```
src/servicenow_mcp/
├── __main__.py        # entry point
├── server.py          # FastMCP wiring
├── client.py          # ServiceNow REST client (httpx, retry, auth)
├── config.py          # env-loaded Config dataclass
├── test_connection.py # ./run.sh test
└── tools/             # one module per ServiceNow surface
    ├── cmdb.py
    ├── incidents.py
    ├── problems.py
    ├── changes.py
    ├── users.py
    ├── knowledge.py
    └── generic.py     # query_table + event management
```

## License

MIT — see `LICENSE`.
