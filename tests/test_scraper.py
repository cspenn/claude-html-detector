"""Unit tests for the scraper module."""

import subprocess
from unittest.mock import MagicMock, patch

import pytest

from claude_detector.config import get_settings
from claude_detector.scraper import (
    RateLimitError,
    ScraperError,
    extract_work_ids,
    fetch_tag_work_ids,
    fetch_url,
    normalize_work_url,
)

# Force initialize settings before mocks are applied
get_settings()

MOCK_INDEX_HTML = """
<html>
<body>
    <li class="work blurb group">
        <h4 class="heading">
            <a href="/works/123456">Work Title 1</a>
        </h4>
    </li>
    <li class="work blurb group">
        <h4 class="heading">
            <a href="/works/789012/chapters/345">Work Title 2</a>
        </h4>
    </li>
    <li class="work blurb group">
        <h4 class="heading">
            <a href="/works/123456?view_full_work=true">Duplicate Work 1</a>
        </h4>
    </li>
    <a href="/tags/Some%20Tag/works">Tag Page</a>
    <a href="/works/search">Search Page</a>
</body>
</html>
"""


@patch("subprocess.run")
@patch("builtins.open")
@patch("os.path.exists")
@patch("os.remove")
def test_fetch_url_success(
    mock_remove: MagicMock,
    mock_exists: MagicMock,
    mock_open: MagicMock,
    mock_run: MagicMock,
) -> None:
    """Tests successful fetching of a URL via curl."""
    # Mock subprocess.run
    mock_run_result = MagicMock()
    mock_run_result.stdout = "200\n"
    mock_run.return_value = mock_run_result

    # Mock file reading
    mock_exists.return_value = True
    mock_file = MagicMock()
    mock_file.read.return_value = "<html>Content</html>"
    mock_open.return_value.__enter__.return_value = mock_file

    status, content = fetch_url("https://example.com")
    assert status == 200
    assert content == "<html>Content</html>"
    mock_run.assert_called_once()
    mock_remove.assert_called_once()


@patch("subprocess.run")
def test_fetch_url_rate_limit(mock_run: MagicMock) -> None:
    """Tests that a 429 response raises a RateLimitError."""
    mock_run_result = MagicMock()
    mock_run_result.stdout = "429\n"
    mock_run.return_value = mock_run_result

    with pytest.raises(RateLimitError):
        fetch_url("https://example.com")


@patch("subprocess.run")
def test_fetch_url_http_error(mock_run: MagicMock) -> None:
    """Tests that a non-200/429 response raises a ScraperError."""
    mock_run_result = MagicMock()
    mock_run_result.stdout = "500\n"
    mock_run.return_value = mock_run_result

    with pytest.raises(ScraperError):
        fetch_url("https://example.com")


@patch("subprocess.run")
def test_fetch_url_process_error(mock_run: MagicMock) -> None:
    """Tests that a curl command failure raises a ScraperError."""
    mock_run.side_effect = subprocess.CalledProcessError(
        returncode=1, cmd="curl", stderr="Could not resolve host"
    )

    with pytest.raises(ScraperError):
        fetch_url("https://example.com")


@patch("subprocess.run")
def test_fetch_url_value_error(mock_run: MagicMock) -> None:
    """Tests that a non-integer response in curl stdout raises a ScraperError."""
    mock_run_result = MagicMock()
    mock_run_result.stdout = "not_an_int\n"
    mock_run.return_value = mock_run_result

    with pytest.raises(ScraperError):
        fetch_url("https://example.com")


def test_extract_work_ids() -> None:
    """Tests work ID extraction and deduplication."""
    work_ids = extract_work_ids(MOCK_INDEX_HTML)
    assert work_ids == ["123456", "789012"]


def test_normalize_work_url() -> None:
    """Tests URL normalization for work URLs and non-work URLs."""
    # Work URLs
    assert (
        normalize_work_url("https://archiveofourown.org/works/123456")
        == "https://archiveofourown.org/works/123456?view_full_work=true"
    )
    assert (
        normalize_work_url("https://archiveofourown.org/works/789012/chapters/345?foo=bar")
        == "https://archiveofourown.org/works/789012?view_full_work=true"
    )
    # Non-work URLs
    assert normalize_work_url("https://archiveofourown.org/tags/Stranger%20Things/works") is None
    assert normalize_work_url("https://example.com") is None


@patch("time.sleep")
@patch("claude_detector.scraper.fetch_url")
def test_fetch_tag_work_ids_success(mock_fetch: MagicMock, mock_sleep: MagicMock) -> None:
    """Tests paginated extraction of work IDs up to limit."""
    mock_fetch.side_effect = [
        (200, '<html><a href="/works/111"></a><a href="/works/222"></a></html>'),
        (
            200,
            '<html><a href="/works/111"></a><a href="/works/333"></a><a href="/works/444"></a></html>',
        ),
        (200, "<html></html>"),
    ]

    work_ids = fetch_tag_work_ids(
        "https://archiveofourown.org/tags/Stranger%20Things/works",
        limit=3,
        delay=0.1,
    )
    assert work_ids == ["111", "222", "333"]
    assert mock_fetch.call_count == 2
    mock_sleep.assert_called_once_with(0.1)


@patch("claude_detector.scraper.fetch_url")
def test_fetch_tag_work_ids_empty(mock_fetch: MagicMock) -> None:
    """Tests when the first page itself is empty."""
    mock_fetch.return_value = (200, "<html></html>")
    work_ids = fetch_tag_work_ids(
        "https://archiveofourown.org/tags/Stranger%20Things/works", limit=10, delay=0.0
    )
    assert work_ids == []
