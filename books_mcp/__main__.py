"""Command-line entry point for the books MCP server.

Usage:
    python -m books_mcp                 # run the server (stdio transport)
    python -m books_mcp serve           # same as above
    python -m books_mcp list-tools      # smoke test: list tools, no client needed
    python -m books_mcp seed --db PATH   # materialize a file-backed catalog
"""

from __future__ import annotations

import asyncio
import sys


def _list_tools() -> int:
    """Print every registered tool and its description without a live client.

    This is the project's smoke test: it imports the server, asks FastMCP for
    its tool list, and prints it. If the tools or their schemas are broken,
    this fails loudly.
    """
    from . import server

    tools = asyncio.run(server.mcp.list_tools())
    print(f"books-catalog MCP server exposes {len(tools)} tools "
          f"(catalog: {server.DB.count()} books):\n")
    for tool in tools:
        summary = (tool.description or "").strip().splitlines()
        first_line = summary[0] if summary else ""
        params = list((tool.inputSchema or {}).get("properties", {}).keys())
        print(f"  - {tool.name}({', '.join(params)})")
        print(f"      {first_line}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[0] if argv else "serve"

    if command in ("serve", ""):
        from . import server

        server.run()
        return 0
    if command == "list-tools":
        return _list_tools()
    if command == "seed":
        from .seed import main as seed_main

        sys.argv = ["books_mcp.seed", *argv[1:]]
        return seed_main()

    print(f"Unknown command {command!r}. Use: serve | list-tools | seed", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
