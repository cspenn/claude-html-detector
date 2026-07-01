# Claude HTML Detector 🕵️‍♂️✨

[![Python Version](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Code Style: Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-strict-blue)](https://mypy.readthedocs.io/en/stable/)

A highly efficient, polite scraper and scanner designed to traverse Archive of Our Own (AO3) tag indices or individual works to identify and archive fanworks containing Claude-specific HTML formatting artifacts (`font-claude-response-body`).

---

## 💡 Why This Exists

When users copy-paste raw text directly from the Anthropic Claude chat interface into the AO3 Rich Text editor, it brings along hidden styling classes. Specifically, Claude wraps paragraph elements in:
* `class="font-claude-response-body break-words whitespace-normal"`
* `class="font-claude-response-body"`

These CSS styles are unique to Claude's web interface and leave a permanent "fingerprint" in the published story's HTML. This tool automatically crawls works to find these elements, helping to detect AI-generated content signature traces.

---

## 🛠 Features

- **Subprocess Curl Scraper**: Uses plain system `/usr/bin/curl` to bypass standard scrapers blocking, configured with configurable connect and read timeouts.
- **BeautifulSoup Scanner**: Normalizes specific work URLs to the canonical `?view_full_work=true` to ensure chapters are scanned in one request, parsing titles, authors, and text snippets.
- **Paginated Tag Crawling**: Crawls fandom or tag listings (e.g. `/tags/.../works`) page-by-page to collect all work IDs, respecting user-defined limits.
- **SQLite scan Archiver**: Automatically archives scan history and the raw work HTML as proof.
- **24-Hour scan Caching**: Checks the SQLite database before crawling a work. If the work was scanned within the last 24 hours, it bypasses the network fetch and returns the cached result instantly.
- **Rich Console Interface**: Prints beautiful tables, status notifications, and highlighted snippets directly in your terminal.

---

## 🚀 Getting Started

### Prerequisites

This project is built using Python 3.12+ and uses [uv](https://github.com/astral-sh/uv) as the package manager.

### Installation

1. **Clone the repository**:
   ```bash
   git clone https://github.com/cspenn/claude-html-detector.git
   cd claude-html-detector
   ```

2. **Sync the dependencies**:
   ```bash
   uv sync
   ```

3. **Verify the installation**:
   Ensure the unit tests are passing:
   ```bash
   uv run pytest tests/
   ```

---

## ⚙️ Configuration

The application loads its default values from `config.yml` in the root of the workspace. You can edit this file to customize defaults:

```yaml
app:
  user_agent: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) ..."
  timeout_connect: 10
  timeout_max: 30

crawler:
  default_limit: 20
  default_delay: 2.0

database:
  path: "scans.db"
```

---

## 📖 Usage

Run the scanner using the main wrapper:

### 1. Scan a Specific Work
Scans a single story and shows matched snippets (if any):
```bash
PYTHONPATH=src uv run python -m claude_detector.main scan "https://archiveofourown.org/works/81457401" --show-snippets
```

### 2. Crawl a Fandom or Tag Page
Scans the works matching a tag up to a specific limit, with a request delay interval:
```bash
PYTHONPATH=src uv run python -m claude_detector.main scan "https://archiveofourown.org/tags/Stranger%20Things/works" --limit 50 --delay 2.0
```

### 3. CLI Command Options
```text
Usage: python -m claude_detector.main scan [OPTIONS] URL

Arguments:
  URL  The starting AO3 URL (work or tag works page)  [required]

Options:
  -l, --limit INTEGER  Max works to scan when crawling tag pages
  -d, --delay FLOAT    Delay in seconds between requests
  -s, --show-snippets  Show text snippets of matched Claude paragraphs
  --db TEXT            Path to SQLite database file
  --help               Show this message and exit.

Usage: python -m claude_detector.main report [OPTIONS]

Options:
  --db TEXT        Path to SQLite database file  [default: scans.db]
  -o, --output TEXT  Path to write the generated HTML report  [default: report.html]
  --help           Show this message and exit.
```

### 4. Generate the HTML Dashboard

After scanning, build the standalone dashboard report (with performance comparison of
flagged vs. clean works by kudos / comments / hits):

```bash
PYTHONPATH=src uv run python -m claude_detector.main report --db scans.db --output report.html
```

---

## 🗄 Database Schema

The database stores scans in the `scans` table:

| Column | Type | Description |
| :--- | :--- | :--- |
| `id` | `INTEGER` | Autoincrement primary key. |
| `url` | `TEXT` | Normalized canonical work URL. |
| `tag_detected` | `BOOLEAN` | True if Claude CSS embeds were found. |
| `time_stamp` | `TEXT` | UTC ISO-8601 timestamp of the scan. |
| `raw_html` | `TEXT` | Proof of scan (raw HTML content fetched). |
| `work_id` | `TEXT` | AO3 work ID. |
| `title` | `TEXT` | Parsed work title. |
| `author` | `TEXT` | Parsed author name (fallback: Anonymous). |
| `fandoms` | `TEXT` | Comma-joined fandom tags from the work metadata block. |
| `kudos` | `INTEGER` | Kudos count from the `<dd class="kudos">` stats block. |
| `comments` | `INTEGER` | Comments count from the `<dd class="comments">` stats block. |
| `hits` | `INTEGER` | Hits count from the `<dd class="hits">` stats block. |
| `instances_count` | `INTEGER` | Number of Claude font signature matches. |
| `snippets` | `TEXT` | JSON array of matched text snippets. |

---

## ⚖️ Responsible Use

This tool fetches content from [Archive of Our Own](https://archiveofourown.org/), a
volunteer-run archive. Please respect their [Terms of Service](https://archiveofourown.org/tos)
and keep request delays (`--delay`) at polite, non-abusive intervals. Scan output
(`scans.db`, `report.html`) captures excerpts and metadata from other people's creative work and
is intentionally excluded from version control (see `.gitignore`) — it's meant for your own local
research, not for publishing lists of individual authors or works.

---

## 🧪 Development & Quality Gates

The project maintains high code quality standards. Run individual checks manually or use the gateway:

- **Formatting check**: `uv run ruff format src/ tests/`
- **Linting check**: `uv run ruff check src/ tests/`
- **Type check**: `uv run mypy --strict src/ tests/`
- **Test coverage (100% target)**: `uv run pytest tests/ --cov=src --cov-report=term-missing`
- **Security scan**: `uv run bandit -r src/`
- **Dependency check**: `uv run deptry .`
