"""Problem record tools: list, get, create."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..client import ServiceNowClient

PROBLEM_FIELDS = [
    "sys_id",
    "number",
    "short_description",
    "description",
    "state",
    "priority",
    "impact",
    "urgency",
    "assignment_group",
    "assigned_to",
    "cmdb_ci",
    "business_service",
    "opened_at",
    "opened_by",
    "sys_created_on",
    "sys_updated_on",
    "known_error",
    "first_reported_by_task",
    "cause_notes",
    "workaround",
]


def register(
    mcp: FastMCP, client: ServiceNowClient, *, allow_writes: bool
) -> None:
    @mcp.tool()
    async def list_problems(
        ci_sys_id: str | None = None,
        state: list[str] | None = None,
        priority: list[int] | None = None,
        text_search: str | None = None,
        active_only: bool = True,
        limit: int = 25,
    ) -> dict[str, Any]:
        """List problem records.

        ci_sys_id: filter to problems linked to a specific CI.
        state: list of state values.
        priority: 1-5.
        text_search: free-text search on short_description/description.
        active_only: if True and state is unset, restrict to active problems.
        """
        clauses: list[str] = []
        if ci_sys_id:
            clauses.append(f"cmdb_ci={ci_sys_id}")
        if state:
            clauses.append(f"stateIN{','.join(state)}")
        elif active_only:
            clauses.append("active=true")
        if priority:
            clauses.append(f"priorityIN{','.join(str(p) for p in priority)}")
        if text_search:
            clauses.append(f"123TEXTQUERY321={text_search}")
        clauses.append("ORDERBYDESCopened_at")
        records = await client.list_records(
            "problem",
            query="^".join(clauses),
            fields=PROBLEM_FIELDS,
            limit=min(limit, 100),
        )
        return {"count": len(records), "problems": records}

    @mcp.tool()
    async def get_problem(problem_id: str) -> dict[str, Any]:
        """Fetch a problem by sys_id or number (e.g. PRB0012345)."""
        if problem_id.upper().startswith("PRB"):
            record = await client.resolve_by_number(
                "problem", problem_id, fields=PROBLEM_FIELDS
            )
        else:
            record = await client.get_record(
                "problem", problem_id, fields=PROBLEM_FIELDS
            )
        if not record:
            return {"error": f"problem not found: {problem_id}"}
        return {"problem": record}

    if not allow_writes:
        return

    @mcp.tool()
    async def create_problem(
        short_description: str,
        description: str | None = None,
        cmdb_ci: str | None = None,
        assignment_group: str | None = None,
        impact: int | None = None,
        urgency: int | None = None,
        first_reported_by_task: str | None = None,
    ) -> dict[str, Any]:
        """Create a problem record.

        first_reported_by_task: sys_id of an incident or other task that
        first surfaced this problem (sets the standard relationship).
        """
        payload: dict[str, Any] = {"short_description": short_description}
        if description:
            payload["description"] = description
        if cmdb_ci:
            payload["cmdb_ci"] = cmdb_ci
        if assignment_group:
            payload["assignment_group"] = assignment_group
        if impact is not None:
            payload["impact"] = str(impact)
        if urgency is not None:
            payload["urgency"] = str(urgency)
        if first_reported_by_task:
            payload["first_reported_by_task"] = first_reported_by_task
        created = await client.create_record("problem", payload)
        return {"record": created}
