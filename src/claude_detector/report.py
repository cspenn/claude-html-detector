"""Module to generate premium HTML reports from the scanner database."""

from __future__ import annotations

import html
import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any


def _median(lst: list[int]) -> float:
    """Calculate the median of a list of integers."""
    if not lst:
        return 0.0
    s = sorted(lst)
    n = len(s)
    if n % 2 == 1:
        return float(s[n // 2])
    return (s[(n - 2) // 2] + s[n // 2]) / 2.0


def _parse_json_list(raw: str | None) -> list[str]:
    """Parse a JSON-encoded list column value, tolerating missing/invalid data."""
    if not raw:
        return []
    try:
        parsed: list[str] = json.loads(raw)
    except json.JSONDecodeError:
        return []
    else:
        return parsed


def _row_to_work_data(row: sqlite3.Row, tools_flagged: Counter[str]) -> dict[str, Any]:
    """Convert a scan row into its JSON-serializable work dict.

    Also tallies any detected tools from a flagged row into tools_flagged.
    """
    detected_tools_list = _parse_json_list(row["detected_tools"])
    if row["tag_detected"]:
        for tool in detected_tools_list:
            tools_flagged[tool] += 1

    return {
        "work_id": row["work_id"] or "",
        "url": row["url"],
        "title": row["title"] or "Unknown Title",
        "author": row["author"] or "Anonymous",
        "fandoms": row["fandoms"] or "Unknown Fandom",
        "kudos": row["kudos"] or 0,
        "comments": row["comments"] or 0,
        "hits": row["hits"] or 0,
        "tag_detected": bool(row["tag_detected"]),
        "instances_count": row["instances_count"] or 0,
        "time_stamp": row["time_stamp"],
        "snippets": _parse_json_list(row["snippets"]),
        "detected_tools": detected_tools_list,
    }


def _get_report_data(db_path: Path) -> dict[str, Any]:
    """Retrieve and aggregate statistics from the SQLite scan database."""
    # Fetch latest scan records for each unique work URL
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT s1.id, s1.url, s1.tag_detected, s1.time_stamp, s1.work_id,
                   s1.title, s1.author, s1.fandoms, s1.kudos, s1.comments, s1.hits,
                   s1.instances_count, s1.snippets, s1.detected_tools
            FROM scans s1
            INNER JOIN (
                SELECT url, MAX(datetime(time_stamp)) as max_ts
                FROM scans
                GROUP BY url
            ) s2 ON s1.url = s2.url AND datetime(s1.time_stamp) = s2.max_ts
            ORDER BY s1.tag_detected DESC, s1.instances_count DESC, datetime(s1.time_stamp) DESC
            """
        )
        rows = cursor.fetchall()

    total_scanned = len(rows)
    flagged_works = sum(1 for r in rows if r["tag_detected"])
    clean_works = total_scanned - flagged_works
    flag_rate = (flagged_works / total_scanned * 100) if total_scanned > 0 else 0.0
    total_instances = sum(r["instances_count"] or 0 for r in rows)

    # Fandom statistics
    fandoms_scanned: Counter[str] = Counter()
    fandoms_flagged: Counter[str] = Counter()
    for r in rows:
        fandoms_str = r["fandoms"] or "Unknown Fandom"
        parts = [p.strip() for p in fandoms_str.split(",") if p.strip()]
        for part in parts:
            fandoms_scanned[part] += 1
            if r["tag_detected"]:
                fandoms_flagged[part] += 1

    top_flagged_fandoms = fandoms_flagged.most_common(5)
    max_fandom_flags = top_flagged_fandoms[0][1] if top_flagged_fandoms else 1

    # Author statistics
    authors_flagged: Counter[str] = Counter()
    for r in rows:
        if r["tag_detected"]:
            authors_flagged[r["author"] or "Anonymous"] += 1

    top_flagged_authors = authors_flagged.most_common(5)

    # AI tool attribution statistics, tallied while building works_data below
    tools_flagged: Counter[str] = Counter()
    works_data = [_row_to_work_data(r, tools_flagged) for r in rows]

    top_flagged_tools = tools_flagged.most_common()
    max_tool_flags = top_flagged_tools[0][1] if top_flagged_tools else 1

    # Performance comparison statistics
    kudos_flagged = [w["kudos"] for w in works_data if w["tag_detected"]]
    kudos_clean = [w["kudos"] for w in works_data if not w["tag_detected"]]
    comments_flagged = [w["comments"] for w in works_data if w["tag_detected"]]
    comments_clean = [w["comments"] for w in works_data if not w["tag_detected"]]
    hits_flagged = [w["hits"] for w in works_data if w["tag_detected"]]
    hits_clean = [w["hits"] for w in works_data if not w["tag_detected"]]

    comparison_stats = {
        "kudos": {
            "flagged_total": sum(kudos_flagged),
            "flagged_median": _median(kudos_flagged),
            "clean_total": sum(kudos_clean),
            "clean_median": _median(kudos_clean),
        },
        "comments": {
            "flagged_total": sum(comments_flagged),
            "flagged_median": _median(comments_flagged),
            "clean_total": sum(comments_clean),
            "clean_median": _median(comments_clean),
        },
        "hits": {
            "flagged_total": sum(hits_flagged),
            "flagged_median": _median(hits_flagged),
            "clean_total": sum(hits_clean),
            "clean_median": _median(hits_clean),
        },
    }

    return {
        "total_scanned": total_scanned,
        "flagged_works": flagged_works,
        "clean_works": clean_works,
        "flag_rate": flag_rate,
        "total_instances": total_instances,
        "top_flagged_fandoms": top_flagged_fandoms,
        "max_fandom_flags": max_fandom_flags,
        "top_flagged_authors": top_flagged_authors,
        "top_flagged_tools": top_flagged_tools,
        "max_tool_flags": max_tool_flags,
        "works_data": works_data,
        "comparison_stats": comparison_stats,
    }


def _generate_bar_chart(items: list[tuple[str, int]], max_flags: int, empty_message: str) -> str:
    """Generate horizontal bar chart elements for a list of (label, count) pairs."""
    if not items:
        return f"<p class='no-data'>{html.escape(empty_message)}</p>"

    bars = []
    for f_name, f_count in items:
        pct = (f_count / max_flags) * 100
        bars.append(
            f'<div class="chart-bar-item">'
            f'  <div class="chart-bar-header">'
            f'    <span class="chart-bar-label">{html.escape(f_name)}</span>'
            f'    <span class="chart-bar-val">{f_count} flagged</span>'
            f"  </div>"
            f'  <div class="chart-bar-track">'
            f'    <div class="chart-bar-fill" style="width: {pct}%"></div>'
            f"  </div>"
            f"</div>"
        )
    return "".join(bars)


def _generate_author_list(top_flagged_authors: list[tuple[str, int]]) -> str:
    """Generate the author badge list elements."""
    if not top_flagged_authors:
        return "<p class='no-data'>No flagged authors found.</p>"

    items = []
    for a_name, a_count in top_flagged_authors:
        items.append(
            f'<li class="author-item">'
            f'  <span class="author-name">{html.escape(a_name)}</span>'
            f'  <span class="badge badge-red">{a_count} flagged works</span>'
            f"</li>"
        )
    return "".join(items)


def generate_html_report(db_path: str | Path, output_path: str | Path) -> None:
    """Generate a standalone HTML dashboard report of the scan database results.

    Args:
        db_path: Path to the SQLite database file.
        output_path: Path to write the output HTML file.
    """
    db_path = Path(db_path)
    output_path = Path(output_path)

    if not db_path.exists():
        raise FileNotFoundError(str(db_path))

    data = _get_report_data(db_path)
    fandom_chart_content = _generate_bar_chart(
        data["top_flagged_fandoms"], data["max_fandom_flags"], "No flagged fandoms found."
    )
    tool_chart_content = _generate_bar_chart(
        data["top_flagged_tools"], data["max_tool_flags"], "No AI tools detected."
    )
    author_list_content = _generate_author_list(data["top_flagged_authors"])
    works_json_str = json.dumps(data["works_data"])
    stats = data["comparison_stats"]

    k_flagged_med = stats["kudos"]["flagged_median"]
    k_flagged_tot = stats["kudos"]["flagged_total"]
    k_clean_med = stats["kudos"]["clean_median"]
    k_clean_tot = stats["kudos"]["clean_total"]

    c_flagged_med = stats["comments"]["flagged_median"]
    c_flagged_tot = stats["comments"]["flagged_total"]
    c_clean_med = stats["comments"]["clean_median"]
    c_clean_tot = stats["comments"]["clean_total"]

    h_flagged_med = stats["hits"]["flagged_median"]
    h_flagged_tot = stats["hits"]["flagged_total"]
    h_clean_med = stats["hits"]["clean_median"]
    h_clean_tot = stats["hits"]["clean_total"]

    font_link = (
        '<link href="https://fonts.googleapis.com/'
        "css2?family=Plus+Jakarta+Sans:wght@300;400;500;600;700"
        '&display=swap" rel="stylesheet">'
    )

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>AO3 AI Formatting Detector Summary Report</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    {font_link}
    <style>
        :root {{
            --bg-color: #0d0f12;
            --card-bg: rgba(22, 28, 36, 0.6);
            --card-border: rgba(255, 255, 255, 0.08);
            --text-main: #f3f4f6;
            --text-muted: #9ca3af;
            --accent-blue: #3b82f6;
            --accent-red: #ef4444;
            --accent-green: #10b981;
            --accent-yellow: #f59e0b;
            --glass-blur: blur(16px);
        }}

        * {{
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }}

        body {{
            font-family: 'Plus Jakarta Sans', sans-serif;
            background-color: var(--bg-color);
            color: var(--text-main);
            min-height: 100vh;
            padding: 2.5rem 1.5rem;
            line-height: 1.5;
            background-image:
                radial-gradient(at 0% 0%, rgba(59, 130, 246, 0.1) 0px, transparent 50%),
                radial-gradient(at 100% 0%, rgba(239, 68, 68, 0.05) 0px, transparent 50%);
            background-attachment: fixed;
        }}

        .container {{
            max-width: 1200px;
            margin: 0 auto;
        }}

        header {{
            margin-bottom: 2.5rem;
            text-align: center;
        }}

        h1 {{
            font-size: 2.5rem;
            font-weight: 700;
            margin-bottom: 0.5rem;
            background: linear-gradient(135deg, #fff 30%, var(--accent-blue) 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}

        .subtitle {{
            color: var(--text-muted);
            font-size: 1.1rem;
        }}

        /* Metrics grid */
        .metrics-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 1.5rem;
            margin-bottom: 2.5rem;
        }}

        .card {{
            background: var(--card-bg);
            border: 1px solid var(--card-border);
            border-radius: 16px;
            padding: 1.5rem;
            backdrop-filter: var(--glass-blur);
            box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.37);
        }}

        .metric-card {{
            position: relative;
            overflow: hidden;
            display: flex;
            flex-direction: column;
        }}

        .metric-label {{
            font-size: 0.85rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: var(--text-muted);
            margin-bottom: 0.5rem;
        }}

        .metric-value {{
            font-size: 2.2rem;
            font-weight: 700;
        }}

        .metric-value.red {{ color: var(--accent-red); }}
        .metric-value.green {{ color: var(--accent-green); }}
        .metric-value.blue {{ color: var(--accent-blue); }}

        /* Top Charts section */
        .charts-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(350px, 1fr));
            gap: 1.5rem;
            margin-bottom: 2.5rem;
        }}

        .card-title {{
            font-size: 1.2rem;
            font-weight: 600;
            margin-bottom: 1.25rem;
            border-bottom: 1px solid var(--card-border);
            padding-bottom: 0.75rem;
        }}

        /* Bar chart styling */
        .chart-bars {{
            display: flex;
            flex-direction: column;
            gap: 1.25rem;
        }}

        .chart-bar-item {{
            display: flex;
            flex-direction: column;
            gap: 0.35rem;
        }}

        .chart-bar-header {{
            display: flex;
            justify-content: space-between;
            font-size: 0.9rem;
        }}

        .chart-bar-label {{
            font-weight: 500;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            max-width: 75%;
        }}

        .chart-bar-val {{
            color: var(--text-muted);
        }}

        .chart-bar-track {{
            background: rgba(255, 255, 255, 0.05);
            border-radius: 4px;
            height: 8px;
            width: 100%;
            overflow: hidden;
        }}

        .chart-bar-fill {{
            background: linear-gradient(90deg, var(--accent-blue), var(--accent-red));
            height: 100%;
            border-radius: 4px;
            transition: width 0.5s ease-out;
        }}

        /* Author list styling */
        .author-list {{
            list-style: none;
            display: flex;
            flex-direction: column;
            gap: 1rem;
        }}

        .author-item {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 0.75rem 1rem;
            background: rgba(255, 255, 255, 0.02);
            border-radius: 8px;
            border: 1px solid rgba(255, 255, 255, 0.03);
        }}

        .author-name {{
            font-weight: 500;
        }}

        .badge {{
            font-size: 0.75rem;
            font-weight: 600;
            padding: 0.25rem 0.6rem;
            border-radius: 9999px;
        }}

        .badge-red {{
            background: rgba(239, 68, 68, 0.15);
            color: #f87171;
            border: 1px solid rgba(239, 68, 68, 0.2);
        }}

        .badge-green {{
            background: rgba(16, 185, 129, 0.15);
            color: #34d399;
            border: 1px solid rgba(16, 185, 129, 0.2);
        }}

        .no-data {{
            color: var(--text-muted);
            text-align: center;
            padding: 2rem 0;
            font-style: italic;
        }}

        /* Performance comparison styling */
        .comparison-table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 1rem;
            font-size: 0.95rem;
        }}

        .comparison-table th {{
            text-align: left;
            padding: 0.75rem 1rem;
            color: var(--text-muted);
            font-weight: 600;
            border-bottom: 1px solid var(--card-border);
        }}

        .comparison-table td {{
            padding: 1rem;
            border-bottom: 1px solid rgba(255, 255, 255, 0.03);
        }}

        .comparison-table tr:last-child td {{
            border-bottom: none;
        }}

        .metric-name {{
            font-weight: 600;
            color: #d1d5db;
        }}

        .metric-val {{
            font-weight: 500;
        }}

        .metric-val.red {{ color: #f87171; }}
        .metric-val.green {{ color: #34d399; }}

        .work-stats {{
            font-size: 0.8rem;
            color: var(--text-muted);
            margin-top: 0.5rem;
            display: flex;
            gap: 1rem;
        }}

        /* Controls / Filter section */
        .filter-controls {{
            display: flex;
            flex-wrap: wrap;
            gap: 1rem;
            margin-bottom: 1.5rem;
        }}

        .search-input {{
            flex: 1;
            min-width: 250px;
            background: rgba(255, 255, 255, 0.05);
            border: 1px solid var(--card-border);
            border-radius: 8px;
            padding: 0.75rem 1rem;
            color: var(--text-main);
            font-family: inherit;
            font-size: 0.95rem;
            transition: all 0.2s;
        }}

        .search-input:focus {{
            outline: none;
            border-color: var(--accent-blue);
            background: rgba(255, 255, 255, 0.08);
            box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.25);
        }}

        .select-filter {{
            background: rgba(255, 255, 255, 0.05);
            border: 1px solid var(--card-border);
            border-radius: 8px;
            padding: 0.75rem 1.5rem;
            color: var(--text-main);
            font-family: inherit;
            font-size: 0.95rem;
            cursor: pointer;
            transition: all 0.2s;
        }}

        .select-filter:focus {{
            outline: none;
            border-color: var(--accent-blue);
        }}

        /* Scan results list */
        .results-container {{
            display: flex;
            flex-direction: column;
            gap: 1.25rem;
        }}

        .work-card {{
            transition: all 0.2s ease-in-out;
        }}

        .work-card:hover {{
            transform: translateY(-2px);
            border-color: rgba(255, 255, 255, 0.15);
        }}

        .work-header {{
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            flex-wrap: wrap;
            gap: 1rem;
            cursor: pointer;
        }}

        .work-meta {{
            flex: 1;
            min-width: 280px;
        }}

        .work-title-link {{
            color: var(--text-main);
            text-decoration: none;
            font-size: 1.25rem;
            font-weight: 600;
            display: inline-flex;
            align-items: center;
            gap: 0.5rem;
            transition: color 0.2s;
        }}

        .work-title-link:hover {{
            color: var(--accent-blue);
        }}

        .work-author {{
            color: var(--text-muted);
            font-size: 0.95rem;
            margin-top: 0.25rem;
        }}

        .work-tags {{
            margin-top: 0.75rem;
            display: flex;
            flex-wrap: wrap;
            gap: 0.5rem;
        }}

        .snippet-tools {{
            margin-top: 0;
            margin-bottom: 0.75rem;
        }}

        .work-tag {{
            font-size: 0.75rem;
            background: rgba(255, 255, 255, 0.05);
            color: #d1d5db;
            padding: 0.2rem 0.5rem;
            border-radius: 4px;
            border: 1px solid rgba(255, 255, 255, 0.05);
        }}

        .work-status-panel {{
            display: flex;
            flex-direction: column;
            align-items: flex-end;
            gap: 0.5rem;
        }}

        .work-time {{
            font-size: 0.75rem;
            color: var(--text-muted);
        }}

        /* Collapsible Snippets */
        .snippets-drawer {{
            margin-top: 1rem;
            padding-top: 1rem;
            border-top: 1px dashed var(--card-border);
            display: none;
        }}

        .snippets-drawer.open {{
            display: block;
            animation: fadeIn 0.25s ease-out;
        }}

        .snippets-title {{
            font-size: 0.9rem;
            font-weight: 600;
            color: var(--accent-red);
            margin-bottom: 0.75rem;
        }}

        .snippet-box {{
            background: rgba(0, 0, 0, 0.25);
            border-left: 3px solid var(--accent-red);
            padding: 0.75rem 1rem;
            border-radius: 0 8px 8px 0;
            font-family: inherit;
            font-size: 0.9rem;
            color: #e5e7eb;
            margin-bottom: 0.75rem;
            white-space: pre-wrap;
        }}

        @keyframes fadeIn {{
            from {{ opacity: 0; transform: translateY(4px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}

        @media (max-width: 600px) {{
            .work-header {{
                flex-direction: column;
            }}
            .work-status-panel {{
                align-items: flex-start;
                margin-top: 0.5rem;
            }}
        }}
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>AO3 AI Formatting Detector</h1>
            <p class="subtitle">Summary Scan Report Dashboard</p>
        </header>

        <!-- Metrics Section -->
        <section class="metrics-grid">
            <div class="card metric-card">
                <span class="metric-label">Total Scanned</span>
                <span class="metric-value blue">{data["total_scanned"]}</span>
            </div>
            <div class="card metric-card">
                <span class="metric-label">AI Flagged</span>
                <span class="metric-value red">{data["flagged_works"]}</span>
            </div>
            <div class="card metric-card">
                <span class="metric-label">Clean Works</span>
                <span class="metric-value green">{data["clean_works"]}</span>
            </div>
            <div class="card metric-card">
                <span class="metric-label">Flag Rate</span>
                <span class="metric-value">{data["flag_rate"]:.1f}%</span>
            </div>
            <div class="card metric-card">
                <span class="metric-label">Total AI Paragraphs</span>
                <span class="metric-value" style="color: var(--accent-yellow);">
                    {data["total_instances"]}
                </span>
            </div>
        </section>

        <!-- Performance Comparison section -->
        <section class="card" style="margin-bottom: 2.5rem;">
            <h3 class="card-title">Performance Comparison (AI Flagged vs. Clean)</h3>
            <table class="comparison-table">
                <thead>
                    <tr>
                        <th>Metric</th>
                        <th>AI Flagged Works (Median / Total)</th>
                        <th>Clean Works (Median / Total)</th>
                    </tr>
                </thead>
                <tbody>
                    <tr>
                        <td class="metric-name">Kudos</td>
                        <td class="metric-val red">
                            {k_flagged_med:.1f} / {k_flagged_tot}
                        </td>
                        <td class="metric-val green">
                            {k_clean_med:.1f} / {k_clean_tot}
                        </td>
                    </tr>
                    <tr>
                        <td class="metric-name">Comments</td>
                        <td class="metric-val red">
                            {c_flagged_med:.1f} / {c_flagged_tot}
                        </td>
                        <td class="metric-val green">
                            {c_clean_med:.1f} / {c_clean_tot}
                        </td>
                    </tr>
                    <tr>
                        <td class="metric-name">Hits</td>
                        <td class="metric-val red">
                            {h_flagged_med:.1f} / {h_flagged_tot}
                        </td>
                        <td class="metric-val green">
                            {h_clean_med:.1f} / {h_clean_tot}
                        </td>
                    </tr>
                </tbody>
            </table>
        </section>

        <!-- Charts / Aggregate Lists -->
        <section class="charts-grid">
            <div class="card">
                <h3 class="card-title">Detections by AI Tool</h3>
                <div class="chart-bars">
                    {tool_chart_content}
                </div>
            </div>
            <div class="card">
                <h3 class="card-title">Top Flagged Fandoms</h3>
                <div class="chart-bars">
                    {fandom_chart_content}
                </div>
            </div>
            <div class="card">
                <h3 class="card-title">Top Flagged Authors</h3>
                <ul class="author-list">
                    {author_list_content}
                </ul>
            </div>
        </section>

        <!-- Scan Listing Section -->
        <section class="card" style="margin-bottom: 2rem;">
            <h3 class="card-title" style="border-bottom: none; margin-bottom: 0.5rem;">
                Scanned works archive
            </h3>

            <div class="filter-controls">
                <input type="text" id="searchInput" class="search-input"
                       placeholder="Search by title, author, or fandom...">
                <select id="statusFilter" class="select-filter">
                    <option value="all">Show All Works</option>
                    <option value="flagged">Show Flagged Only</option>
                    <option value="clean">Show Clean Only</option>
                </select>
            </div>

            <div id="resultsList" class="results-container">
                <!-- Javascript will populate rows here -->
            </div>
        </section>
    </div>

    <script>
        // Inject serialized scan database rows
        const worksData = {works_json_str};

        const searchInput = document.getElementById('searchInput');
        const statusFilter = document.getElementById('statusFilter');
        const resultsList = document.getElementById('resultsList');

        function renderWorks() {{
            const query = searchInput.value.toLowerCase();
            const filter = statusFilter.value;
            resultsList.innerHTML = '';

            const filtered = worksData.filter(work => {{
                const textMatch =
                    work.title.toLowerCase().includes(query) ||
                    work.author.toLowerCase().includes(query) ||
                    work.fandoms.toLowerCase().includes(query);

                let statusMatch = true;
                if (filter === 'flagged') {{
                    statusMatch = work.tag_detected;
                }} else if (filter === 'clean') {{
                    statusMatch = !work.tag_detected;
                }}

                return textMatch && statusMatch;
            }});

            if (filtered.length === 0) {{
                resultsList.innerHTML = '<p class="no-data">No matching scan records found.</p>';
                return;
            }}

            filtered.forEach(work => {{
                const card = document.createElement('div');
                card.className = 'card work-card';

                const timeString = new Date(work.time_stamp).toLocaleString();
                const badgeClass = work.tag_detected ? 'badge-red' : 'badge-green';
                const badgeText = work.tag_detected ?
                    `FLAGGED (${{work.instances_count}} embeds)` : 'CLEAN';

                const tags = work.fandoms.split(',')
                    .map(t => t.trim())
                    .filter(t => t.length > 0)
                    .map(t => `<span class="work-tag">${{t}}</span>`)
                    .join(' ');

                const toolTags = (work.detected_tools || [])
                    .map(t => `<span class="work-tag">${{t}}</span>`)
                    .join(' ');

                const statsHtml = `
                    <div class="work-stats">
                        <span>❤️ <strong>${{work.kudos}}</strong> Kudos</span>
                        <span>💬 <strong>${{work.comments}}</strong> Comments</span>
                        <span>👁️ <strong>${{work.hits}}</strong> Hits</span>
                    </div>
                `;

                let snippetsHtml = '';
                if (work.tag_detected && work.snippets && work.snippets.length > 0) {{
                    const snippetBoxes = work.snippets
                        .map(s => `<div class="snippet-box">${{s}}</div>`)
                        .join('');
                    const toolTagsHtml = toolTags
                        ? `<div class="work-tags snippet-tools">${{toolTags}}</div>`
                        : '';
                    snippetsHtml = `
                        <div class="snippets-drawer" id="drawer-${{work.work_id}}">
                            <div class="snippets-title">Flagged AI Paragraph Snippets:</div>
                            ${{toolTagsHtml}}
                            ${{snippetBoxes}}
                        </div>
                    `;
                }}

                card.innerHTML = `
                    <div class="work-header" onclick="toggleDrawer('${{work.work_id}}')">
                        <div class="work-meta">
                            <a href="${{work.url}}" target="_blank" class="work-title-link"
                               onclick="event.stopPropagation()">
                                ${{work.title}}
                            </a>
                            <div class="work-author">by ${{work.author}}</div>
                            <div class="work-tags">${{tags}}</div>
                            ${{statsHtml}}
                        </div>
                        <div class="work-status-panel">
                            <span class="badge ${{badgeClass}}">${{badgeText}}</span>
                            <span class="work-time">${{timeString}}</span>
                        </div>
                    </div>
                    ${{snippetsHtml}}
                `;

                resultsList.appendChild(card);
            }});
        }}

        function toggleDrawer(workId) {{
            const drawer = document.getElementById(`drawer-${{workId}}`);
            if (drawer) {{
                drawer.classList.toggle('open');
            }}
        }}

        searchInput.addEventListener('input', renderWorks);
        statusFilter.addEventListener('change', renderWorks);

        renderWorks();
    </script>
</body>
</html>
"""

    output_path.write_text(html_content, encoding="utf-8")
