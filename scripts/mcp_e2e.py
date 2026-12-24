"""End-to-end check: import a small invented ChatGPT export, then ask it through a real MCP client and server.

Usage: python scripts/mcp_e2e.py [--rerank]
"""
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

CHATS = {
    "Goa trip": [("user", "I booked the night train to Goa for 14 March."),
                 ("assistant", "Good choice.\n\n1. **Food** - carry a dinner box because the pantry closes early\n2. **Lock** - bring a chain for your bag")],
    "Dinner ideas": [("user", "I am vegetarian and allergic to peanuts. What can I cook tonight?"),
                     ("assistant", "Try a paneer curry with rice. It is ready in half an hour and needs no nuts.")],
}


def export(chats: dict[str, list[tuple[str, str]]]) -> list[dict]:
    result = []
    for number, (title, turns) in enumerate(chats.items()):
        mapping, parent = {}, None
        for index, (role, text) in enumerate(turns):
            node = f"{number}-{index}"
            mapping[node] = {"parent": parent, "children": [], "message": {
                "author": {"role": role}, "content": {"content_type": "text", "parts": [text]}, "create_time": 1764547200 + number}}
            parent = node
        result.append({"conversation_id": str(number), "title": title, "mapping": mapping, "current_node": parent})
    return result


async def main(folder: Path) -> None:
    command = ["-m", "threadrecall.cli", "--db", str(folder / "chats.sqlite3")]
    (folder / "conversations.json").write_text(json.dumps(export(CHATS)), encoding="utf-8")
    subprocess.run([sys.executable, *command, "import", str(folder / "conversations.json")], check=True)
    args = [*command, *(["--rerank"] if "--rerank" in sys.argv else []), "serve"]
    async with stdio_client(StdioServerParameters(command=sys.executable, args=args, env=dict(os.environ))) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print("tools:", sorted(tool.name for tool in (await session.list_tools()).tools))

            async def call(name: str, **values) -> str:
                answer = await session.call_tool(name, values)
                assert not answer.isError, answer.content
                return answer.content[0].text if answer.content else ""

            await call("remember", session_id="s1", role="user", content="My dog Pepper is three.", created_at="2026-11-01")
            for query, expected in [("When is my train to Goa?", "14 March"), ("Can I eat a peanut sauce?", "allergic to peanuts"),
                                    ("How old is my dog?", "Pepper is three")]:
                found = await call("recall", query=query, max_tokens=300)
                print(f"\nrecall({query!r}):\n{found}")
                assert expected in found, f"{expected!r} is missing"


with TemporaryDirectory() as directory:
    asyncio.run(main(Path(directory)))
