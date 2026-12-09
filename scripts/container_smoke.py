"""Verify the offline Compose pilot through its in-container HTTP connection."""
from __future__ import annotations

import asyncio
import json

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from gdrive_mcp.paths import CONFIG, INDEX, TOKEN


async def main() -> None:
    assert CONFIG.is_file()
    assert not TOKEN.exists()
    async with streamable_http_client("http://127.0.0.1:8766/mcp") as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            catalog = {tool.name for tool in (await session.list_tools()).tools}
            assert {"drive_list", "drive_read", "drive_semantic_search", "tool_usage"} <= catalog
            denied = await session.call_tool("drive_list", {"folder_id": "pilot-root"})
            assert denied.is_error and any(
                "Google token missing" in item.text
                for item in denied.content if item.type == "text"
            )
            result = await session.call_tool("tool_usage", {"days": 1, "limit": 1})
            assert not result.is_error and result.content[0].type == "text"
            assert json.loads(result.content[0].text)["success"]
    assert not INDEX.exists() and not TOKEN.exists()
    print("Drive MCP container: initialize, catalog, local usage, and missing-token denial passed")


if __name__ == "__main__":
    asyncio.run(main())
