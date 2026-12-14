"""End-to-end check against a running Pixera, through the MCP protocol.

Starts the server over stdio and calls each tool once. It only reads from Pixera;
the write and critical cases check that the wrong tool refuses them.

    uv run python scripts/smoke.py [--host 127.0.0.1] [--port 1400]
"""

from __future__ import annotations

import asyncio
import json
import sys

from mcp import Client
from mcp.client.stdio import StdioServerParameters

CASES = [
    ("pixera_status", {}),
    ("pixera_overview", {}),
    ("pixera_resources", {}),
    ("pixera_screens", {}),
    ("pixera_outputs", {}),
    ("pixera_events", {}),
    ("pixera_search", {"query": "refresh resource"}),
    ("pixera_describe", {"name": "Pixera.Compound.refreshResource"}),
    ("pixera_query", {"method": "Pixera.Timelines.getTimelineNames"}),
    ("pixera_query", {"method": "Pixera.Resources.getJsonDescrip", "max_chars": 1500}),
    ("pixera_timeline", {"name": "no such timeline"}),
    # These must be refused before anything is sent:
    ("pixera_query", {"method": "Pixera.Timelines.Timeline.getLayerNames", "params": {}}),
    ("pixera_query", {"method": "Pixera.Timelines.Timeline.play", "params": {"handle": 1}}),
    ("pixera_call", {"method": "Pixera.Session.saveProject"}),
]


async def main(server_args: list[str]) -> None:
    server = StdioServerParameters(command=sys.executable, args=["-m", "pixera_mcp.server", *server_args])
    async with Client(server, mode="legacy") as client:
        listed = await client.list_tools()
        print("tools:", ", ".join(t.name for t in listed.tools))
        for name, args in CASES:
            result = await client.call_tool(name, args)
            text = " ".join(getattr(block, "text", "") for block in result.content)
            print(f"\n== {name} {json.dumps(args)} error={result.is_error}\n{text[:1200]}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
