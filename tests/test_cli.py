from collections.abc import Generator
from unittest.mock import MagicMock, patch

import pytest
import structlog
from typer.testing import CliRunner

from claude_detector.cli import app
from claude_detector.scanner import ScanResult
from claude_detector.scraper import RateLimitError, ScraperError

runner = CliRunner()


@pytest.fixture(autouse=True)
def mock_db_ops() -> Generator[tuple[MagicMock, MagicMock, MagicMock], None, None]:
    """Autouse fixture to mock database operations in CLI tests."""
    with (
        patch("claude_detector.cli.init_db") as mock_init,
        patch("claude_detector.cli.is_scanned_within_24h", return_value=None) as mock_check,
        patch("claude_detector.cli.save_scan") as mock_save,
    ):
        yield mock_init, mock_check, mock_save


@patch("claude_detector.cli.fetch_url")
@patch("claude_detector.cli.scan_work_html")
def test_scan_single_work_success(
    mock_scan: MagicMock,
    mock_fetch: MagicMock,
) -> None:
    """Tests scanning a single work URL successfully."""
    mock_fetch.return_value = (200, "<html>Work HTML</html>")
    mock_scan.return_value = ScanResult(
        work_id="81457401",
        title="Test Work",
        author="Test Author",
        has_embed=True,
        instances_count=5,
        snippets=["Snippet 1", "Snippet 2"],
    )

    result = runner.invoke(
        app,
        ["scan", "https://archiveofourown.org/works/81457401", "--show-snippets"],
    )

    assert result.exit_code == 0
    assert "URL identified as a specific AO3 work" in result.stdout
    assert "81457401" in result.stdout
    assert "Test Work" in result.stdout
    assert "Test Author" in result.stdout
    assert "YES" in result.stdout
    assert "Snippet 1" in result.stdout


@patch("claude_detector.cli.fetch_url")
def test_scan_single_work_rate_limit(mock_fetch: MagicMock) -> None:
    """Tests that a rate limit error exits the CLI with code 1."""
    mock_fetch.side_effect = RateLimitError("Rate limit hit")

    result = runner.invoke(app, ["scan", "https://archiveofourown.org/works/81457401"])

    assert result.exit_code == 1
    assert "Rate Limit Error" in result.stdout


@patch("claude_detector.cli.fetch_url")
def test_scan_single_work_scraper_error(mock_fetch: MagicMock) -> None:
    """Tests that a scraper error exits the CLI with code 1."""
    mock_fetch.side_effect = ScraperError("HTTP 500")

    result = runner.invoke(app, ["scan", "https://archiveofourown.org/works/81457401"])

    assert result.exit_code == 1
    assert "Scraper Error" in result.stdout


@patch("claude_detector.cli.fetch_tag_work_ids")
@patch("claude_detector.cli.fetch_url")
@patch("claude_detector.cli.scan_work_html")
@patch("time.sleep")
def test_scan_tag_page_success(
    mock_sleep: MagicMock,
    mock_scan: MagicMock,
    mock_fetch: MagicMock,
    mock_fetch_ids: MagicMock,
) -> None:
    """Tests scanning a tag page successfully."""
    mock_fetch_ids.return_value = ["11111", "22222"]
    mock_fetch.side_effect = [
        (200, "<html>Work 1 HTML</html>"),
        (200, "<html>Work 2 HTML</html>"),
    ]

    mock_scan.side_effect = [
        ScanResult(
            work_id="11111",
            title="Work One",
            author="Author One",
            has_embed=False,
            instances_count=0,
            snippets=[],
        ),
        ScanResult(
            work_id="22222",
            title="Work Two",
            author="Author Two",
            has_embed=True,
            instances_count=1,
            snippets=["Matched Snippet"],
        ),
    ]

    result = runner.invoke(
        app,
        [
            "scan",
            "https://archiveofourown.org/tags/Stranger%20Things/works",
            "--limit",
            "2",
            "--delay",
            "1.0",
            "--show-snippets",
        ],
    )

    assert result.exit_code == 0
    assert "URL identified as tag/fandom page" in result.stdout
    assert "Work One" in result.stdout
    assert "Work Two" in result.stdout
    assert "YES" in result.stdout
    assert "Matched Snippet" in result.stdout
    mock_sleep.assert_called_once_with(1.0)


@patch("claude_detector.cli.fetch_tag_work_ids")
def test_scan_tag_page_rate_limit(mock_fetch_ids: MagicMock) -> None:
    """Tests that a rate limit error fetching index page exits with code 1."""
    mock_fetch_ids.side_effect = RateLimitError("Rate limit hit")

    result = runner.invoke(
        app, ["scan", "https://archiveofourown.org/tags/Stranger%20Things/works"]
    )

    assert result.exit_code == 1
    assert "Rate Limit Error" in result.stdout


@patch("claude_detector.cli.fetch_tag_work_ids")
def test_scan_tag_page_empty(mock_fetch_ids: MagicMock) -> None:
    """Tests when no work IDs are found on tag page."""
    mock_fetch_ids.return_value = []

    result = runner.invoke(
        app, ["scan", "https://archiveofourown.org/tags/Stranger%20Things/works"]
    )

    assert result.exit_code == 0
    assert "No work IDs found" in result.stdout


@patch("claude_detector.cli.fetch_tag_work_ids")
@patch("claude_detector.cli.fetch_url")
@patch("claude_detector.cli.scan_work_html")
def test_scan_tag_page_rate_limit_during_crawl(
    mock_scan: MagicMock,
    mock_fetch: MagicMock,
    mock_fetch_ids: MagicMock,
) -> None:
    """Tests rate limit hit during work crawls stops crawl and displays collected results."""
    mock_fetch_ids.return_value = ["11111", "22222"]
    mock_fetch.side_effect = [
        (200, "<html>Work 1 HTML</html>"),
        RateLimitError("Rate limit during crawl"),
    ]

    mock_scan.return_value = ScanResult(
        work_id="11111",
        title="Work One",
        author="Author One",
        has_embed=False,
        instances_count=0,
        snippets=[],
    )

    result = runner.invoke(
        app,
        [
            "scan",
            "https://archiveofourown.org/tags/Stranger%20Things/works",
            "--limit",
            "2",
            "--delay",
            "0",
        ],
    )

    assert result.exit_code == 0
    assert "Rate Limit Error during crawl" in result.stdout
    assert "Work One" in result.stdout
    assert "Work Two" not in result.stdout


@patch("claude_detector.cli.fetch_tag_work_ids")
@patch("claude_detector.cli.fetch_url")
@patch("claude_detector.cli.scan_work_html")
def test_scan_tag_page_scraper_error_during_crawl(
    mock_scan: MagicMock,
    mock_fetch: MagicMock,
    mock_fetch_ids: MagicMock,
) -> None:
    """Tests scraper error during work crawl skips that work and continues."""
    mock_fetch_ids.return_value = ["11111", "22222"]
    mock_fetch.side_effect = [
        ScraperError("HTTP 500"),
        (200, "<html>Work 2 HTML</html>"),
    ]

    mock_scan.return_value = ScanResult(
        work_id="22222",
        title="Work Two",
        author="Author Two",
        has_embed=False,
        instances_count=0,
        snippets=[],
    )

    result = runner.invoke(
        app,
        [
            "scan",
            "https://archiveofourown.org/tags/Stranger%20Things/works",
            "--limit",
            "2",
            "--delay",
            "0",
        ],
    )

    assert result.exit_code == 0
    assert "Skipping work ID 11111 due to error" in result.stdout
    assert "Work Two" in result.stdout


@patch("claude_detector.cli.fetch_url")
@patch("claude_detector.cli.scan_work_html")
def test_scan_single_work_no_snippets_clean(
    mock_scan: MagicMock,
    mock_fetch: MagicMock,
) -> None:
    """Tests scanning a single work URL with no embeds and no snippets option."""
    mock_fetch.return_value = (200, "<html>Work HTML</html>")
    mock_scan.return_value = ScanResult(
        work_id="81457401",
        title="Test Work",
        author="Test Author",
        has_embed=False,
        instances_count=0,
        snippets=[],
    )

    result = runner.invoke(
        app,
        ["scan", "https://archiveofourown.org/works/81457401"],
    )

    assert result.exit_code == 0
    assert "URL identified as a specific AO3 work" in result.stdout
    assert "81457401" in result.stdout
    assert "NO" in result.stdout
    assert "Detected Snippets" not in result.stdout


@patch("claude_detector.cli.fetch_tag_work_ids")
def test_scan_tag_page_scraper_error(mock_fetch_ids: MagicMock) -> None:
    """Tests that a scraper error fetching index page exits with code 1."""
    mock_fetch_ids.side_effect = ScraperError("HTTP 500")

    result = runner.invoke(
        app, ["scan", "https://archiveofourown.org/tags/Stranger%20Things/works"]
    )

    assert result.exit_code == 1
    assert "Scraper Error" in result.stdout


@patch("claude_detector.cli.fetch_tag_work_ids")
@patch("claude_detector.cli.fetch_url")
def test_scan_tag_page_empty_results(
    mock_fetch: MagicMock,
    mock_fetch_ids: MagicMock,
) -> None:
    """Tests when all works crawl fail, returning empty results."""
    mock_fetch_ids.return_value = ["11111"]
    mock_fetch.side_effect = ScraperError("HTTP 500")

    result = runner.invoke(
        app,
        [
            "scan",
            "https://archiveofourown.org/tags/Stranger%20Things/works",
            "--limit",
            "1",
            "--delay",
            "0",
        ],
    )

    assert result.exit_code == 0
    assert "No works were successfully scanned" in result.stdout


@patch("claude_detector.cli.init_db")
@patch("claude_detector.cli.is_scanned_within_24h")
def test_scan_single_work_cached(mock_check: MagicMock, mock_init: MagicMock) -> None:
    """Tests CLI output when work is retrieved from cache."""
    from claude_detector.db import ScanRecord

    mock_check.return_value = ScanRecord(
        id=1,
        url="https://archiveofourown.org/works/81457401?view_full_work=true",
        tag_detected=True,
        time_stamp="2026-06-29T23:00:00Z",
        raw_html="<html></html>",
        work_id="81457401",
        title="Cached Work",
        author="Cached Author",
        instances_count=10,
        snippets=["Cached Snippet"],
    )

    result = runner.invoke(
        app,
        ["scan", "https://archiveofourown.org/works/81457401", "--show-snippets"],
    )

    assert result.exit_code == 0
    assert "Retrieving results from SQLite cache" in result.stdout
    assert "Cached Work" in result.stdout
    assert "Cached Author" in result.stdout
    assert "YES" in result.stdout
    assert "Cached Snippet" in result.stdout


@patch("claude_detector.cli.init_db")
@patch("claude_detector.cli.is_scanned_within_24h")
def test_scan_single_work_cached_naive_timestamp(
    mock_check: MagicMock, mock_init: MagicMock
) -> None:
    """Tests the single-work cache-hit path handles a naive (tzinfo-less) timestamp."""
    from claude_detector.db import ScanRecord

    mock_check.return_value = ScanRecord(
        id=1,
        url="https://archiveofourown.org/works/81457401?view_full_work=true",
        tag_detected=False,
        time_stamp="2026-06-29T23:00:00",
        raw_html="<html></html>",
        work_id="81457401",
        title="Cached Work",
        author="Cached Author",
        instances_count=0,
        snippets=[],
    )

    result = runner.invoke(
        app,
        ["scan", "https://archiveofourown.org/works/81457401"],
    )

    assert result.exit_code == 0
    assert "Cached Work" in result.stdout


@patch("claude_detector.cli.fetch_tag_work_ids")
@patch("claude_detector.cli.init_db")
@patch("claude_detector.cli.is_scanned_within_24h")
def test_scan_tag_page_cached_crawl(
    mock_check: MagicMock,
    mock_init: MagicMock,
    mock_fetch_ids: MagicMock,
) -> None:
    """Tests tag page crawl where works are retrieved from cache."""
    from claude_detector.db import ScanRecord

    mock_fetch_ids.return_value = ["11111", "22222"]
    mock_check.side_effect = [
        ScanRecord(
            id=1,
            url="https://archiveofourown.org/works/11111?view_full_work=true",
            tag_detected=False,
            # Naive (tzinfo-less) timestamp: covers the tzinfo-replace branch
            # in the tag-page crawl cache-hit path.
            time_stamp="2026-06-29T23:00:00",
            raw_html="<html></html>",
            work_id="11111",
            title="Work One",
            author="Author One",
            instances_count=0,
            snippets=[],
        ),
        ScanRecord(
            id=2,
            url="https://archiveofourown.org/works/22222?view_full_work=true",
            tag_detected=True,
            time_stamp="2026-06-29T23:00:00Z",
            raw_html="<html></html>",
            work_id="22222",
            title="Work Two",
            author="Author Two",
            instances_count=5,
            snippets=["Cached Snippet"],
        ),
    ]

    result = runner.invoke(
        app,
        [
            "scan",
            "https://archiveofourown.org/tags/Stranger%20Things/works",
            "--limit",
            "2",
            "--delay",
            "1.0",
        ],
    )

    assert result.exit_code == 0
    assert "Work One" in result.stdout
    assert "Work Two" in result.stdout
    assert "[Cached] Clean: 'Work One'" in result.stdout
    assert "[Cached] Detected 5 instances in 'Work Two'" in result.stdout


@patch("claude_detector.cli.get_scan_ids")
def test_rescan_no_stored_scans(mock_get_ids: MagicMock) -> None:
    """Tests rescan output when the database has no stored rows."""
    mock_get_ids.return_value = []

    result = runner.invoke(app, ["rescan"])

    assert result.exit_code == 0
    assert "No stored scans found to rescan" in result.stdout


@patch("claude_detector.cli.update_scan_detection")
@patch("claude_detector.cli.scan_work_html")
@patch("claude_detector.cli.get_raw_html")
@patch("claude_detector.cli.get_scan_ids")
def test_rescan_dry_run_does_not_write(
    mock_get_ids: MagicMock,
    mock_get_raw_html: MagicMock,
    mock_scan: MagicMock,
    mock_update: MagicMock,
) -> None:
    """Tests that --dry-run reports findings without persisting any changes."""
    mock_get_ids.return_value = [(1, False), (2, True), (3, False)]
    mock_get_raw_html.side_effect = [
        ("11111", "<p class='ds-markdown-paragraph'>DeepSeek text</p>"),
        ("22222", "<p class='font-claude-response-body'>Claude text</p>"),
        ("33333", "<p>Nothing to see here.</p>"),
    ]
    mock_scan.side_effect = [
        ScanResult(
            work_id="11111",
            title="T1",
            author="A1",
            has_embed=True,
            instances_count=1,
            snippets=["s"],
            detected_tools=["DeepSeek"],
        ),
        ScanResult(
            work_id="22222",
            title="T2",
            author="A2",
            has_embed=True,
            instances_count=1,
            snippets=["s"],
            detected_tools=["Claude"],
        ),
        ScanResult(
            work_id="33333",
            title="T3",
            author="A3",
            has_embed=False,
            instances_count=0,
            snippets=[],
        ),
    ]

    result = runner.invoke(app, ["rescan", "--dry-run"])

    assert result.exit_code == 0
    assert "Rescanning 3 stored works" in result.stdout
    assert "Dry run: no changes were written" in result.stdout
    # Work 1 flipped from clean to flagged -- should be highlighted
    assert "Newly flagged works" in result.stdout
    assert "11111" in result.stdout
    # Work 3 stayed clean and should not appear in the newly-flagged list
    assert "33333" not in result.stdout
    mock_update.assert_not_called()


@patch("claude_detector.cli.update_scan_detection")
@patch("claude_detector.cli.scan_work_html")
@patch("claude_detector.cli.get_raw_html")
@patch("claude_detector.cli.get_scan_ids")
def test_rescan_writes_updates(
    mock_get_ids: MagicMock,
    mock_get_raw_html: MagicMock,
    mock_scan: MagicMock,
    mock_update: MagicMock,
) -> None:
    """Tests that rescan (without --dry-run) writes results via update_scan_detection."""
    mock_get_ids.return_value = [(1, False)]
    mock_get_raw_html.return_value = ("11111", "<p class='ds-markdown-paragraph'>text</p>")
    mock_scan.return_value = ScanResult(
        work_id="11111",
        title="T1",
        author="A1",
        has_embed=True,
        instances_count=1,
        snippets=["s"],
        detected_tools=["DeepSeek"],
    )

    result = runner.invoke(app, ["rescan"])

    assert result.exit_code == 0
    assert "Database updated with rescan results" in result.stdout
    assert "DeepSeek" in result.stdout
    mock_update.assert_called_once_with("scans.db", 1, mock_scan.return_value)


@patch("claude_detector.cli.update_scan_detection")
@patch("claude_detector.cli.get_raw_html")
@patch("claude_detector.cli.get_scan_ids")
def test_rescan_skips_missing_rows(
    mock_get_ids: MagicMock,
    mock_get_raw_html: MagicMock,
    mock_update: MagicMock,
) -> None:
    """Tests that a row whose raw HTML has vanished is skipped without error."""
    mock_get_ids.return_value = [(1, False)]
    mock_get_raw_html.return_value = None

    result = runner.invoke(app, ["rescan"])

    assert result.exit_code == 0
    mock_update.assert_not_called()


@patch("claude_detector.cli.generate_html_report")
def test_cli_report_command_success(mock_report: MagicMock) -> None:
    """Tests executing the CLI report command successfully."""
    result = runner.invoke(app, ["report", "--output", "custom_report.html"])
    assert result.exit_code == 0
    assert "Report generated successfully at" in result.stdout
    mock_report.assert_called_once_with("scans.db", "custom_report.html")


@patch("claude_detector.cli.generate_html_report")
def test_cli_report_command_error(mock_report: MagicMock) -> None:
    """Tests executing CLI report when database is missing."""
    mock_report.side_effect = FileNotFoundError("Database not found")
    result = runner.invoke(app, ["report"])
    assert result.exit_code == 1
    assert "Error: Database not found" in result.stdout


def test_scan_default_does_not_call_configure_logging(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default scan must not invoke configure_logging(verbose=True)."""
    called: list[bool] = []

    def fake_configure(verbose: bool) -> None:
        called.append(verbose)

    monkeypatch.setattr("claude_detector.cli.configure_logging", fake_configure)

    with (
        patch("claude_detector.cli.fetch_url") as mock_fetch,
        patch("claude_detector.cli.scan_work_html") as mock_scan,
    ):
        mock_fetch.return_value = (200, "<html></html>")
        mock_scan.return_value = ScanResult(
            work_id="81457401",
            title="T",
            author="A",
            has_embed=False,
            instances_count=0,
            snippets=[],
        )
        result = runner.invoke(app, ["scan", "https://archiveofourown.org/works/81457401"])

    assert result.exit_code == 0
    assert called == [False]


@patch("claude_detector.cli.fetch_url")
@patch("claude_detector.cli.scan_work_html")
def test_scan_verbose_emits_lifecycle_logs(
    mock_scan: MagicMock,
    mock_fetch: MagicMock,
) -> None:
    """--verbose emits cache.miss, fetch.start/complete, scan.complete, db.save."""
    mock_fetch.return_value = (200, "<html>x</html>")
    mock_scan.return_value = ScanResult(
        work_id="81457401",
        title="Test",
        author="Author",
        has_embed=True,
        instances_count=3,
        snippets=["s"],
    )

    # configure_logging() calls structlog.configure() internally to apply the
    # --verbose flag's log level/renderer. If it ran again from inside the
    # `with` block below, it would replace (and disable) capture_logs()'s
    # temporary LogCapture processor. So: apply the real verbose config once
    # up front, then patch the CLI's call to configure_logging to a no-op for
    # the duration of the invocation, leaving capture_logs() in control.
    from claude_detector.logging_config import configure_logging as real_configure_logging

    real_configure_logging(verbose=True)
    try:
        with (
            patch("claude_detector.cli.configure_logging"),
            structlog.testing.capture_logs() as logs,
        ):
            result = runner.invoke(
                app,
                [
                    "scan",
                    "https://archiveofourown.org/works/81457401",
                    "--verbose",
                ],
            )
    finally:
        structlog.reset_defaults()

    assert result.exit_code == 0
    events = [entry["event"] for entry in logs]
    assert "cache.miss" in events
    assert "fetch.start" in events
    assert "fetch.complete" in events
    assert "scan.complete" in events
    assert "db.save" in events

    fetch_complete = next(e for e in logs if e["event"] == "fetch.complete")
    assert fetch_complete["work_id"] == "81457401"
    assert fetch_complete["status_code"] == 200
    assert "duration_ms" in fetch_complete

    scan_complete = next(e for e in logs if e["event"] == "scan.complete")
    assert scan_complete["has_embed"] is True
    assert scan_complete["instances_count"] == 3
