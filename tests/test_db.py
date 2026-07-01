"""Unit tests for the db module."""

import os
import tempfile
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest

from claude_detector.db import get_last_scan, init_db, is_scanned_within_24h, save_scan
from claude_detector.scanner import ScanResult


@pytest.fixture
def temp_db_path() -> Generator[str, None, None]:
    """Fixture to provide a path to a temporary SQLite database."""
    fd, temp_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    yield temp_path
    if os.path.exists(temp_path):
        os.remove(temp_path)


def test_db_init_and_operations(temp_db_path: str) -> None:
    """Tests initializing the db, saving scans, and fetching them."""
    init_db(temp_db_path)

    url = "https://archiveofourown.org/works/12345?view_full_work=true"
    result = ScanResult(
        work_id="12345",
        title="Test Title",
        author="Test Author",
        fandoms="Stranger Things",
        kudos=20,
        comments=5,
        hits=200,
        has_embed=True,
        instances_count=3,
        snippets=["Snippet 1", "Snippet 2"],
    )
    raw_html = "<html>test</html>"

    # Initially, no scans exist
    assert get_last_scan(temp_db_path, url) is None

    # Save scan and retrieve it
    save_scan(temp_db_path, url, result, raw_html)
    record = get_last_scan(temp_db_path, url)

    assert record is not None
    assert record.url == url
    assert record.tag_detected is True
    assert record.work_id == "12345"
    assert record.title == "Test Title"
    assert record.author == "Test Author"
    assert record.fandoms == "Stranger Things"
    assert record.kudos == 20
    assert record.comments == 5
    assert record.hits == 200
    assert record.instances_count == 3
    assert record.snippets == ["Snippet 1", "Snippet 2"]
    assert record.raw_html == raw_html

    # Check 24 hour caching logic
    scanned_within = is_scanned_within_24h(temp_db_path, url)
    assert scanned_within is not None
    assert scanned_within.id == record.id


def test_is_scanned_within_24h_expired(temp_db_path: str) -> None:
    """Tests 24-hour cache bypass logic with old timestamps."""
    init_db(temp_db_path)
    url = "https://archiveofourown.org/works/12345?view_full_work=true"
    result = ScanResult(
        work_id="12345",
        title="Test Title",
        author="Test Author",
        has_embed=False,
        instances_count=0,
        snippets=[],
    )

    # Save initial scan
    save_scan(temp_db_path, url, result, "<html></html>")

    # Manually back-date the timestamp in database to 25 hours ago
    import sqlite3

    old_time = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
    with sqlite3.connect(temp_db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE scans SET time_stamp = ? WHERE url = ?", (old_time, url))
        conn.commit()

    # The scan should now be considered expired
    assert is_scanned_within_24h(temp_db_path, url) is None


def test_is_scanned_within_24h_invalid_timestamp(temp_db_path: str) -> None:
    """Tests handling of invalid timestamp format in database."""
    init_db(temp_db_path)
    url = "https://archiveofourown.org/works/12345?view_full_work=true"
    result = ScanResult(
        work_id="12345",
        title="Test Title",
        author="Test Author",
        has_embed=False,
        instances_count=0,
        snippets=[],
    )

    save_scan(temp_db_path, url, result, "<html></html>")

    # Update with garbage timestamp
    import sqlite3

    with sqlite3.connect(temp_db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE scans SET time_stamp = ? WHERE url = ?", ("invalid-date", url))
        conn.commit()

    assert is_scanned_within_24h(temp_db_path, url) is None


def test_is_scanned_within_24h_no_scans(temp_db_path: str) -> None:
    """Tests checking is_scanned_within_24h on a URL with no scans."""
    init_db(temp_db_path)
    url = "https://archiveofourown.org/works/99999"
    assert is_scanned_within_24h(temp_db_path, url) is None


def test_is_scanned_within_24h_naive_datetime(temp_db_path: str) -> None:
    """Tests handling of naive datetime timestamp in database."""
    init_db(temp_db_path)
    url = "https://archiveofourown.org/works/12345?view_full_work=true"
    result = ScanResult(
        work_id="12345",
        title="Test Title",
        author="Test Author",
        has_embed=False,
        instances_count=0,
        snippets=[],
    )

    save_scan(temp_db_path, url, result, "<html></html>")

    # Update with naive timestamp (no offset)
    import sqlite3

    naive_time = datetime.now(UTC).replace(tzinfo=None).isoformat()
    with sqlite3.connect(temp_db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE scans SET time_stamp = ? WHERE url = ?", (naive_time, url))
        conn.commit()

    assert is_scanned_within_24h(temp_db_path, url) is not None


def test_get_last_scan_invalid_json(temp_db_path: str) -> None:
    """Tests get_last_scan handles invalid JSON in snippets column."""
    init_db(temp_db_path)
    url = "https://archiveofourown.org/works/12345?view_full_work=true"
    result = ScanResult(
        work_id="12345",
        title="Test Title",
        author="Test Author",
        has_embed=False,
        instances_count=0,
        snippets=[],
    )

    save_scan(temp_db_path, url, result, "<html></html>")

    # Update snippets column to invalid json
    import sqlite3

    with sqlite3.connect(temp_db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE scans SET snippets = ? WHERE url = ?", ("invalid-json", url))
        conn.commit()

    record = get_last_scan(temp_db_path, url)
    assert record is not None
    assert record.snippets == []


def test_get_last_scan_empty_snippets(temp_db_path: str) -> None:
    """Tests get_last_scan handles empty/NULL snippets column."""
    init_db(temp_db_path)
    url = "https://archiveofourown.org/works/12345?view_full_work=true"
    result = ScanResult(
        work_id="12345",
        title="Test Title",
        author="Test Author",
        has_embed=False,
        instances_count=0,
        snippets=[],
    )

    save_scan(temp_db_path, url, result, "<html></html>")

    # Update snippets column to empty string
    import sqlite3

    with sqlite3.connect(temp_db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE scans SET snippets = ? WHERE url = ?", ("", url))
        conn.commit()

    record = get_last_scan(temp_db_path, url)
    assert record is not None
    assert record.snippets == []


def test_db_migration_older_schema(temp_db_path: str) -> None:
    """Tests that init_db migrates an older schema missing the fandoms column."""
    # Manually create table with old schema (no fandoms column)
    import sqlite3

    with sqlite3.connect(temp_db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE scans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL,
                tag_detected BOOLEAN NOT NULL,
                time_stamp TEXT NOT NULL,
                raw_html TEXT NOT NULL,
                work_id TEXT,
                title TEXT,
                author TEXT,
                instances_count INTEGER,
                snippets TEXT
            )
            """
        )
        conn.commit()

    # Call init_db which should run the migration ALTER TABLE ADD COLUMN fandoms
    init_db(temp_db_path)

    # Try inserting and loading a record with fandoms
    url = "https://archiveofourown.org/works/123"
    res = ScanResult(
        work_id="123",
        title="Title",
        author="Author",
        fandoms="Fandom A",
        kudos=10,
        comments=1,
        hits=100,
        has_embed=False,
        instances_count=0,
        snippets=[],
    )
    save_scan(temp_db_path, url, res, "<html></html>")

    record = get_last_scan(temp_db_path, url)
    assert record is not None
    assert record.fandoms == "Fandom A"
    assert record.kudos == 10
    assert record.comments == 1
    assert record.hits == 100
