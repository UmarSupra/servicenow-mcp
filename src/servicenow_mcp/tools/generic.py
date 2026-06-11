"""Generic Table API access (allowlisted) + Event Management alerts."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..client import ServiceNowClient, ServiceNowError
from ..config import Config

# Default allowlist: tables a network-ops AI plausibly needs to read.
# Override via SERVICENOW_MCP_TABLE_ALLOWLIST env var.
DEFAULT_ALLOWLIST: frozenset[str] = frozenset(
    {
        # CMDB
        "cmdb_ci",
        "cmdb_rel_ci",
        "cmdb_ci_service",
        "cmdb_ci_outage",
        "cmdb_ci_server",
        "cmdb_ci_ip_router",
        "cmdb_ci_ip_switch",
        "cmdb_ci_ip_firewall",
        "cmdb_ci_netgear",
        "cmdb_ci_network_adapter",
        "cmdb_ci_appl",
        "cmdb_ci_db_instance",
        "cmdb_ci_cluster",
        "cmdb_ci_computer",
        "cmdb_ci_linux_server",
        "cmdb_ci_win_server",
        # ITSM
        "incident",
        "problem",
        "change_request",
        "change_task",
        "task",
        "task_ci",
        "sc_request",
        "sc_req_item",
        "sc_task",
        # journal
        "sys_journal_field",
        # KB
        "kb_knowledge",
        "kb_knowledge_base",
        # users / groups / on-call
        "sys_user",
        "sys_user_group",
        "sys_user_grmember",
        "cmn_rota_member",
        # event management
        "em_alert",
        "em_event",
        "em_alert_history",
        # locations
        "cmn_location",
    }
)


def register(mcp: FastMCP, client: ServiceNowClient, *, cfg: Config) -> None:
    allowlist: frozenset[str] = (
        cfg.table_allowlist if cfg.table_allowlist else DEFAULT_ALLOWLIST
    )

    @mcp.tool()
    async def query_table(
        table: str,
        sysparm_query: str | None = None,
        fields: list[str] | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Generic Table API escape hatch — query any allowlisted table.

        Use when no specific tool fits. Tables not in the allowlist are
        refused (defence against accidental sensitive-table reads like
        sys_user_password).

        sysparm_query: raw ServiceNow encoded query
        (e.g. 'active=true^priority=1^ORDERBYDESCsys_created_on').
        fields: list of columns to return. Omit for the table default.
        limit: max 1000 per call.
        offset: paginate (start row).
        """
        if table not in allowlist:
            return {
                "error": f"table '{table}' not in allowlist",
                "allowed_tables": sorted(allowlist),
            }
        records = await client.list_records(
            table,
            query=sysparm_query,
            fields=fields,
            limit=min(limit, 1000),
            offset=offset,
        )
        return {"count": len(records), "records": records}

    @mcp.tool()
    async def get_record_by_sys_id(
        table: str,
        sys_id: str,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """Generic record fetch by sys_id from an allowlisted table."""
        if table not in allowlist:
            return {
                "error": f"table '{table}' not in allowlist",
                "allowed_tables": sorted(allowlist),
            }
        record = await client.get_record(table, sys_id, fields=fields)
        if not record:
            return {"error": f"no record with sys_id={sys_id} in {table}"}
        return {"record": record}

    @mcp.tool()
    async def list_event_mgmt_alerts(
        ci_sys_id: str | None = None,
        severity: list[int] | None = None,
        state: list[str] | None = None,
        node: str | None = None,
        active_only: bool = True,
        limit: int = 25,
    ) -> dict[str, Any]:
        """List ServiceNow Event Management alerts (em_alert).

        Use when the customer has SN Event Management enabled and you want
        to correlate a SevOne alert with what SN itself already saw.

        severity: 1 (Critical) - 5 (Info).
        state: e.g. ['Open', 'Reopen', 'Acknowledged'].
        node: alert source node (often hostname).
        active_only: when True and state unset, excludes 'Closed'.
        """
        clauses: list[str] = []
        if ci_sys_id:
            clauses.append(f"cmdb_ci={ci_sys_id}")
        if severity:
            clauses.append(f"severityIN{','.join(str(s) for s in severity)}")
        if state:
            clauses.append(f"stateIN{','.join(state)}")
        elif active_only:
            clauses.append("state!=Closed")
        if node:
            clauses.append(f"node={node}")
        clauses.append("ORDERBYDESCsys_created_on")
        try:
            records = await client.list_records(
                "em_alert",
                query="^".join(clauses),
                fields=[
                    "sys_id",
                    "number",
                    "source",
                    "description",
                    "severity",
                    "state",
                    "cmdb_ci",
                    "node",
                    "type",
                    "resource",
                    "sys_created_on",
                    "task",
                ],
                limit=min(limit, 100),
            )
            return {"count": len(records), "alerts": records}
        except ServiceNowError as e:
            return {
                "error": (
                    "em_alert query failed "
                    f"(Event Management may not be enabled): {e}"
                )
            }
