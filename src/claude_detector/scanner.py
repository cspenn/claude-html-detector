"""Scanner module for analyzing AO3 work HTML for AI chatbot copy-paste markers."""

import re

from bs4 import BeautifulSoup, Tag
from pydantic import BaseModel, ConfigDict

from claude_detector.config import DetectorConfig, get_settings


class ScanResult(BaseModel):
    """Pydantic model representing the result of a work scan."""

    model_config = ConfigDict(strict=True, extra="forbid")

    work_id: str
    title: str
    author: str
    fandoms: str = "Unknown Fandom"
    kudos: int = 0
    comments: int = 0
    hits: int = 0
    has_embed: bool
    instances_count: int
    snippets: list[str]
    detected_tools: list[str] = []


def _extract_title(soup: BeautifulSoup) -> str:
    """Extract the work title, or a placeholder when absent."""
    title_el = soup.find(class_="title")
    return title_el.get_text(strip=True) if title_el else "Unknown Title"


def _extract_author(soup: BeautifulSoup) -> str:
    """Extract the work author from the byline, falling back to rel=author."""
    byline_el = soup.find(class_="byline")
    if byline_el:
        author = byline_el.get_text(strip=True)
        # Remove leading "by" if present
        if author.lower().startswith("by"):
            author = author[2:].strip()
        return author

    author_el = soup.find("a", rel="author")
    return author_el.get_text(strip=True) if author_el else "Anonymous"


def _extract_fandoms(soup: BeautifulSoup) -> str:
    """Extract a comma-separated list of fandom tags, or a placeholder."""
    fandoms_el = soup.find(class_=re.compile(r"\bfandom\b"))
    fandoms_list: list[str] = []
    if isinstance(fandoms_el, Tag):
        fandoms_list = [a.get_text(strip=True) for a in fandoms_el.find_all("a", class_="tag")]
    return ", ".join(fandoms_list) if fandoms_list else "Unknown Fandom"


def _extract_stat(stats_dl: Tag, stat_class: str) -> int:
    """Extract a single numeric stat (kudos/comments/hits) from the stats block."""
    stat_el = stats_dl.find("dd", class_=stat_class)
    if not isinstance(stat_el, Tag):
        return 0
    digits = re.sub(r"\D", "", stat_el.get_text(strip=True))
    return int(digits) if digits else 0


def _extract_stats(soup: BeautifulSoup) -> tuple[int, int, int]:
    """Extract kudos, comments, and hits from the work's stats block."""
    stats_dl = soup.find("dl", class_="stats")
    if not isinstance(stats_dl, Tag):
        return 0, 0, 0
    return (
        _extract_stat(stats_dl, "kudos"),
        _extract_stat(stats_dl, "comments"),
        _extract_stat(stats_dl, "hits"),
    )


def _find_detector_matches(soup: BeautifulSoup, detector: DetectorConfig) -> list[Tag]:
    """Find all elements in soup that match a single detector's rule."""
    if detector.match == "class":
        # DetectorConfig's validator guarantees pattern is set for "class" detectors
        assert detector.pattern is not None
        class_pattern = re.compile(detector.pattern)
        return soup.find_all(class_=class_pattern)
    return soup.find_all(attrs=dict.fromkeys(detector.attributes, True))


def _detect_ai_markers(
    soup: BeautifulSoup, detectors: list[DetectorConfig]
) -> tuple[list[str], int, list[str]]:
    """Scan for AI chatbot copy-paste markers using the configured detectors.

    Each detector matches either by CSS class (regex) or by requiring an
    element to carry every attribute in a list (e.g. ChatGPT's data-start
    + data-end pairing).

    Returns:
        A tuple of (detected_tools, instances_count, snippets).
    """
    instances_count = 0
    snippets: list[str] = []
    detected_tools: list[str] = []

    for detector in detectors:
        matched_elements = _find_detector_matches(soup, detector)
        if not matched_elements:
            continue

        detected_tools.append(detector.tool)
        instances_count += len(matched_elements)

        for el in matched_elements:
            text = el.get_text(strip=True)
            if text:
                # Truncate long snippets to keep CLI output clean
                truncated = text[:150] + "..." if len(text) > 150 else text
                snippets.append(truncated)

    return detected_tools, instances_count, snippets


def scan_work_html(
    work_id: str,
    html_content: str,
    detectors: list[DetectorConfig] | None = None,
) -> ScanResult:
    """Scans AO3 work HTML for AI chatbot copy-paste markers.

    Args:
        work_id: The ID of the work being scanned.
        html_content: The HTML content of the work.
        detectors: The detector configs to scan with. Defaults to the
            configured application detectors when not provided.

    Returns:
        A ScanResult model detailing the scan findings.
    """
    if detectors is None:
        detectors = get_settings().detectors

    soup = BeautifulSoup(html_content, "html.parser")

    title = _extract_title(soup)
    author = _extract_author(soup)
    fandoms = _extract_fandoms(soup)
    kudos, comments, hits = _extract_stats(soup)
    detected_tools, instances_count, snippets = _detect_ai_markers(soup, detectors)

    return ScanResult(
        work_id=work_id,
        title=title,
        author=author,
        fandoms=fandoms,
        kudos=kudos,
        comments=comments,
        hits=hits,
        has_embed=bool(detected_tools),
        instances_count=instances_count,
        snippets=snippets,
        detected_tools=detected_tools,
    )
