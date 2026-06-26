"""books_mcp: a clean Model Context Protocol server over a SQLite books catalog.

Modules:
    db      typed SQLite data-access layer (independent of MCP)
    seed    build/seed a file-backed catalog from bundled public-domain data
    server  the FastMCP server and its tools
"""

from __future__ import annotations

__version__ = "0.1.0"

__all__ = ["__version__"]
