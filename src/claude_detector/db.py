"""Database module for archiving scans and managing 24h caching."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from claude_detector.scanner import ScanResult


class ScanRecord(BaseModel):
    """Represents a database record of a work scan."""

    model_config = ConfigDict(extra="forbid")

    id: int
    url: str
    tag_detected: bool
    time_stamp: str
    raw_html: str
    work_id: str | None = None
    title: str | None = None
    author: str | None = None
    fandoms: str | None = None
    kudos: int | None = None
    comments: int | None = None
    hits: int | None = None
    instances_count: int | None = None
    snippets: list[str] = []
    detected_tools: list[str] = []


def init_db(db_path: str | Path) -> None:
    """Initialize the SQLite database schema if it does not exist.

    Args:
        db_path: Path to the SQLite database file.
    """
    db_path = Path(db_path)
    # Ensure parent directories exist
    db_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS scans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL,
                tag_detected BOOLEAN NOT NULL,
                time_stamp TEXT NOT NULL,
                raw_html TEXT NOT NULL,
                work_id TEXT,
                title TEXT,
                author TEXT,
                fandoms TEXT,
                kudos INTEGER,
                comments INTEGER,
                hits INTEGER,
                instances_count INTEGER,
                snippets TEXT,
                detected_tools TEXT
            )
            """
        )
        # Lightweight migrations to add new columns if database pre-exists
        text_columns = {"fandoms", "detected_tools"}
        for col in ["fandoms", "kudos", "comments", "hits", "detected_tools"]:
            try:
                col_type = "TEXT" if col in text_columns else "INTEGER"
                cursor.execute(f"ALTER TABLE scans ADD COLUMN {col} {col_type}")
                conn.commit()
            except sqlite3.OperationalError:
                # Column already exists
                pass

        # Create an index on url for faster check lookup
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_scans_url ON scans(url)")
        conn.commit()


def _parse_json_list(raw: str | None) -> list[str]:
    """Parse a JSON-encoded list column value, tolerating missing/invalid data.

    Args:
        raw: The raw JSON string stored in the database, or None.

    Returns:
        The decoded list of strings, or an empty list if raw is falsy or invalid.
    """
    if not raw:
        return []
    try:
        parsed: list[str] = json.loads(raw)
    except json.JSONDecodeError:
        return []
    else:
        return parsed


def get_last_scan(db_path: str | Path, url: str) -> ScanRecord | None:
    """Retrieve the most recent scan record for a given work URL.

    Args:
        db_path: Path to the SQLite database file.
        url: The normalized work URL to check.

    Returns:
        The latest ScanRecord, or None if no record exists.
    """
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, url, tag_detected, time_stamp, raw_html,
                   work_id, title, author, fandoms, kudos, comments, hits,
                   instances_count, snippets, detected_tools
            FROM scans
            WHERE url = ?
            ORDER BY datetime(time_stamp) DESC
            LIMIT 1
            """,
            (url,),
        )
        row = cursor.fetchone()
        if not row:
            return None

        return ScanRecord(
            id=row["id"],
            url=row["url"],
            tag_detected=bool(row["tag_detected"]),
            time_stamp=row["time_stamp"],
            raw_html=row["raw_html"],
            work_id=row["work_id"],
            title=row["title"],
            author=row["author"],
            fandoms=row["fandoms"],
            kudos=row["kudos"],
            comments=row["comments"],
            hits=row["hits"],
            instances_count=row["instances_count"],
            snippets=_parse_json_list(row["snippets"]),
            detected_tools=_parse_json_list(row["detected_tools"]),
        )


def save_scan(db_path: str | Path, url: str, result: ScanResult, raw_html: str) -> None:
    """Save a scan result and its raw html page to the SQLite database.

    Args:
        db_path: Path to the SQLite database file.
        url: The scanned URL.
        result: The ScanResult parsed model.
        raw_html: The fetched raw HTML content of the work.
    """
    timestamp_utc = datetime.now(UTC).isoformat()
    snippets_str = json.dumps(result.snippets)
    detected_tools_str = json.dumps(sorted(result.detected_tools))

    with sqlite3.connect(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO scans (
                url, tag_detected, time_stamp, raw_html,
                work_id, title, author, fandoms, kudos, comments, hits,
                instances_count, snippets, detected_tools
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                url,
                result.has_embed,
                timestamp_utc,
                raw_html,
                result.work_id,
                result.title,
                result.author,
                result.fandoms,
                result.kudos,
                result.comments,
                result.hits,
                result.instances_count,
                snippets_str,
                detected_tools_str,
            ),
        )
        conn.commit()


def is_scanned_within_24h(db_path: str | Path, url: str) -> ScanRecord | None:
    """Check if a URL has a scan record created within the last 24 hours.

    Args:
        db_path: Path to the SQLite database file.
        url: The work URL to check.

    Returns:
        The matching ScanRecord if it was scanned within 24h, otherwise None.
    """
    record = get_last_scan(db_path, url)
    if not record:
        return None

    try:
        scan_time = datetime.fromisoformat(record.time_stamp)
        # Handle cases where timestamp might not have offset (though ISO format with timezone does)
        if scan_time.tzinfo is None:
            scan_time = scan_time.replace(tzinfo=UTC)
        current_time = datetime.now(UTC)
        delta = current_time - scan_time
        if delta.total_seconds() < 24 * 3600:
            return record
    except ValueError:
        return None

    return None


def get_scan_ids(db_path: str | Path) -> list[tuple[int, bool]]:
    """Fetch all scan row ids and their current detection flag.

    Materializes the full id list up front (rather than a streaming cursor)
    so that per-row updates can safely run afterward on the same connection
    without holding a read cursor open across a write, which SQLite's
    default rollback-journal mode would reject with "database is locked".

    Args:
        db_path: Path to the SQLite database file.

    Returns:
        A list of (id, tag_detected) tuples for every row in the table.
    """
    with sqlite3.connect(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, tag_detected FROM scans")
        return [(row[0], bool(row[1])) for row in cursor.fetchall()]


def get_raw_html(db_path: str | Path, scan_id: int) -> tuple[str | None, str] | None:
    """Fetch the work_id and raw HTML for a single scan row.

    Args:
        db_path: Path to the SQLite database file.
        scan_id: The primary key of the scan row to fetch.

    Returns:
        A tuple of (work_id, raw_html), or None if the row does not exist.
    """
    with sqlite3.connect(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT work_id, raw_html FROM scans WHERE id = ?", (scan_id,))
        row = cursor.fetchone()
        if not row:
            return None
        return row[0], row[1]


def update_scan_detection(db_path: str | Path, scan_id: int, result: ScanResult) -> None:
    """Update the stored detection outcome for an existing scan row.

    Only the detection-related columns are updated; raw_html and the AO3
    metadata columns (title, author, fandoms, kudos, comments, hits) are
    left untouched.

    Args:
        db_path: Path to the SQLite database file.
        scan_id: The primary key of the scan row to update.
        result: The freshly computed ScanResult to persist.
    """
    snippets_str = json.dumps(result.snippets)
    detected_tools_str = json.dumps(sorted(result.detected_tools))

    with sqlite3.connect(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE scans
            SET tag_detected = ?, instances_count = ?, snippets = ?, detected_tools = ?
            WHERE id = ?
            """,
            (
                result.has_embed,
                result.instances_count,
                snippets_str,
                detected_tools_str,
                scan_id,
            ),
        )
        conn.commit()
