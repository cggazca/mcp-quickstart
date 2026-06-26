"""Tests for the typed SQLite data-access layer (no MCP involved)."""

from __future__ import annotations

import pytest

from books_mcp.db import BookDatabase, load_seed_books


@pytest.fixture()
def db() -> BookDatabase:
    database = BookDatabase.in_memory_seeded()
    yield database
    database.close()


def test_seed_loads_all_records(db: BookDatabase):
    assert db.count() == len(load_seed_books())
    assert db.count() >= 20


def test_get_returns_typed_book_or_none(db: BookDatabase):
    book = db.get(1)
    assert book is not None
    assert book.id == 1
    assert isinstance(book.title, str)
    assert db.get(99999) is None


def test_search_matches_title_and_author(db: BookDatabase):
    by_author = db.search("twain")
    assert by_author, "expected matches for 'twain'"
    assert all("twain" in b.author.lower() or "twain" in b.title.lower() for b in by_author)

    by_title = db.search("sherlock")
    assert any("sherlock" in b.title.lower() for b in by_title)


def test_search_limit_is_respected(db: BookDatabase):
    assert len(db.search("the", limit=3)) <= 3


def test_by_genre_with_year_bounds(db: BookDatabase):
    gothic = db.by_genre("Gothic")
    assert gothic and all(b.genre == "Gothic" for b in gothic)

    bounded = db.by_genre("Gothic", year_from=1840, year_to=1860)
    assert all(1840 <= b.year <= 1860 for b in bounded)
    assert len(bounded) <= len(gothic)


def test_genre_match_is_case_insensitive(db: BookDatabase):
    assert db.by_genre("gothic") and db.by_genre("GOTHIC")


def test_top_rated_is_sorted_desc(db: BookDatabase):
    top = db.top_rated(limit=5)
    ratings = [b.rating for b in top]
    assert ratings == sorted(ratings, reverse=True)


def test_stats_shape(db: BookDatabase):
    stats = db.stats()
    assert stats["total_books"] == db.count()
    assert stats["total_authors"] >= 1
    assert isinstance(stats["genres"], dict)
    assert len(stats["year_range"]) == 2
    assert stats["year_range"][0] <= stats["year_range"][1]
    assert stats["avg_pages"] > 0
