"""Scanner module for analyzing AO3 work HTML for Claude embeds."""

import re

from bs4 import BeautifulSoup, Tag
from pydantic import BaseModel, ConfigDict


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


def scan_work_html(work_id: str, html_content: str) -> ScanResult:
    """Scans AO3 work HTML for the Claude font embed.

    Args:
        work_id: The ID of the work being scanned.
        html_content: The HTML content of the work.

    Returns:
        A ScanResult model detailing the scan findings.
    """
    soup = BeautifulSoup(html_content, "html.parser")

    # Extract Title
    title_el = soup.find(class_="title")
    title = title_el.get_text(strip=True) if title_el else "Unknown Title"

    # Extract Author
    byline_el = soup.find(class_="byline")
    if byline_el:
        author = byline_el.get_text(strip=True)
        # Remove leading "by" if present
        if author.lower().startswith("by"):
            author = author[2:].strip()
    else:
        author_el = soup.find("a", rel="author")
        author = author_el.get_text(strip=True) if author_el else "Anonymous"

    # Extract Fandoms
    fandoms_el = soup.find(class_=re.compile(r"\bfandom\b"))
    fandoms_list: list[str] = []
    if isinstance(fandoms_el, Tag):
        fandoms_list = [a.get_text(strip=True) for a in fandoms_el.find_all("a", class_="tag")]
    fandoms = ", ".join(fandoms_list) if fandoms_list else "Unknown Fandom"

    # Extract Kudos, Comments, Hits
    kudos = 0
    comments = 0
    hits = 0

    stats_dl = soup.find("dl", class_="stats")
    if isinstance(stats_dl, Tag):
        kudos_el = stats_dl.find("dd", class_="kudos")
        if isinstance(kudos_el, Tag):
            k_val = re.sub(r"\D", "", kudos_el.get_text(strip=True))
            kudos = int(k_val) if k_val else 0

        comments_el = stats_dl.find("dd", class_="comments")
        if isinstance(comments_el, Tag):
            c_val = re.sub(r"\D", "", comments_el.get_text(strip=True))
            comments = int(c_val) if c_val else 0

        hits_el = stats_dl.find("dd", class_="hits")
        if isinstance(hits_el, Tag):
            h_val = re.sub(r"\D", "", hits_el.get_text(strip=True))
            hits = int(h_val) if h_val else 0

    # Scan for Claude font embed elements
    # The signature class is "font-claude-response-body"
    # We use a regex check on class names to support multi-class elements
    embed_class_pattern = re.compile(r"\bfont-claude-response-body\b")
    matched_elements = soup.find_all(class_=embed_class_pattern)

    instances_count = len(matched_elements)
    has_embed = instances_count > 0

    # Extract text snippets from matched elements for context
    snippets: list[str] = []
    for el in matched_elements:
        text = el.get_text(strip=True)
        if text:
            # Truncate long snippets to keep CLI output clean
            truncated = text[:150] + "..." if len(text) > 150 else text
            snippets.append(truncated)

    return ScanResult(
        work_id=work_id,
        title=title,
        author=author,
        fandoms=fandoms,
        kudos=kudos,
        comments=comments,
        hits=hits,
        has_embed=has_embed,
        instances_count=instances_count,
        snippets=snippets,
    )
