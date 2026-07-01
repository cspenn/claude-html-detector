"""Scraper module for downloading and parsing AO3 content."""

import os
import re
import subprocess
import tempfile
import time

from bs4 import BeautifulSoup

from claude_detector.config import get_settings


class ClaudeDetectorError(Exception):
    """Base exception class for Claude Detector."""


class ScraperError(ClaudeDetectorError):
    """Exception raised when scraping fails."""

    def __init__(self, url: str = "", status_code: int = 0, message: str = ""):
        if url and status_code:
            msg = f"Failed to fetch URL {url}, HTTP status: {status_code}"
        elif message:
            msg = message
        else:
            msg = "Scraping failed."
        super().__init__(msg)


class RateLimitError(ScraperError):
    """Exception raised when rate limit is hit (HTTP 429)."""

    def __init__(
        self,
        message: str = ("AO3 rate limit reached (HTTP 429). Please wait before retrying."),
    ):
        super().__init__(message=message)


class CurlProcessError(ScraperError):
    """Exception raised when curl subprocess fails."""

    def __init__(self, url: str, error_detail: str):
        super().__init__(message=f"Curl subprocess failed for {url}: {error_detail}")


class ParseStatusError(ScraperError):
    """Exception raised when parsing status code fails."""

    def __init__(self, detail: str):
        super().__init__(message=f"Failed to parse status code from curl output: {detail}")


def fetch_url(url: str) -> tuple[int, str]:
    """Fetches a URL using plain curl, returning (status_code, html_content).

    Args:
        url: The URL to fetch.

    Returns:
        A tuple of (HTTP status code, HTML content).

    Raises:
        RateLimitError: If HTTP status code is 429.
        ScraperError: If the curl command fails or returns a non-200 status code.
    """
    settings = get_settings()
    user_agent = settings.app.user_agent
    connect_timeout = str(settings.app.timeout_connect)
    max_time = str(settings.app.timeout_max)

    fd, temp_path = tempfile.mkstemp()
    try:
        os.close(fd)
        # Using full path to curl to satisfy S607.
        # Arguments are safe in list form, satisfying S603.
        result = subprocess.run(  # noqa: S603
            [
                "/usr/bin/curl",
                "-sL",
                "-A",
                user_agent,
                "--connect-timeout",
                connect_timeout,
                "--max-time",
                max_time,
                "-w",
                "%{http_code}",
                "-o",
                temp_path,
                url,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        status_code = int(result.stdout.strip())

        if status_code == 429:
            raise RateLimitError()

        if status_code != 200:
            raise ScraperError(url=url, status_code=status_code)

    except subprocess.CalledProcessError as e:
        raise CurlProcessError(url, e.stderr) from e
    except ValueError as e:
        raise ParseStatusError(str(e)) from e
    else:
        with open(temp_path, encoding="utf-8", errors="ignore") as f:
            content = f.read()
        return status_code, content
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def extract_work_ids(html_content: str) -> list[str]:
    """Extracts AO3 work IDs from a tag works index page HTML.

    Args:
        html_content: The HTML content of a tag works index page.

    Returns:
        A list of unique work IDs extracted from the page.
    """
    soup = BeautifulSoup(html_content, "html.parser")
    work_ids: list[str] = []

    # Work links usually look like /works/12345678 or /works/12345678/chapters/...
    # We find all anchor tags and look at their hrefs.
    for link in soup.find_all("a", href=True):
        href = str(link["href"])
        match = re.match(r"^/works/(\d+)(?:/|$|\?)", href)
        if match:
            work_ids.append(match.group(1))

    # Deduplicate while preserving order
    return list(dict.fromkeys(work_ids))


def normalize_work_url(url: str) -> str | None:
    """Normalizes an AO3 URL to its canonical full-work format.

    Args:
        url: The input URL.

    Returns:
        The normalized work URL with '?view_full_work=true', or None if it's not a work URL.
    """
    match = re.search(r"archiveofourown\.org/works/(\d+)", url)
    if match:
        work_id = match.group(1)
        return f"https://archiveofourown.org/works/{work_id}?view_full_work=true"
    return None


def fetch_tag_work_ids(tag_url: str, limit: int, delay: float) -> list[str]:
    """Crawls tag index page(s) and gathers work IDs up to the limit.

    Args:
        tag_url: The starting tag works page URL.
        limit: The maximum number of work IDs to collect.
        delay: The delay in seconds between pagination pages.

    Returns:
        A list of work IDs.
    """
    all_work_ids: list[str] = []
    page = 1

    # Remove existing page parameter if present to avoid conflict
    base_url = re.sub(r"[?&]page=\d+", "", tag_url)

    while len(all_work_ids) < limit:
        sep = "&" if "?" in base_url else "?"
        page_url = f"{base_url}{sep}page={page}"

        # If this is not the first request, sleep to respect rate limits
        if page > 1 and delay > 0:
            time.sleep(delay)

        _, html = fetch_url(page_url)
        page_work_ids = extract_work_ids(html)

        if not page_work_ids:
            # No more works found, stop crawling pagination
            break

        for work_id in page_work_ids:
            if work_id not in all_work_ids:
                all_work_ids.append(work_id)
                if len(all_work_ids) >= limit:
                    break

        page += 1

    return all_work_ids
