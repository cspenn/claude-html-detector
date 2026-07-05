"""Unit tests for the report generator module."""

import os
import tempfile
from pathlib import Path

import pytest

from claude_detector.db import init_db, save_scan
from claude_detector.report import generate_html_report
from claude_detector.scanner import ScanResult


def test_generate_html_report_file_not_found() -> None:
    """Tests generating report with non-existent database raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        generate_html_report("non_existent_db.db", "report.html")


def test_generate_html_report_success() -> None:
    """Tests generating report successfully from a mock database."""
    fd_db, temp_db = tempfile.mkstemp(suffix=".db")
    fd_html, temp_html = tempfile.mkstemp(suffix=".html")
    os.close(fd_db)
    os.close(fd_html)

    try:
        init_db(temp_db)
        # Save a mock scan
        res = ScanResult(
            work_id="11111",
            title="Work Title One",
            author="Author One",
            fandoms="Stranger Things, Marvel",
            kudos=50,
            comments=10,
            hits=500,
            has_embed=True,
            instances_count=5,
            snippets=["First snippet", "Second snippet"],
            detected_tools=["Claude"],
        )
        save_scan(
            temp_db,
            "https://archiveofourown.org/works/11111",
            res,
            "<html></html>",
        )

        generate_html_report(temp_db, temp_html)

        assert os.path.exists(temp_html)
        report_content = Path(temp_html).read_text(encoding="utf-8")
        assert "AO3 AI Formatting Detector" in report_content
        assert "Work Title One" in report_content
        assert "Author One" in report_content
        assert "Stranger Things, Marvel" in report_content
        assert "Performance Comparison" in report_content
        assert "50.0" in report_content  # Flagged kudos median
        assert "500" in report_content  # Flagged hits total
        assert "Detections by AI Tool" in report_content
        assert "Claude" in report_content
    finally:
        if os.path.exists(temp_db):
            os.remove(temp_db)
        if os.path.exists(temp_html):
            os.remove(temp_html)


def test_generate_html_report_empty_and_clean() -> None:
    """Tests report generation with empty/clean works and invalid json."""
    fd_db, temp_db = tempfile.mkstemp(suffix=".db")
    fd_html, temp_html = tempfile.mkstemp(suffix=".html")
    os.close(fd_db)
    os.close(fd_html)

    try:
        init_db(temp_db)
        # Save a clean work with empty snippets (covers 48->46, 57->56, 67->73, 103, 125)
        res_clean = ScanResult(
            work_id="22222",
            title="Clean Work Title",
            author="Clean Author",
            fandoms="Stranger Things",
            kudos=20,
            comments=4,
            hits=200,
            has_embed=False,
            instances_count=0,
            snippets=[],
        )
        save_scan(
            temp_db,
            "https://archiveofourown.org/works/22222",
            res_clean,
            "<html></html>",
        )

        # Save a work and corrupt its snippets to cause JSONDecodeError (covers 70-71)
        res_corrupt = ScanResult(
            work_id="33333",
            title="Corrupt Snippets Title",
            author="Corrupt Author",
            fandoms="Marvel",
            has_embed=False,
            instances_count=0,
            snippets=[],
        )
        save_scan(
            temp_db,
            "https://archiveofourown.org/works/33333",
            res_corrupt,
            "<html></html>",
        )

        # Update snippets column to invalid json and empty string for clean work
        import sqlite3

        with sqlite3.connect(temp_db) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE scans SET snippets = ? WHERE work_id = ?",
                ("invalid-json", "33333"),
            )
            cursor.execute(
                "UPDATE scans SET snippets = ? WHERE work_id = ?",
                ("", "22222"),
            )
            conn.commit()

        generate_html_report(temp_db, temp_html)

        assert os.path.exists(temp_html)
        report_content = Path(temp_html).read_text(encoding="utf-8")
        assert "Clean Work Title" in report_content
        assert "No flagged fandoms found" in report_content
        assert "No flagged authors found" in report_content
        assert "No AI tools detected" in report_content
        assert "10.0" in report_content  # Clean kudos median
    finally:
        if os.path.exists(temp_db):
            os.remove(temp_db)
        if os.path.exists(temp_html):
            os.remove(temp_html)


def test_generate_html_report_multi_tool_breakdown() -> None:
    """Tests that the report aggregates and renders more than one AI tool."""
    fd_db, temp_db = tempfile.mkstemp(suffix=".db")
    fd_html, temp_html = tempfile.mkstemp(suffix=".html")
    os.close(fd_db)
    os.close(fd_html)

    try:
        init_db(temp_db)
        res_claude = ScanResult(
            work_id="44444",
            title="Claude Work",
            author="Author Four",
            has_embed=True,
            instances_count=1,
            snippets=["snippet"],
            detected_tools=["Claude"],
        )
        save_scan(temp_db, "https://archiveofourown.org/works/44444", res_claude, "<html></html>")

        res_deepseek = ScanResult(
            work_id="55555",
            title="DeepSeek Work",
            author="Author Five",
            has_embed=True,
            instances_count=1,
            snippets=["snippet"],
            detected_tools=["DeepSeek"],
        )
        save_scan(temp_db, "https://archiveofourown.org/works/55555", res_deepseek, "<html></html>")

        generate_html_report(temp_db, temp_html)

        report_content = Path(temp_html).read_text(encoding="utf-8")
        assert "Claude Work" in report_content
        assert "DeepSeek Work" in report_content
        assert "Detections by AI Tool" in report_content
    finally:
        if os.path.exists(temp_db):
            os.remove(temp_db)
        if os.path.exists(temp_html):
            os.remove(temp_html)
