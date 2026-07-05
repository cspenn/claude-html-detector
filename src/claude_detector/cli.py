"""CLI module for the AO3 AI Formatting Detector."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import structlog
import typer
from rich.console import Console
from rich.table import Table

from claude_detector.config import get_settings
from claude_detector.db import (
    get_raw_html,
    get_scan_ids,
    init_db,
    is_scanned_within_24h,
    save_scan,
    update_scan_detection,
)
from claude_detector.logging_config import configure_logging
from claude_detector.report import generate_html_report
from claude_detector.scanner import ScanResult, scan_work_html
from claude_detector.scraper import (
    RateLimitError,
    ScraperError,
    fetch_tag_work_ids,
    fetch_url,
    normalize_work_url,
)

if TYPE_CHECKING:
    from claude_detector.db import ScanRecord

app = typer.Typer(
    name="claude-detector",
    help="Scrapes and scans AO3 works for AI chatbot copy-paste formatting artifacts.",
)
console = Console()
log = structlog.get_logger()


def _scan_single_work(work_id: str, normalized_url: str, show_snippets: bool, db_path: str) -> None:
    """Helper to scan a single work and display results, using cache if available.

    Args:
        work_id: The ID of the work to scan.
        normalized_url: The normalized URL to fetch.
        show_snippets: Whether to print matched paragraph text.
        db_path: Path to the SQLite database.
    """
    try:
        record = is_scanned_within_24h(db_path, normalized_url)
        if record:
            scan_dt = datetime.fromisoformat(record.time_stamp)
            if scan_dt.tzinfo is None:
                scan_dt = scan_dt.replace(tzinfo=UTC)
            scan_age_seconds = (datetime.now(UTC) - scan_dt).total_seconds()
            log.info(
                "cache.hit",
                work_id=work_id,
                scan_age_seconds=scan_age_seconds,
                has_embed=record.tag_detected,
            )
            console.print(
                "[yellow]Retrieving results from SQLite cache (scanned < 24h ago)...[/yellow]"
            )
            result = ScanResult(
                work_id=record.work_id or work_id,
                title=record.title or "Unknown Title",
                author=record.author or "Anonymous",
                has_embed=record.tag_detected,
                instances_count=record.instances_count or 0,
                snippets=record.snippets,
                detected_tools=record.detected_tools,
            )
        else:
            log.info("cache.miss", work_id=work_id, url=normalized_url)
            log.info("fetch.start", work_id=work_id, url=normalized_url)
            fetch_start = time.monotonic()
            status_code, html = fetch_url(normalized_url)
            fetch_ms = int((time.monotonic() - fetch_start) * 1000)
            log.info(
                "fetch.complete",
                work_id=work_id,
                status_code=status_code,
                duration_ms=fetch_ms,
                bytes=len(html),
            )

            scan_start = time.monotonic()
            result = scan_work_html(work_id, html)
            scan_ms = int((time.monotonic() - scan_start) * 1000)
            log.info(
                "scan.complete",
                work_id=work_id,
                has_embed=result.has_embed,
                instances_count=result.instances_count,
                duration_ms=scan_ms,
            )

            save_scan(db_path, normalized_url, result, html)
            log.info(
                "db.save",
                work_id=work_id,
                url=normalized_url,
                tag_detected=result.has_embed,
            )

        table = Table(title="Scan Result")
        table.add_column("Work ID", style="cyan")
        table.add_column("Title", style="magenta")
        table.add_column("Author", style="green")
        table.add_column(
            "AI Embed Found",
            style="bold red" if result.has_embed else "green",
        )
        table.add_column("Instances", justify="right")
        table.add_column("Tools", style="yellow")

        table.add_row(
            result.work_id,
            result.title,
            result.author,
            "YES" if result.has_embed else "NO",
            str(result.instances_count),
            ", ".join(result.detected_tools),
        )
        console.print(table)

        if result.has_embed and show_snippets:
            console.print("\n[bold red]Detected Snippets:[/bold red]")
            for idx, snippet in enumerate(result.snippets):
                console.print(f"  {idx + 1}: {snippet}")

    except RateLimitError as e:
        log.info("error.rate_limit", work_id=work_id)
        console.print(f"[bold red]Rate Limit Error:[/bold red] {e}")
        raise typer.Exit(code=1) from e
    except ScraperError as e:
        log.info("error.scraper", work_id=work_id, error=str(e), error_type=type(e).__name__)
        console.print(f"[bold red]Scraper Error:[/bold red] {e}")
        raise typer.Exit(code=1) from e


def _crawl_cache_hit(record: ScanRecord, work_id: str) -> ScanResult:
    """Build a ScanResult from a cached record and log the cache hit.

    Args:
        record: The cached scan record.
        work_id: The ID of the work being scanned.

    Returns:
        A ScanResult reconstructed from the cached record.
    """
    scan_dt = datetime.fromisoformat(record.time_stamp)
    if scan_dt.tzinfo is None:
        scan_dt = scan_dt.replace(tzinfo=UTC)
    scan_age_seconds = (datetime.now(UTC) - scan_dt).total_seconds()
    log.info(
        "cache.hit",
        work_id=work_id,
        scan_age_seconds=scan_age_seconds,
        has_embed=record.tag_detected,
    )
    return ScanResult(
        work_id=record.work_id or work_id,
        title=record.title or "Unknown Title",
        author=record.author or "Anonymous",
        has_embed=record.tag_detected,
        instances_count=record.instances_count or 0,
        snippets=record.snippets,
        detected_tools=record.detected_tools,
    )


def _crawl_fetch_and_scan(work_id: str, work_url: str, db_path: str) -> ScanResult:
    """Fetch a work over the network, scan it, and persist the result.

    Args:
        work_id: The ID of the work to fetch.
        work_url: The normalized work URL to fetch.
        db_path: Path to the SQLite database.

    Returns:
        The freshly computed ScanResult.
    """
    log.info("fetch.start", work_id=work_id, url=work_url)
    fetch_start = time.monotonic()
    status_code, html = fetch_url(work_url)
    fetch_ms = int((time.monotonic() - fetch_start) * 1000)
    log.info(
        "fetch.complete",
        work_id=work_id,
        status_code=status_code,
        duration_ms=fetch_ms,
        bytes=len(html),
    )

    scan_start = time.monotonic()
    res = scan_work_html(work_id, html)
    scan_ms = int((time.monotonic() - scan_start) * 1000)
    log.info(
        "scan.complete",
        work_id=work_id,
        has_embed=res.has_embed,
        instances_count=res.instances_count,
        duration_ms=scan_ms,
    )

    save_scan(db_path, work_url, res, html)
    log.info("db.save", work_id=work_id, url=work_url, tag_detected=res.has_embed)
    return res


def _print_crawl_result(res: ScanResult, *, cached: bool) -> None:
    """Print the per-work crawl result line.

    Args:
        res: The scan result to summarize.
        cached: Whether this result came from the 24h cache.
    """
    prefix = "[Cached] " if cached else ""
    if res.has_embed:
        console.print(
            f"  [bold red]⚠ {prefix}Detected {res.instances_count} instances in "
            f"'{res.title}' by {res.author}![/bold red]"
        )
    else:
        console.print(f"  [green]✓ {prefix}Clean: '{res.title}' by {res.author}[/green]")


def _crawl_works(
    work_ids: list[str], limit: int, delay: float, db_path: str
) -> tuple[list[ScanResult], int]:
    """Helper to crawl and scan a list of work IDs, using cache where possible.

    Args:
        work_ids: List of work IDs.
        limit: Max number of works to scan.
        delay: Sleep delay between network requests.
        db_path: Path to the SQLite database.

    Returns:
        A tuple of (list of ScanResult, embeds_count).
    """
    results = []
    embeds_count = 0
    scan_limit = min(limit, len(work_ids))
    last_was_network = False

    for idx, work_id in enumerate(work_ids[:scan_limit]):
        work_url = f"https://archiveofourown.org/works/{work_id}?view_full_work=true"
        console.print(f"[{idx + 1}/{scan_limit}] Fetching & scanning work ID {work_id}...")

        try:
            record = is_scanned_within_24h(db_path, work_url)
            if record:
                res = _crawl_cache_hit(record, work_id)
                _print_crawl_result(res, cached=True)
            else:
                log.info("cache.miss", work_id=work_id, url=work_url)
                if last_was_network and delay > 0:
                    time.sleep(delay)
                last_was_network = True

                res = _crawl_fetch_and_scan(work_id, work_url, db_path)
                _print_crawl_result(res, cached=False)

            results.append(res)
            if res.has_embed:
                embeds_count += 1
        except RateLimitError as e:
            log.info("error.rate_limit", work_id=work_id)
            console.print(f"[bold red]Rate Limit Error during crawl:[/bold red] {e}")
            console.print("[yellow]Stopping crawl. Showing results collected so far...[/yellow]")
            break
        except ScraperError as e:
            log.info("error.scraper", work_id=work_id, error=str(e), error_type=type(e).__name__)
            console.print(
                f"[bold yellow]Skipping work ID {work_id} due to error:[/bold yellow] {e}"
            )
            continue

    return results, embeds_count


def _print_summary(results: list[ScanResult], embeds_count: int, show_snippets: bool) -> None:
    """Helper to print the final crawl summary table and snippets.

    Args:
        results: Scanned work results.
        embeds_count: Number of works with AI embeds.
        show_snippets: Whether to print matched paragraph text.
    """
    if not results:
        console.print("[bold yellow]No works were successfully scanned.[/bold yellow]")
        return

    # Print summary table
    table = Table(title=f"Scan Summary (AI Embeds: {embeds_count}/{len(results)})")
    table.add_column("Work ID", style="cyan")
    table.add_column("Title", style="magenta")
    table.add_column("Author", style="green")
    table.add_column(
        "AI Embed Found",
        style="bold red" if embeds_count > 0 else "green",
    )
    table.add_column("Instances", justify="right")
    table.add_column("Tools", style="yellow")

    for res in results:
        table.add_row(
            res.work_id,
            res.title,
            res.author,
            "YES" if res.has_embed else "NO",
            str(res.instances_count),
            ", ".join(res.detected_tools),
        )
    console.print(table)

    if show_snippets:
        for res in results:
            if res.has_embed:
                console.print(f"\n[bold red]Snippets in '{res.title}' ({res.work_id}):[/bold red]")
                for idx, snippet in enumerate(res.snippets):
                    console.print(f"  {idx + 1}: {snippet}")


def _scan_tag_page(url: str, limit: int, delay: float, show_snippets: bool, db_path: str) -> None:
    """Helper to traverse a tag works page and scan matching works.

    Args:
        url: The tag works listing URL.
        limit: Max number of works to scan.
        delay: Sleep interval between requests.
        show_snippets: Whether to print matched paragraph text.
        db_path: Path to the SQLite database.
    """
    try:
        work_ids = fetch_tag_work_ids(url, limit, delay)
    except RateLimitError as e:
        console.print(f"[bold red]Rate Limit Error:[/bold red] {e}")
        raise typer.Exit(code=1) from e
    except ScraperError as e:
        console.print(f"[bold red]Scraper Error:[/bold red] {e}")
        raise typer.Exit(code=1) from e

    total_found = len(work_ids)
    if total_found == 0:
        console.print("[bold yellow]No work IDs found for the provided tag URL.[/bold yellow]")
        return

    console.print(f"Collected {total_found} work IDs. Scanning works...")

    results, embeds_count = _crawl_works(work_ids, total_found, delay, db_path)
    _print_summary(results, embeds_count, show_snippets)


@app.command()
def scan(  # noqa: PLR0913 -- each Typer CLI flag must be its own parameter
    url: str = typer.Argument(..., help="The starting AO3 URL (work or tag works page)"),
    limit: int = typer.Option(
        None, "--limit", "-l", help="Max works to scan when crawling tag pages"
    ),
    delay: float = typer.Option(None, "--delay", "-d", help="Delay in seconds between requests"),
    show_snippets: bool = typer.Option(
        False, "--show-snippets", "-s", help="Show text snippets of matched AI-formatted paragraphs"
    ),
    db: str = typer.Option(None, "--db", help="Path to SQLite database file"),
    verbose: bool = typer.Option(
        False, "--verbose", "-v", help="Emit structured lifecycle logs to stderr"
    ),
) -> None:
    """Scrapes and scans AO3 pages to find works containing AI chatbot HTML formatting artifacts."""
    configure_logging(verbose)
    console.print(f"[bold blue]Starting AO3 AI Formatting Detector on:[/bold blue] {url}")

    # Fallback to config values if not supplied
    settings = get_settings()
    actual_limit = limit if limit is not None else settings.crawler.default_limit
    actual_delay = delay if delay is not None else settings.crawler.default_delay
    actual_db = db if db is not None else settings.database.path

    # Initialize the cache database
    init_db(actual_db)

    normalized = normalize_work_url(url)
    if normalized:
        console.print("[yellow]URL identified as a specific AO3 work. Scanning...[/yellow]")
        work_id = url.split("/works/")[-1].split("/")[0].split("?")[0]
        _scan_single_work(work_id, normalized, show_snippets, actual_db)
    else:
        console.print("[yellow]URL identified as tag/fandom page. Scraping work IDs...[/yellow]")
        _scan_tag_page(url, actual_limit, actual_delay, show_snippets, actual_db)


def _rescan_one_row(actual_db: str, scan_id: int, dry_run: bool) -> tuple[str, ScanResult] | None:
    """Re-scan a single stored row's HTML and optionally persist the result.

    Args:
        actual_db: Path to the SQLite database.
        scan_id: The primary key of the row to re-scan.
        dry_run: When True, detection is computed but not written back.

    Returns:
        A tuple of (work_id, ScanResult), or None if the row no longer exists.
    """
    row = get_raw_html(actual_db, scan_id)
    if row is None:
        return None
    work_id, raw_html = row
    result = scan_work_html(work_id or str(scan_id), raw_html)

    log.info(
        "rescan.item",
        scan_id=scan_id,
        work_id=work_id,
        has_embed=result.has_embed,
        detected_tools=result.detected_tools,
    )

    if not dry_run:
        update_scan_detection(actual_db, scan_id, result)

    return work_id or str(scan_id), result


def _print_rescan_summary(
    tool_works: dict[str, int],
    newly_flagged: list[tuple[str, list[str]]],
    total_flagged: int,
    total_scanned: int,
    dry_run: bool,
) -> None:
    """Print the rescan summary table, newly-flagged list, and outcome notice."""
    table = Table(title=f"Rescan Summary ({total_flagged}/{total_scanned} flagged)")
    table.add_column("Tool", style="yellow")
    table.add_column("Works", justify="right")
    for tool in sorted(tool_works):
        table.add_row(tool, str(tool_works[tool]))
    console.print(table)

    if newly_flagged:
        console.print("\n[bold red]Newly flagged works:[/bold red]")
        for work_id, tools in newly_flagged:
            console.print(f"  {work_id}: {', '.join(tools)}")

    if dry_run:
        console.print("\n[yellow]Dry run: no changes were written to the database.[/yellow]")
    else:
        console.print("\n[bold green]✓ Database updated with rescan results.[/bold green]")


@app.command()
def rescan(
    db: str = typer.Option(None, "--db", help="Path to SQLite database file"),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Preview detection changes without writing them to the database",
    ),
    verbose: bool = typer.Option(
        False, "--verbose", "-v", help="Emit structured lifecycle logs to stderr"
    ),
) -> None:
    """Re-runs detection over already-stored HTML, without re-crawling AO3.

    Useful after adding or changing detector patterns in config.yml: every
    previously scraped work is re-scanned against the current detector set
    and, unless --dry-run is given, the stored tag_detected/instances_count/
    snippets/detected_tools columns are refreshed to match.
    """
    configure_logging(verbose)
    settings = get_settings()
    actual_db = db if db is not None else settings.database.path

    init_db(actual_db)

    scan_ids = get_scan_ids(actual_db)
    if not scan_ids:
        console.print("[bold yellow]No stored scans found to rescan.[/bold yellow]")
        return

    console.print(f"[bold blue]Rescanning {len(scan_ids)} stored works...[/bold blue]")

    tool_works: dict[str, int] = {}
    newly_flagged: list[tuple[str, list[str]]] = []
    total_flagged = 0

    for scan_id, was_detected in scan_ids:
        outcome = _rescan_one_row(actual_db, scan_id, dry_run)
        if outcome is None:
            continue
        work_id, result = outcome

        if result.has_embed:
            total_flagged += 1
            for tool in result.detected_tools:
                tool_works[tool] = tool_works.get(tool, 0) + 1
            if not was_detected:
                newly_flagged.append((work_id, result.detected_tools))

    _print_rescan_summary(tool_works, newly_flagged, total_flagged, len(scan_ids), dry_run)


@app.command()
def report(
    db: str = typer.Option(None, "--db", help="Path to SQLite database file"),
    output: str = typer.Option(
        "report.html",
        "--output",
        "-o",
        help="Path to write the generated HTML report",
    ),
) -> None:
    """Generates a summary HTML dashboard report based on the scan database."""
    settings = get_settings()
    actual_db = db if db is not None else settings.database.path

    # Initialize/migrate database schema if needed
    init_db(actual_db)

    console.print(f"[bold blue]Loading database from:[/bold blue] {actual_db}")
    try:
        generate_html_report(actual_db, output)
        console.print(f"[bold green]✓ Report generated successfully at:[/bold green] {output}")
    except FileNotFoundError as e:
        console.print(f"[bold red]Error:[/bold red] {e}")
        raise typer.Exit(code=1) from e


@app.callback()
def main() -> None:
    """A CLI tool to scan AO3 works for AI chatbot HTML formatting artifacts."""
