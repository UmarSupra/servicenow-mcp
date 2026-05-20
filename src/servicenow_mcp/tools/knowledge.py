"""Knowledge base tools: search, fetch, list bases."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..client import ServiceNowClient

KB_SUMMARY_FIELDS = [
    "sys_id",
    "number",
    "short_description",
    "kb_knowledge_base",
    "workflow_state",
    "author",
    "sys_view_count",
    "topic",
    "category",
]

KB_FULL_FIELDS = KB_SUMMARY_FIELDS + ["text"]


def register(mcp: FastMCP, client: ServiceNowClient) -> None:
    @mcp.tool()
    async def search_kb(
        query: str,
        kb_id: str | None = None,
        topic: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Full-text search the knowledge base for published, active articles.

        query: free text.
        kb_id: restrict to one knowledge base (sys_id).
        topic: restrict to a topic.
        """
        clauses = [
            f"123TEXTQUERY321={query}",
            "workflow_state=published",
            "active=true",
        ]
        if kb_id:
            clauses.append(f"kb_knowledge_base={kb_id}")
        if topic:
            clauses.append(f"topic={topic}")
        records = await client.list_records(
            "kb_knowledge",
            query="^".join(clauses),
            fields=KB_SUMMARY_FIELDS,
            limit=min(limit, 50),
        )
        return {"count": len(records), "articles": records}

    @mcp.tool()
    async def get_kb_article(article_id: str) -> dict[str, Any]:
        """Fetch a KB article by sys_id or number (e.g. KB0012345).

        Returns full body text in addition to metadata.
        """
        if article_id.upper().startswith("KB"):
            records = await client.list_records(
                "kb_knowledge",
                query=f"number={article_id}",
                fields=KB_FULL_FIELDS,
                limit=1,
            )
            record = records[0] if records else None
        else:
            record = await client.get_record(
                "kb_knowledge", article_id, fields=KB_FULL_FIELDS
            )
        if not record:
            return {"error": f"article not found: {article_id}"}
        return {"article": record}

    @mcp.tool()
    async def list_knowledge_bases(limit: int = 25) -> dict[str, Any]:
        """List active knowledge bases (sys_ids + names) so callers can
        pass `kb_id` to `search_kb`.
        """
        records = await client.list_records(
            "kb_knowledge_base",
            query="active=true",
            fields=["sys_id", "title", "description", "owner"],
            limit=min(limit, 100),
        )
        return {"count": len(records), "knowledge_bases": records}
