"""User and group tools: lookup, search, group members, on-call."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..client import ServiceNowClient, extract_sys_id

USER_FIELDS = [
    "sys_id",
    "user_name",
    "name",
    "first_name",
    "last_name",
    "email",
    "phone",
    "mobile_phone",
    "department",
    "title",
    "active",
    "manager",
    "location",
    "company",
]

GROUP_FIELDS = [
    "sys_id",
    "name",
    "description",
    "manager",
    "parent",
    "type",
    "email",
    "active",
]


def register(mcp: FastMCP, client: ServiceNowClient) -> None:
    @mcp.tool()
    async def get_user(
        sys_id: str | None = None,
        user_name: str | None = None,
        email: str | None = None,
    ) -> dict[str, Any]:
        """Fetch a user by sys_id, user_name, or email. Provide exactly one."""
        provided = [v for v in (sys_id, user_name, email) if v]
        if len(provided) != 1:
            return {
                "error": "provide exactly one of: sys_id, user_name, email"
            }
        if sys_id:
            record = await client.get_record(
                "sys_user", sys_id, fields=USER_FIELDS
            )
        else:
            q = f"user_name={user_name}" if user_name else f"email={email}"
            records = await client.list_records(
                "sys_user", query=q, fields=USER_FIELDS, limit=1
            )
            record = records[0] if records else None
        if not record:
            return {"error": "user not found"}
        return {"user": record}

    @mcp.tool()
    async def find_users(name_like: str, limit: int = 10) -> dict[str, Any]:
        """Fuzzy-search active users by name, first_name, or last_name."""
        q = (
            f"nameLIKE{name_like}"
            f"^ORfirst_nameLIKE{name_like}"
            f"^ORlast_nameLIKE{name_like}"
            "^active=true"
        )
        records = await client.list_records(
            "sys_user", query=q, fields=USER_FIELDS, limit=min(limit, 50)
        )
        return {"count": len(records), "users": records}

    @mcp.tool()
    async def get_user_group(
        sys_id: str | None = None,
        name: str | None = None,
        include_members: bool = True,
    ) -> dict[str, Any]:
        """Fetch a user group, optionally with its member list."""
        if not sys_id and not name:
            return {"error": "provide sys_id or name"}
        if sys_id:
            group = await client.get_record(
                "sys_user_group", sys_id, fields=GROUP_FIELDS
            )
        else:
            records = await client.list_records(
                "sys_user_group",
                query=f"name={name}",
                fields=GROUP_FIELDS,
                limit=1,
            )
            group = records[0] if records else None
        if not group:
            return {"error": "group not found"}
        result: dict[str, Any] = {"group": group}
        if include_members:
            gid = extract_sys_id(group)
            members = await client.list_records(
                "sys_user_grmember",
                query=f"group={gid}",
                fields=["user"],
                limit=500,
            )
            result["members"] = members
        return result

    @mcp.tool()
    async def find_assignment_groups(
        name_like: str, limit: int = 25
    ) -> dict[str, Any]:
        """Find active assignment groups by name (LIKE / contains)."""
        q = f"nameLIKE{name_like}^active=true"
        records = await client.list_records(
            "sys_user_group",
            query=q,
            fields=GROUP_FIELDS,
            limit=min(limit, 100),
        )
        return {"count": len(records), "groups": records}

    @mcp.tool()
    async def get_oncall_for_group(group_sys_id: str) -> dict[str, Any]:
        """Best-effort on-call lookup for a group.

        Reads the On-Call Scheduling plugin's roster table (cmn_rota_member)
        for entries that overlap the current time. Returns an empty list
        with a note if the plugin is not installed.
        """
        try:
            records = await client.list_records(
                "cmn_rota_member",
                query=(
                    f"rota.group={group_sys_id}"
                    "^start_date_time<=javascript:gs.nowDateTime()"
                    "^end_date_time>=javascript:gs.nowDateTime()"
                ),
                fields=[
                    "sys_id",
                    "user",
                    "rota",
                    "start_date_time",
                    "end_date_time",
                ],
                limit=20,
            )
            return {"count": len(records), "on_call": records}
        except Exception as e:
            return {
                "error": (
                    "on-call lookup failed "
                    "(On-Call Scheduling plugin may not be installed): "
                    f"{e}"
                )
            }
