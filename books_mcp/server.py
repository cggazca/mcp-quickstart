"""MCP server exposing a public-domain books catalog as well-typed tools.

Design notes (the patterns this repo is meant to demonstrate):

* **Each tool does one clear thing** with a verb-y name an LLM can reason about.
* **Docstrings are the contract.** FastMCP turns the function signature into the
  tool's input schema and the docstring into its description, so both are
  written for a model reader: what it does, each argument, and what comes back.
* **Inputs are validated and bounded.** Limits are clamped, genres are checked
  against the catalog, and bad input raises a clear, actionable ``ValueError``
  (surfaced to the client as a tool error) instead of returning silent garbage.
* **Outputs are plain JSON-serializable dicts**, never ORM/row objects.

Run it with ``python -m books_mcp`` (stdio transport, ready for Claude Desktop
or any MCP client). The data layer lives in :mod:`books_mcp.db`.
"""

from __future__ import annotations

import os

from mcp.server.fastmcp import FastMCP

from .db import MAX_LIMIT, BookDatabase, books_to_dicts

mcp = FastMCP("books-catalog")


def get_database() -> BookDatabase:
    """Build the catalog from the environment.

    ``BOOKS_DB_PATH`` selects a file-backed catalog (seeded on first use);
    unset, an in-memory catalog is built fresh from the bundled seed data.
    """
    db_path = os.environ.get("BOOKS_DB_PATH")
    if db_path:
        return BookDatabase.open_or_seed(db_path)
    return BookDatabase.in_memory_seeded()


# Module-level catalog. Tests may replace this attribute with their own
# BookDatabase; tools resolve it at call time via the module global.
DB: BookDatabase = get_database()


# --------------------------------------------------------------------------- #
# Validation helpers
# --------------------------------------------------------------------------- #
def _clamp_limit(limit: int) -> int:
    if not isinstance(limit, int) or isinstance(limit, bool):
        raise ValueError("limit must be an integer.")
    if limit < 1:
        raise ValueError("limit must be at least 1.")
    return min(limit, MAX_LIMIT)


def _resolve_genre(genre: str) -> str:
    """Match ``genre`` case-insensitively to a real catalog genre or raise."""
    available = DB.genres()
    for known in available:
        if known.casefold() == genre.strip().casefold():
            return known
    raise ValueError(
        f"Unknown genre {genre!r}. Available genres: {', '.join(available)}."
    )


# --------------------------------------------------------------------------- #
# Tools
# --------------------------------------------------------------------------- #
@mcp.tool()
def search_books(query: str, limit: int = 10) -> list[dict]:
    """Search the catalog by a keyword in the title or author.

    Args:
        query: Free-text keyword; matched as a case-insensitive substring
            against both title and author (e.g. "twain", "sherlock", "war").
        limit: Maximum number of results to return (1-100, default 10).
            Results are ordered by rating (desc) then title.

    Returns:
        A list of book records, each a dict with id, title, author, year,
        genre, pages, language, and rating. Empty if nothing matches.
    """
    if not query or not query.strip():
        raise ValueError("query must be a non-empty string.")
    return books_to_dicts(DB.search(query, limit=_clamp_limit(limit)))


@mcp.tool()
def get_book(book_id: int) -> dict:
    """Fetch a single book by its numeric id.

    Args:
        book_id: The book's unique integer id (1-based, as returned by other
            tools).

    Returns:
        The full book record as a dict.

    Raises:
        ValueError: If no book has that id (message includes the valid range).
    """
    if not isinstance(book_id, int) or isinstance(book_id, bool):
        raise ValueError("book_id must be an integer.")
    book = DB.get(book_id)
    if book is None:
        total = DB.count()
        raise ValueError(
            f"No book with id {book_id}. Valid ids are 1..{total}."
        )
    return book.to_dict()


@mcp.tool()
def find_books_by_genre(
    genre: str,
    year_from: int | None = None,
    year_to: int | None = None,
    limit: int = 20,
) -> list[dict]:
    """List books in a genre, optionally filtered by publication-year range.

    Args:
        genre: Genre name, matched case-insensitively against the catalog's
            genres (e.g. "Gothic", "Adventure", "ScienceFiction"). Unknown
            genres raise an error listing the valid options.
        year_from: Optional inclusive lower bound on publication year.
        year_to: Optional inclusive upper bound on publication year.
        limit: Maximum number of results (1-100, default 20). Ordered by year.

    Returns:
        A list of matching book records (possibly empty).

    Raises:
        ValueError: If the genre is unknown or the year range is invalid.
    """
    resolved = _resolve_genre(genre)
    if year_from is not None and year_to is not None and year_from > year_to:
        raise ValueError(
            f"Invalid year range: year_from ({year_from}) is after year_to ({year_to})."
        )
    books = DB.by_genre(
        resolved, year_from=year_from, year_to=year_to, limit=_clamp_limit(limit)
    )
    return books_to_dicts(books)


@mcp.tool()
def top_rated_books(limit: int = 5, genre: str | None = None) -> list[dict]:
    """Return the highest-rated books, optionally within a single genre.

    Args:
        limit: How many books to return (1-100, default 5).
        genre: Optional genre to restrict to (case-insensitive). Unknown
            genres raise an error listing the valid options.

    Returns:
        A list of book records ordered by rating (desc), highest first.
    """
    resolved = _resolve_genre(genre) if genre is not None else None
    return books_to_dicts(DB.top_rated(limit=_clamp_limit(limit), genre=resolved))


@mcp.tool()
def catalog_stats() -> dict:
    """Summarize the whole catalog.

    Returns:
        A dict with: total_books, total_authors, genres (genre -> count),
        year_range ([earliest, latest]), avg_pages, and avg_rating.
    """
    return DB.stats()


# Tool names registered above, exposed for the smoke test / docs.
TOOL_NAMES = (
    "search_books",
    "get_book",
    "find_books_by_genre",
    "top_rated_books",
    "catalog_stats",
)


def run() -> None:
    """Start the MCP server over stdio (the default MCP transport)."""
    mcp.run(transport="stdio")
