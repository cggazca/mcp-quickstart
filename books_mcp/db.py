"""Typed SQLite data-access layer for the books catalog.

This module is deliberately independent of MCP: it is a plain, testable data
layer that the server's tools call. All queries are parameterized, all inputs
are bounded, and every method returns typed :class:`Book` objects (or plain
dicts for aggregates). The catalog is a small set of public-domain classics,
authored as seed data for this repository.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from importlib import resources
from pathlib import Path

# Defensive upper bound so a tool call can never ask for an unbounded scan.
MAX_LIMIT = 100


@dataclass(frozen=True)
class Book:
    """One catalog entry."""

    id: int
    title: str
    author: str
    year: int
    genre: str
    pages: int
    language: str
    rating: float

    def to_dict(self) -> dict:
        """Return a JSON-serializable dict (what MCP tools hand back)."""
        return asdict(self)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    title    TEXT    NOT NULL,
    author   TEXT    NOT NULL,
    year     INTEGER NOT NULL,
    genre    TEXT    NOT NULL,
    pages    INTEGER NOT NULL,
    language TEXT    NOT NULL,
    rating   REAL    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_books_genre  ON books(genre);
CREATE INDEX IF NOT EXISTS idx_books_author ON books(author);
"""


def load_seed_books() -> list[dict]:
    """Load the bundled public-domain seed records from ``data/books.json``."""
    raw = resources.files("books_mcp.data").joinpath("books.json").read_text(encoding="utf-8")
    return json.loads(raw)


class BookDatabase:
    """A thin, typed wrapper around a SQLite catalog connection.

    A single connection is held for the lifetime of the instance (fine for a
    local, single-process MCP server). Pass ``":memory:"`` for an ephemeral
    database (used by tests) or a filesystem path to persist.
    """

    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)

    # ----- construction helpers ----------------------------------------- #
    @classmethod
    def in_memory_seeded(cls) -> "BookDatabase":
        """Build an in-memory catalog seeded from the bundled data."""
        db = cls(":memory:")
        db.seed(load_seed_books())
        return db

    @classmethod
    def open_or_seed(cls, path: str | Path) -> "BookDatabase":
        """Open a file-backed catalog, seeding it once if it is empty."""
        db = cls(path)
        if db.count() == 0:
            db.seed(load_seed_books())
        return db

    # ----- writes -------------------------------------------------------- #
    def seed(self, books: Iterable[dict]) -> int:
        """Insert seed rows. Returns the number inserted. Idempotent-safe to
        call only on an empty table (callers gate on :meth:`count`)."""
        rows = [
            (b["title"], b["author"], int(b["year"]), b["genre"],
             int(b["pages"]), b["language"], float(b["rating"]))
            for b in books
        ]
        with self._conn:
            self._conn.executemany(
                "INSERT INTO books (title, author, year, genre, pages, language, rating)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return len(rows)

    # ----- reads --------------------------------------------------------- #
    def count(self) -> int:
        """Total number of books."""
        return int(self._conn.execute("SELECT COUNT(*) FROM books").fetchone()[0])

    def genres(self) -> list[str]:
        """Sorted list of distinct genres present in the catalog."""
        cur = self._conn.execute("SELECT DISTINCT genre FROM books ORDER BY genre")
        return [r[0] for r in cur.fetchall()]

    def get(self, book_id: int) -> Book | None:
        """Return the book with ``book_id``, or ``None`` if absent."""
        row = self._conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
        return self._to_book(row) if row else None

    def search(self, query: str, limit: int = 10) -> list[Book]:
        """Case-insensitive substring search over title and author."""
        like = f"%{query.strip()}%"
        cur = self._conn.execute(
            "SELECT * FROM books WHERE title LIKE ? COLLATE NOCASE"
            " OR author LIKE ? COLLATE NOCASE"
            " ORDER BY rating DESC, title ASC LIMIT ?",
            (like, like, limit),
        )
        return [self._to_book(r) for r in cur.fetchall()]

    def by_genre(
        self,
        genre: str,
        *,
        year_from: int | None = None,
        year_to: int | None = None,
        limit: int = 20,
    ) -> list[Book]:
        """Books in ``genre`` (exact, case-insensitive), optionally year-bounded."""
        clauses = ["genre = ? COLLATE NOCASE"]
        params: list[object] = [genre]
        if year_from is not None:
            clauses.append("year >= ?")
            params.append(year_from)
        if year_to is not None:
            clauses.append("year <= ?")
            params.append(year_to)
        params.append(limit)
        sql = (
            f"SELECT * FROM books WHERE {' AND '.join(clauses)}"
            " ORDER BY year ASC, title ASC LIMIT ?"
        )
        return [self._to_book(r) for r in self._conn.execute(sql, params).fetchall()]

    def top_rated(self, limit: int = 5, genre: str | None = None) -> list[Book]:
        """Highest-rated books, optionally restricted to one genre."""
        if genre is not None:
            cur = self._conn.execute(
                "SELECT * FROM books WHERE genre = ? COLLATE NOCASE"
                " ORDER BY rating DESC, title ASC LIMIT ?",
                (genre, limit),
            )
        else:
            cur = self._conn.execute(
                "SELECT * FROM books ORDER BY rating DESC, title ASC LIMIT ?",
                (limit,),
            )
        return [self._to_book(r) for r in cur.fetchall()]

    def stats(self) -> dict:
        """Aggregate catalog statistics for the ``catalog_stats`` tool."""
        total = self.count()
        if total == 0:
            return {
                "total_books": 0, "total_authors": 0, "genres": {},
                "year_range": None, "avg_pages": 0.0, "avg_rating": 0.0,
            }
        authors = int(self._conn.execute("SELECT COUNT(DISTINCT author) FROM books").fetchone()[0])
        genre_rows = self._conn.execute(
            "SELECT genre, COUNT(*) c FROM books GROUP BY genre ORDER BY c DESC, genre ASC"
        ).fetchall()
        min_year, max_year, avg_pages, avg_rating = self._conn.execute(
            "SELECT MIN(year), MAX(year), AVG(pages), AVG(rating) FROM books"
        ).fetchone()
        return {
            "total_books": total,
            "total_authors": authors,
            "genres": {r["genre"]: r["c"] for r in genre_rows},
            "year_range": [int(min_year), int(max_year)],
            "avg_pages": round(float(avg_pages), 1),
            "avg_rating": round(float(avg_rating), 2),
        }

    # ----- internals ----------------------------------------------------- #
    @staticmethod
    def _to_book(row: sqlite3.Row) -> Book:
        return Book(
            id=row["id"],
            title=row["title"],
            author=row["author"],
            year=row["year"],
            genre=row["genre"],
            pages=row["pages"],
            language=row["language"],
            rating=row["rating"],
        )

    def close(self) -> None:
        """Close the underlying connection."""
        self._conn.close()


def books_to_dicts(books: Sequence[Book]) -> list[dict]:
    """Convenience: turn a sequence of :class:`Book` into JSON-ready dicts."""
    return [b.to_dict() for b in books]
