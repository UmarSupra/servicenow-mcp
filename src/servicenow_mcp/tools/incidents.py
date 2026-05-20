"""Incident tools: list, get, create, update, comment, resolve."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..client import ServiceNowClient, extract_sys_id

INCIDENT_FIELDS = [
    "sys_id",
    "number",
    "short_description",
    "description",
    "state",
    "priority",
    "urgency",
    "impact",
    "category",
    "subcategory",
    "assignment_group",
    "assigned_to",
    "caller_id",
    "cmdb_ci",
    "business_service",
    "opened_at",
    "opened_by",
    "resolved_at",
    "resolved_by",
    "closed_at",
    "close_code",
    "close_notes",
    "sys_created_on",
    "sys_updated_on",
]

# Default state mapping (out-of-the-box ServiceNow incident states).
# Customers can override states; if so, callers should pass numeric strings.
_STATE_NAMES: dict[str, str] = {
    "new": "1",
    "in_progress": "2",
    "on_hold": "3",
    "resolved": "6",
    "closed": "7",
    "cancelled": "8",
    "canceled": "8",
}


def _state_to_value(state: str) -> str:
    return _STATE_NAMES.get(str(state).lower().replace(" ", "_"), str(state))


def register(
    mcp: FastMCP, client: ServiceNowClient, *, allow_writes: bool
) -> None:
    @mcp.tool()
    async def list_incidents(
        ci_sys_id: str | None = None,
        assignment_group: str | None = None,
        state: list[str] | None = None,
        priority: list[int] | None = None,
        opened_after: str | None = None,
        opened_before: str | None = None,
        caller_id: str | None = None,
        text_search: str | None = None,
        active_only: bool = True,
        limit: int = 25,
    ) -> dict[str, Any]:
        """List incidents, ordered by opened_at descending.

        ci_sys_id: only incidents whose primary CMDB CI matches.
        assignment_group: sys_id (32-char hex) or group name.
        state: list of state names ('new','in_progress','on_hold','resolved',
               'closed','cancelled') or raw numeric strings.
        priority: list of priorities 1-5.
        opened_after / opened_before: ISO 8601 datetimes (YYYY-MM-DD HH:MM:SS).
        caller_id: sys_id of the calling user.
        text_search: full-text match against short_description and description.
        active_only: if True (default) and `state` not provided, only active
                     incidents are returned.

        Max 100 results per call.
        """
        clauses: list[str] = []
        if ci_sys_id:
            clauses.append(f"cmdb_ci={ci_sys_id}")
        if assignment_group:
            if _looks_like_sys_id(assignment_group):
                clauses.append(f"assignment_group={assignment_group}")
            else:
                clauses.append(f"assignment_group.name={assignment_group}")
        if state:
            clauses.append(
                f"stateIN{','.join(_state_to_value(s) for s in state)}"
            )
        elif active_only:
            clauses.append("active=true")
        if priority:
            clauses.append(f"priorityIN{','.join(str(p) for p in priority)}")
        if opened_after:
            clauses.append(f"opened_at>={opened_after}")
        if opened_before:
            clauses.append(f"opened_at<={opened_before}")
        if caller_id:
            clauses.append(f"caller_id={caller_id}")
        if text_search:
            clauses.append(f"123TEXTQUERY321={text_search}")
        clauses.append("ORDERBYDESCopened_at")

        records = await client.list_records(
            "incident",
            query="^".join(clauses),
            fields=INCIDENT_FIELDS,
            limit=min(limit, 100),
        )
        return {"count": len(records), "incidents": records}

    @mcp.tool()
    async def get_incident(
        incident_id: str,
        include_work_notes: bool = True,
        include_comments: bool = True,
    ) -> dict[str, Any]:
        """Fetch a single incident by sys_id or number (e.g. INC0012345),
        with optional journal entries (work notes / public comments).
        """
        record = await _resolve_record(client, "incident", incident_id, INCIDENT_FIELDS)
        if not record:
            return {"error": f"incident not found: {incident_id}"}

        result: dict[str, Any] = {"incident": record}
        if include_work_notes or include_comments:
            sys_id = extract_sys_id(record)
            fields = []
            if include_work_notes:
                fields.append("work_notes")
            if include_comments:
                fields.append("comments")
            journal = await client.list_records(
                "sys_journal_field",
                query=(
                    f"element_id={sys_id}"
                    f"^elementIN{','.join(fields)}"
                    "^ORDERBYsys_created_on"
                ),
                fields=[
                    "element",
                    "value",
                    "sys_created_on",
                    "sys_created_by",
                ],
                limit=200,
            )
            result["journal"] = journal
        return result

    if not allow_writes:
        return

    @mcp.tool()
    async def create_incident(
        short_description: str,
        description: str | None = None,
        cmdb_ci: str | None = None,
        assignment_group: str | None = None,
        caller_id: str | None = None,
        urgency: int | None = None,
        impact: int | None = None,
        category: str | None = None,
        subcategory: str | None = None,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        """Create an incident. Returns the new sys_id and number.

        correlation_id: external id (e.g. SevOne alert UUID) for de-dup
        and back-linking. Stored in the standard correlation_id column.
        """
        payload: dict[str, Any] = {"short_description": short_description}
        if description:
            payload["description"] = description
        if cmdb_ci:
            payload["cmdb_ci"] = cmdb_ci
        if assignment_group:
            payload["assignment_group"] = assignment_group
        if caller_id:
            payload["caller_id"] = caller_id
        if urgency is not None:
            payload["urgency"] = str(urgency)
        if impact is not None:
            payload["impact"] = str(impact)
        if category:
            payload["category"] = category
        if subcategory:
            payload["subcategory"] = subcategory
        if correlation_id:
            payload["correlation_id"] = correlation_id
        created = await client.create_record("incident", payload)
        return {
            "sys_id": extract_sys_id(created),
            "number": _scalar(created.get("number")),
            "record": created,
        }

    @mcp.tool()
    async def update_incident(
        incident_id: str,
        short_description: str | None = None,
        description: str | None = None,
        state: str | None = None,
        assignment_group: str | None = None,
        assigned_to: str | None = None,
        priority: int | None = None,
        urgency: int | None = None,
        impact: int | None = None,
        category: str | None = None,
        subcategory: str | None = None,
    ) -> dict[str, Any]:
        """Update fields on an incident. Identify by sys_id or number."""
        sys_id = await _resolve_sys_id(client, "incident", incident_id)
        if not sys_id:
            return {"error": f"incident not found: {incident_id}"}
        payload: dict[str, Any] = {}
        if short_description is not None:
            payload["short_description"] = short_description
        if description is not None:
            payload["description"] = description
        if state is not None:
            payload["state"] = _state_to_value(state)
        if assignment_group is not None:
            payload["assignment_group"] = assignment_group
        if assigned_to is not None:
            payload["assigned_to"] = assigned_to
        if priority is not None:
            payload["priority"] = str(priority)
        if urgency is not None:
            payload["urgency"] = str(urgency)
        if impact is not None:
            payload["impact"] = str(impact)
        if category is not None:
            payload["category"] = category
        if subcategory is not None:
            payload["subcategory"] = subcategory
        if not payload:
            return {"error": "no fields to update"}
        updated = await client.update_record("incident", sys_id, payload)
        return {"record": updated}

    @mcp.tool()
    async def add_incident_comment(
        incident_id: str, text: str, internal: bool = False
    ) -> dict[str, Any]:
        """Add a comment or work note to an incident.

        internal=False (default) writes to `comments` (visible to caller).
        internal=True writes to `work_notes` (internal only).
        """
        sys_id = await _resolve_sys_id(client, "incident", incident_id)
        if not sys_id:
            return {"error": f"incident not found: {incident_id}"}
        field = "work_notes" if internal else "comments"
        await client.update_record("incident", sys_id, {field: text})
        return {"ok": True, "sys_id": sys_id, "field": field}

    @mcp.tool()
    async def resolve_incident(
        incident_id: str, close_code: str, close_notes: str
    ) -> dict[str, Any]:
        """Resolve an incident.

        close_code: a valid close code on the instance (commonly
        'Solved (Permanently)', 'Solved Remotely (Permanently)', etc.).
        close_notes: human-readable resolution detail.
        """
        sys_id = await _resolve_sys_id(client, "incident", incident_id)
        if not sys_id:
            return {"error": f"incident not found: {incident_id}"}
        updated = await client.update_record(
            "incident",
            sys_id,
            {
                "state": "6",
                "close_code": close_code,
                "close_notes": close_notes,
            },
        )
        return {"record": updated}


def _looks_like_sys_id(s: str) -> bool:
    return len(s) == 32 and all(c in "0123456789abcdef" for c in s.lower())


def _scalar(v: Any) -> Any:
    if isinstance(v, dict):
        return v.get("sys_id") or v.get("display") or v.get("value")
    return v


async def _resolve_record(
    client: ServiceNowClient,
    table: str,
    identifier: str,
    fields: list[str],
) -> dict[str, Any] | None:
    if identifier.upper().startswith(("INC", "PRB", "CHG", "CTASK", "KB")):
        return await client.resolve_by_number(table, identifier, fields=fields)
    return await client.get_record(table, identifier, fields=fields)


async def _resolve_sys_id(
    client: ServiceNowClient, table: str, identifier: str
) -> str | None:
    if identifier.upper().startswith(("INC", "PRB", "CHG", "CTASK", "KB")):
        record = await client.resolve_by_number(
            table, identifier, fields=["sys_id"]
        )
        return extract_sys_id(record)
    return identifier
