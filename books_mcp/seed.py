"""Build and seed a file-backed SQLite catalog from the bundled data.

Usable as a library (``build_database``) or from the command line via
``python -m books_mcp seed --db catalog.db``. The default server path uses an
in-memory database, so materializing a file is only needed when you want to
inspect the catalog with ``sqlite3`` or point multiple processes at it.
"""

from __future__ import annotations

from pathlib import Path

from .db import BookDatabase, load_seed_books


def build_database(path: str | Path) -> BookDatabase:
    """Create (if needed) and seed a file-backed catalog at ``path``.

    Returns the open :class:`~books_mcp.db.BookDatabase`. If the catalog
    already contains rows it is left untouched.
    """
    db = BookDatabase.open_or_seed(path)
    return db


def main() -> int:  # pragma: no cover - thin CLI wrapper
    import argparse

    parser = argparse.ArgumentParser(description="Seed the books catalog SQLite file.")
    parser.add_argument("--db", default="catalog.db", help="Path to the SQLite file.")
    args = parser.parse_args()

    db = build_database(args.db)
    print(f"Seeded {db.count()} books into {args.db}")
    db.close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
