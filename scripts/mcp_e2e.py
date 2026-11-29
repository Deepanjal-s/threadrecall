"""End-to-end check: real MCP stdio client against `threadrecall serve`. Usage: python scripts/mcp_e2e.py [--rerank]"""
import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main() -> None:
    args = ["-m", "threadrecall.cli", "--db", ":memory:"] + (["--rerank"] if "--rerank" in sys.argv else []) + ["serve"]
    async with stdio_client(StdioServerParameters(command=sys.executable, args=args, env=dict(os.environ))) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print("tools:", sorted(t.name for t in (await session.list_tools()).tools))
            for role, text in [("user", "My dog is called Pepper and she is three."),
                               ("assistant", "Nice, Pepper is a lovely name."),
                               ("user", "I am vegetarian and allergic to peanuts."),
                               ("user", "The rent is due on the fifth of every month.")]:
                r = await session.call_tool("remember", {"session_id": "s1", "role": role, "content": text,
                                                         "created_at": "2026-11-01"})
                assert not r.isError, r.content
            for q in ["What is my dog's name?", "Can I eat a peanut sauce?"]:
                r = await session.call_tool("recall", {"query": q})
                assert not r.isError, r.content
                print(f"\nrecall({q!r}):\n{r.content[0].text}")


asyncio.run(main())
