# AO3 AI Formatting Detector 🕵️‍♂️✨

[![Python Version](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Code Style: Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-strict-blue)](https://mypy.readthedocs.io/en/stable/)

A highly efficient, polite scraper and scanner designed to traverse Archive of Our Own (AO3) tag indices or individual works to identify and archive fanworks containing AI chatbot copy-paste HTML formatting artifacts, with per-tool attribution across Claude, ChatGPT, DeepSeek, Gemini, and Qwen.

---

## 💡 Why This Exists

When users copy-paste raw text directly from an AI chat interface into the AO3 Rich Text editor, it often brings along hidden styling classes or data attributes. For example, Claude wraps paragraph elements in:
* `class="font-claude-response-body break-words whitespace-normal"`
* `class="font-claude-response-body"`

Other tools leave their own tells — DeepSeek's `ds-markdown-paragraph` class, Qwen's `qwen-markdown-*`/`qwen-chat-markdown-*` classes, ChatGPT's paired `data-start`/`data-end` attributes, and Gemini's `data-path-to-node` attribute. These are unique to each tool's web interface and leave a permanent "fingerprint" in the published story's HTML. This tool automatically crawls works to find these elements and reports which AI tool each match came from, helping to detect AI-generated content signature traces.

**Note on AO3's HTML sanitizer**: AO3 preserves `class` attributes but strips arbitrary `data-*` attributes from pasted rich text. In practice this means the class-based detectors (Claude, DeepSeek, Qwen) reliably match content pasted into AO3, while the attribute-based detectors (ChatGPT, Gemini) are included for correctness and for use against non-AO3 HTML, but will not match content that has gone through AO3's editor.

**Note on nested-element counting**: Qwen and Gemini markers can appear on both a parent element and its nested children (e.g. Qwen's `<div class="qwen-markdown-paragraph"><span class="qwen-markdown-text">...</span></div>`, or Gemini's `<p data-path-to-node="0">` wrapping a `<b data-path-to-node="0">`). Both elements match independently, so `instances_count` counts overlapping elements and `snippets` may duplicate parent/child text for these two tools. This is a defensible "elements matched" count, but it isn't a count of distinct pasted paragraphs.

---

## 🛠 Features

- **Multi-Tool Detection**: A configurable detector registry (see `config.yml`) checks for Claude, ChatGPT, DeepSeek, Gemini, and Qwen copy-paste markers in a single pass, and reports which tool(s) matched each work.
- **Subprocess Curl Scraper**: Uses plain system `/usr/bin/curl` to bypass standard scrapers blocking, configured with configurable connect and read timeouts.
- **BeautifulSoup Scanner**: Normalizes specific work URLs to the canonical `?view_full_work=true` to ensure chapters are scanned in one request, parsing titles, authors, and text snippets.
- **Paginated Tag Crawling**: Crawls fandom or tag listings (e.g. `/tags/.../works`) page-by-page to collect all work IDs, respecting user-defined limits.
- **SQLite scan Archiver**: Automatically archives scan history and the raw work HTML as proof.
- **24-Hour scan Caching**: Checks the SQLite database before crawling a work. If the work was scanned within the last 24 hours, it bypasses the network fetch and returns the cached result instantly.
- **Offline Rescan**: Re-runs detection over already-archived HTML (no re-crawling) — useful after adding or tuning detector patterns in `config.yml`. See `rescan` below.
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

# AI chatbot copy-paste marker detectors. Add, remove, or tune entries here --
# detector patterns are never hardcoded in Python. Each entry either matches
# a CSS class (regex) or requires an element to carry every listed attribute.
# NOTE: keep regex patterns single-quoted -- YAML double-quoted strings treat
# \b as an escape (backspace), which would silently corrupt the regex.
detectors:
  - {tool: Claude,   match: class, pattern: '\bfont-claude-response-body\b'}
  - {tool: DeepSeek, match: class, pattern: '\bds-markdown-paragraph\b'}
  - {tool: Qwen,     match: class, pattern: 'qwen-(?:chat-)?markdown'}
  - {tool: ChatGPT,  match: attrs, attributes: [data-start, data-end]}
  - {tool: Gemini,   match: attrs, attributes: [data-path-to-node]}
```

After changing `detectors:`, run `rescan` (see below) to re-apply the updated rules to
already-archived HTML without re-crawling AO3.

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
  -l, --limit INTEGER   Max works to scan when crawling tag pages
  -d, --delay FLOAT     Delay in seconds between requests
  -s, --show-snippets   Show text snippets of matched AI-formatted paragraphs
  --db TEXT              Path to SQLite database file
  -v, --verbose          Emit structured lifecycle logs to stderr
  --help                 Show this message and exit.

Usage: python -m claude_detector.main rescan [OPTIONS]

Options:
  --db TEXT        Path to SQLite database file
  --dry-run        Preview detection changes without writing them to the database
  -v, --verbose    Emit structured lifecycle logs to stderr
  --help           Show this message and exit.

Usage: python -m claude_detector.main report [OPTIONS]

Options:
  --db TEXT        Path to SQLite database file  [default: scans.db]
  -o, --output TEXT  Path to write the generated HTML report  [default: report.html]
  --help           Show this message and exit.
```

### 4. Generate the HTML Dashboard

After scanning, build the standalone dashboard report (with performance comparison of
flagged vs. clean works by kudos / comments / hits, plus a breakdown of detections by AI tool):

```bash
PYTHONPATH=src uv run python -m claude_detector.main report --db scans.db --output report.html
```

### 5. Re-scan Already-Archived HTML

After adding or tuning detector patterns in `config.yml`, re-run detection over every
previously scraped work's stored HTML — no network requests, no re-crawling AO3:

```bash
# Preview what would change, without writing anything
PYTHONPATH=src uv run python -m claude_detector.main rescan --db scans.db --dry-run

# Apply the updated detection results to the database
PYTHONPATH=src uv run python -m claude_detector.main rescan --db scans.db
```

---

## 🗄 Database Schema

The database stores scans in the `scans` table:

| Column | Type | Description |
| :--- | :--- | :--- |
| `id` | `INTEGER` | Autoincrement primary key. |
| `url` | `TEXT` | Normalized canonical work URL. |
| `tag_detected` | `BOOLEAN` | True if any AI chatbot copy-paste marker was found. |
| `time_stamp` | `TEXT` | UTC ISO-8601 timestamp of the scan. |
| `raw_html` | `TEXT` | Proof of scan (raw HTML content fetched). |
| `work_id` | `TEXT` | AO3 work ID. |
| `title` | `TEXT` | Parsed work title. |
| `author` | `TEXT` | Parsed author name (fallback: Anonymous). |
| `fandoms` | `TEXT` | Comma-joined fandom tags from the work metadata block. |
| `kudos` | `INTEGER` | Kudos count from the `<dd class="kudos">` stats block. |
| `comments` | `INTEGER` | Comments count from the `<dd class="comments">` stats block. |
| `hits` | `INTEGER` | Hits count from the `<dd class="hits">` stats block. |
| `instances_count` | `INTEGER` | Number of matched marker elements, summed across all matching tools. |
| `snippets` | `TEXT` | JSON array of matched text snippets. |
| `detected_tools` | `TEXT` | JSON array of AI tool names that matched (e.g. `["Claude", "DeepSeek"]`). |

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
