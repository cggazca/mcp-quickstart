"""Tests for the MCP tools: behavior, validation, and registration.

These exercise the tool functions directly (FastMCP's ``@tool`` decorator
returns the original callable) and also verify the server advertises the tools
with proper schemas via ``list_tools()`` -- the same path an MCP client uses.
"""

from __future__ import annotations

import asyncio

import pytest

from books_mcp import server
from books_mcp.db import BookDatabase


@pytest.fixture(autouse=True)
def fresh_catalog():
    """Give every test a clean in-memory catalog via the module global."""
    original = server.DB
    server.DB = BookDatabase.in_memory_seeded()
    yield
    server.DB.close()
    server.DB = original


def test_search_books_returns_dicts():
    results = server.search_books("verne")
    assert results and isinstance(results[0], dict)
    assert all("verne" in r["author"].lower() for r in results)


def test_search_books_rejects_empty_query():
    with pytest.raises(ValueError):
        server.search_books("   ")


def test_search_books_clamps_limit():
    # Asking for more than MAX_LIMIT must not raise and must stay bounded.
    results = server.search_books("the", limit=10_000)
    assert len(results) <= server.DB.count()


def test_search_books_rejects_bad_limit():
    with pytest.raises(ValueError):
        server.search_books("the", limit=0)


def test_get_book_found_and_not_found():
    book = server.get_book(1)
    assert book["id"] == 1
    with pytest.raises(ValueError) as exc:
        server.get_book(10_000)
    assert "Valid ids" in str(exc.value)


def test_find_books_by_genre_unknown_lists_options():
    with pytest.raises(ValueError) as exc:
        server.find_books_by_genre("Cyberpunk")
    assert "Available genres" in str(exc.value)


def test_find_books_by_genre_rejects_inverted_year_range():
    with pytest.raises(ValueError):
        server.find_books_by_genre("Gothic", year_from=1900, year_to=1800)


def test_find_books_by_genre_happy_path():
    results = server.find_books_by_genre("Adventure", year_from=1840, year_to=1890)
    assert results
    assert all(r["genre"] == "Adventure" and 1840 <= r["year"] <= 1890 for r in results)


def test_top_rated_books_and_genre_filter():
    top = server.top_rated_books(limit=3)
    assert len(top) == 3
    ratings = [b["rating"] for b in top]
    assert ratings == sorted(ratings, reverse=True)

    gothic_top = server.top_rated_books(limit=3, genre="gothic")
    assert all(b["genre"] == "Gothic" for b in gothic_top)


def test_catalog_stats():
    stats = server.catalog_stats()
    assert stats["total_books"] == server.DB.count()
    assert "genres" in stats


def test_list_tools_advertises_all_with_schemas():
    tools = asyncio.run(server.mcp.list_tools())
    names = {t.name for t in tools}
    assert names == set(server.TOOL_NAMES)
    for tool in tools:
        # Every tool must carry a description and an input schema.
        assert tool.description and tool.description.strip()
        assert tool.inputSchema and tool.inputSchema.get("type") == "object"
