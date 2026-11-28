"""Smoke test: connect to the MCP server and list its tools.

    python smoke_test.py                                         # local
    python smoke_test.py https://x.vercel.app/mcp                # listing only
    python smoke_test.py https://x.vercel.app/mcp KEY PASSWORD --call

Listing tools needs no credentials. Pass your own Leopards API key and
password plus --call to additionally run the read-only get_all_cities tool.
"""

import asyncio
import sys

from fastmcp import Client


async def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    url = args[0] if args else "http://127.0.0.1:8000/mcp"
    auth = f"{args[1]}:{args[2]}" if len(args) > 2 else None

    # A plain string is sent as `Authorization: Bearer <key>:<password>`,
    # which this server splits and forwards to Leopards.
    async with Client(url, auth=auth) as client:
        tools = await client.list_tools()
        print(f"Connected to {url} -- {len(tools)} tools:")
        for tool in tools:
            summary = (tool.description or "").strip().splitlines()[0]
            print(f"  {tool.name:34} {summary}")

        if "--call" in sys.argv:
            print("\nCalling get_all_cities...")
            result = await client.call_tool("get_all_cities", {})
            cities = (result.data or {}).get("city_list") or []
            print(f"{len(cities)} cities, e.g. {cities[:3]}")


if __name__ == "__main__":
    asyncio.run(main())
