"""Change request tools: list, get, child tasks, affected CIs, create."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..client import ServiceNowClient, extract_sys_id

CHANGE_FIELDS = [
    "sys_id",
    "number",
    "short_description",
    "description",
    "state",
    "type",
    "risk",
    "impact",
    "priority",
    "category",
    "assignment_group",
    "assigned_to",
    "requested_by",
    "cmdb_ci",
    "business_service",
    "start_date",
    "end_date",
    "work_start",
    "work_end",
    "approval",
    "sys_created_on",
    "sys_updated_on",
    "implementation_plan",
    "backout_plan",
    "test_plan",
    "justification",
]


def register(
    mcp: FastMCP, client: ServiceNowClient, *, allow_writes: bool
) -> None:
    @mcp.tool()
    async def list_change_requests(
        ci_sys_id: str | None = None,
        state: list[str] | None = None,
        type: str | None = None,
        risk: str | None = None,
        planned_start_after: str | None = None,
        planned_start_before: str | None = None,
        assignment_group: str | None = None,
        text_search: str | None = None,
        active_only: bool = True,
        limit: int = 25,
    ) -> dict[str, Any]:
        """List change requests, ordered by planned start date desc.

        ci_sys_id: changes whose primary CI matches.
        type: 'standard' | 'normal' | 'emergency'.
        risk: 'high' | 'moderate' | 'low'.
        planned_start_after / planned_start_before: ISO 8601 datetime strings.

        Note: this filters on the change request's own cmdb_ci. To find
        changes affecting a CI via the task_ci join (multi-CI changes),
        also call get_task_affected_cis or use query_table on task_ci.
        """
        clauses: list[str] = []
        if ci_sys_id:
            clauses.append(f"cmdb_ci={ci_sys_id}")
        if state:
            clauses.append(f"stateIN{','.join(state)}")
        elif active_only:
            clauses.append("active=true")
        if type:
            clauses.append(f"type={type}")
        if risk:
            clauses.append(f"risk={risk}")
        if planned_start_after:
            clauses.append(f"start_date>={planned_start_after}")
        if planned_start_before:
            clauses.append(f"start_date<={planned_start_before}")
        if assignment_group:
            if (
                len(assignment_group) == 32
                and all(c in "0123456789abcdef" for c in assignment_group.lower())
            ):
                clauses.append(f"assignment_group={assignment_group}")
            else:
                clauses.append(f"assignment_group.name={assignment_group}")
        if text_search:
            clauses.append(f"123TEXTQUERY321={text_search}")
        clauses.append("ORDERBYDESCstart_date")
        records = await client.list_records(
            "change_request",
            query="^".join(clauses),
            fields=CHANGE_FIELDS,
            limit=min(limit, 100),
        )
        return {"count": len(records), "changes": records}

    @mcp.tool()
    async def get_change_request(change_id: str) -> dict[str, Any]:
        """Fetch a change request by sys_id or number (e.g. CHG0012345)."""
        if change_id.upper().startswith("CHG"):
            record = await client.resolve_by_number(
                "change_request", change_id, fields=CHANGE_FIELDS
            )
        else:
            record = await client.get_record(
                "change_request", change_id, fields=CHANGE_FIELDS
            )
        if not record:
            return {"error": f"change not found: {change_id}"}
        return {"change": record}

    @mcp.tool()
    async def list_change_tasks(
        change_id: str | None = None,
        assignment_group: str | None = None,
        state: list[str] | None = None,
        limit: int = 25,
    ) -> dict[str, Any]:
        """List change tasks (children of a change request).

        Provide either change_id (sys_id or CHG number) to scope to one
        change, or assignment_group to find tasks owned by a team.
        """
        clauses: list[str] = []
        if change_id:
            if change_id.upper().startswith("CHG"):
                parent = await client.resolve_by_number(
                    "change_request", change_id, fields=["sys_id"]
                )
                if not parent:
                    return {"error": f"change not found: {change_id}"}
                sys_id = extract_sys_id(parent)
                clauses.append(f"change_request={sys_id}")
            else:
                clauses.append(f"change_request={change_id}")
        if assignment_group:
            clauses.append(f"assignment_group={assignment_group}")
        if state:
            clauses.append(f"stateIN{','.join(state)}")
        records = await client.list_records(
            "change_task",
            query="^".join(clauses) if clauses else None,
            fields=[
                "sys_id",
                "number",
                "short_description",
                "state",
                "assignment_group",
                "assigned_to",
                "change_request",
                "planned_start_date",
                "planned_end_date",
            ],
            limit=min(limit, 100),
        )
        return {"count": len(records), "tasks": records}

    @mcp.tool()
    async def get_task_affected_cis(
        task_sys_id: str, limit: int = 50
    ) -> dict[str, Any]:
        """List CIs linked to a task (incident, problem, or change) via the
        task_ci join table. Use this to find all CIs affected by a multi-CI
        change.
        """
        records = await client.list_records(
            "task_ci",
            query=f"task={task_sys_id}",
            fields=["sys_id", "task", "ci_item"],
            limit=min(limit, 200),
        )
        return {"count": len(records), "affected_cis": records}

    if not allow_writes:
        return

    @mcp.tool()
    async def create_change_request(
        short_description: str,
        type: str = "normal",
        description: str | None = None,
        cmdb_ci: str | None = None,
        assignment_group: str | None = None,
        risk: str | None = None,
        impact: int | None = None,
        planned_start_date: str | None = None,
        planned_end_date: str | None = None,
        implementation_plan: str | None = None,
        backout_plan: str | None = None,
        test_plan: str | None = None,
        justification: str | None = None,
    ) -> dict[str, Any]:
        """Create a change request.

        type: 'standard' | 'normal' | 'emergency'.
        risk: 'high' | 'moderate' | 'low'.
        Dates in ISO 8601 (YYYY-MM-DD HH:MM:SS).
        """
        payload: dict[str, Any] = {
            "short_description": short_description,
            "type": type,
        }
        if description:
            payload["description"] = description
        if cmdb_ci:
            payload["cmdb_ci"] = cmdb_ci
        if assignment_group:
            payload["assignment_group"] = assignment_group
        if risk:
            payload["risk"] = risk
        if impact is not None:
            payload["impact"] = str(impact)
        if planned_start_date:
            payload["start_date"] = planned_start_date
        if planned_end_date:
            payload["end_date"] = planned_end_date
        if implementation_plan:
            payload["implementation_plan"] = implementation_plan
        if backout_plan:
            payload["backout_plan"] = backout_plan
        if test_plan:
            payload["test_plan"] = test_plan
        if justification:
            payload["justification"] = justification
        created = await client.create_record("change_request", payload)
        return {"record": created}
