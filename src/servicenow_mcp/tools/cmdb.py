"""CMDB tools: CI lookup, relationships, business services, outages, full-text."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..client import ServiceNowClient

DEFAULT_CI_FIELDS = [
    "sys_id",
    "name",
    "ip_address",
    "fqdn",
    "host_name",
    "sys_class_name",
    "operational_status",
    "install_status",
    "manufacturer",
    "model_id",
    "serial_number",
    "location",
    "support_group",
    "assignment_group",
    "owned_by",
    "managed_by",
    "business_service",
    "short_description",
    "asset_tag",
    "u_environment",
]


def register(mcp: FastMCP, client: ServiceNowClient) -> None:
    @mcp.tool()
    async def query_cmdb_ci(
        name: str | None = None,
        ip_address: str | None = None,
        sys_id: str | None = None,
        sysparm_query: str | None = None,
        ci_class: str = "cmdb_ci",
        fields: list[str] | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Search the CMDB for configuration items.

        Provide exactly ONE of:
        - name: matches name/host_name/fqdn (case-insensitive contains)
        - ip_address: exact match
        - sys_id: exact lookup
        - sysparm_query: raw ServiceNow encoded query (advanced)

        ci_class scopes to a subclass like 'cmdb_ci_ip_router' or
        'cmdb_ci_server'. Default 'cmdb_ci' searches across all classes.

        Returns up to `limit` records (max 50).
        """
        clauses = [
            c
            for c in [
                name
                and f"nameLIKE{name}^ORhost_nameLIKE{name}^ORfqdnLIKE{name}",
                ip_address and f"ip_address={ip_address}",
                sys_id and f"sys_id={sys_id}",
                sysparm_query,
            ]
            if c
        ]
        if not clauses:
            return {
                "error": "provide one of: name, ip_address, sys_id, sysparm_query"
            }
        if len(clauses) > 1:
            return {
                "error": "provide exactly one identifier "
                "(name / ip_address / sys_id / sysparm_query)"
            }

        records = await client.list_records(
            ci_class,
            query=clauses[0],
            fields=fields or DEFAULT_CI_FIELDS,
            limit=min(limit, 50),
        )
        return {"count": len(records), "records": records}

    @mcp.tool()
    async def get_cmdb_ci(
        sys_id: str, fields: list[str] | None = None
    ) -> dict[str, Any]:
        """Fetch a single CMDB CI by sys_id with the default rich field set."""
        record = await client.get_record(
            "cmdb_ci", sys_id, fields=fields or DEFAULT_CI_FIELDS
        )
        if not record:
            return {"error": f"no CI with sys_id={sys_id}"}
        return {"record": record}

    @mcp.tool()
    async def get_ci_relationships(
        ci_sys_id: str,
        direction: str = "both",
        depth: int = 1,
        relationship_type: str | None = None,
    ) -> dict[str, Any]:
        """Walk CMDB dependency relationships from a CI.

        direction: 'upstream' (this CI depends on...), 'downstream' (things
        that depend on this CI), or 'both'. Default 'both'.

        depth: graph-walk depth, 1-3. Default 1.

        relationship_type: optional filter on cmdb_rel_ci.type (e.g.
        'Depends on::Used by').

        Returns the set of relationship edges discovered.
        """
        if direction not in ("upstream", "downstream", "both"):
            return {"error": "direction must be upstream|downstream|both"}
        depth = max(1, min(depth, 3))

        seen: set[str] = {ci_sys_id}
        frontier: set[str] = {ci_sys_id}
        edges: list[dict[str, Any]] = []

        for _ in range(depth):
            next_frontier: set[str] = set()
            for node in frontier:
                queries: list[str] = []
                if direction in ("downstream", "both"):
                    queries.append(f"parent={node}")
                if direction in ("upstream", "both"):
                    queries.append(f"child={node}")
                for q in queries:
                    if relationship_type:
                        q = f"{q}^type={relationship_type}"
                    rows = await client.list_records(
                        "cmdb_rel_ci",
                        query=q,
                        fields=["sys_id", "parent", "child", "type"],
                        limit=200,
                    )
                    for r in rows:
                        edges.append(r)
                        for end in ("parent", "child"):
                            v = r.get(end)
                            ref = v["sys_id"] if isinstance(v, dict) else v
                            if ref and ref not in seen:
                                seen.add(ref)
                                next_frontier.add(ref)
            frontier = next_frontier
            if not frontier:
                break

        return {"count": len(edges), "edges": edges}

    @mcp.tool()
    async def search_cis_full_text(
        query: str, limit: int = 25
    ) -> dict[str, Any]:
        """Full-text search across the CMDB.

        Use when you don't know which exact field identifies the CI.
        Searches across all indexed columns on cmdb_ci. Max 100 results.
        """
        encoded = f"123TEXTQUERY321={query}"
        records = await client.list_records(
            "cmdb_ci",
            query=encoded,
            fields=DEFAULT_CI_FIELDS,
            limit=min(limit, 100),
        )
        return {"count": len(records), "records": records}

    @mcp.tool()
    async def list_business_services(
        name: str | None = None, limit: int = 25
    ) -> dict[str, Any]:
        """List business services (cmdb_ci_service).

        Useful for mapping a CI to the business service it supports.
        Optionally filter by `name` (case-insensitive contains).
        """
        q = f"nameLIKE{name}" if name else None
        records = await client.list_records(
            "cmdb_ci_service",
            query=q,
            fields=[
                "sys_id",
                "name",
                "short_description",
                "operational_status",
                "service_classification",
                "business_criticality",
                "owned_by",
            ],
            limit=min(limit, 100),
        )
        return {"count": len(records), "records": records}

    @mcp.tool()
    async def get_ci_outages(
        ci_sys_id: str,
        outage_type: str | None = None,
        active_only: bool = True,
        limit: int = 25,
    ) -> dict[str, Any]:
        """Planned or unplanned outages affecting a CI.

        outage_type: 'planned' | 'unplanned' | None (both).
        active_only: if True, only outages still in progress
        (end is empty or in the future).
        """
        clauses = [f"cmdb_ci={ci_sys_id}"]
        if outage_type == "planned":
            clauses.append("type=planned")
        elif outage_type == "unplanned":
            clauses.append("type=outage")
        if active_only:
            clauses.append("end=^ORend>=javascript:gs.nowDateTime()")
        records = await client.list_records(
            "cmdb_ci_outage",
            query="^".join(clauses),
            fields=[
                "sys_id",
                "number",
                "cmdb_ci",
                "type",
                "begin",
                "end",
                "duration",
                "message",
                "business_duration",
            ],
            limit=min(limit, 100),
        )
        return {"count": len(records), "records": records}

    @mcp.tool()
    async def get_ci_full_context(ci_sys_id: str) -> dict[str, Any]:
        """One-shot CI context bundle: record + upstream/downstream + active
        outages + open incidents/changes. Good for "tell me everything you
        know about this device" at the start of an investigation.
        """
        record = await client.get_record(
            "cmdb_ci", ci_sys_id, fields=DEFAULT_CI_FIELDS
        )
        if not record:
            return {"error": f"no CI with sys_id={ci_sys_id}"}

        rels = await client.list_records(
            "cmdb_rel_ci",
            query=f"parent={ci_sys_id}^ORchild={ci_sys_id}",
            fields=["sys_id", "parent", "child", "type"],
            limit=100,
        )
        outages = await client.list_records(
            "cmdb_ci_outage",
            query=(
                f"cmdb_ci={ci_sys_id}"
                "^end=^ORend>=javascript:gs.nowDateTime()"
            ),
            fields=["sys_id", "number", "type", "begin", "end", "message"],
            limit=10,
        )
        incidents = await client.list_records(
            "incident",
            query=f"cmdb_ci={ci_sys_id}^active=true^ORDERBYDESCopened_at",
            fields=[
                "sys_id",
                "number",
                "short_description",
                "state",
                "priority",
                "assignment_group",
                "opened_at",
            ],
            limit=10,
        )
        changes = await client.list_records(
            "change_request",
            query=f"cmdb_ci={ci_sys_id}^active=true^ORDERBYDESCstart_date",
            fields=[
                "sys_id",
                "number",
                "short_description",
                "state",
                "type",
                "risk",
                "start_date",
                "end_date",
                "assignment_group",
            ],
            limit=10,
        )
        return {
            "ci": record,
            "relationships": rels,
            "active_outages": outages,
            "open_incidents": incidents,
            "open_changes": changes,
        }
