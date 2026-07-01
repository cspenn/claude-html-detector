"""Unit tests for the scanner module."""

from claude_detector.scanner import scan_work_html

HTML_CLEAN = """
<html>
<head><title>Clean Work</title></head>
<body>
    <div id="workskin">
        <h2 class="title heading">A Clean Work</h2>
        <h3 class="byline heading">by <a href="/users/author1">author1</a></h3>
        <dd class="fandom tags">
            <a class="tag" href="/tags/Stranger%20Things">Stranger Things</a>,
            <a class="tag" href="/tags/Marvel">Marvel</a>
        </dd>
        <dl class="stats">
            <dt class="comments">Comments:</dt>
            <dd class="comments">10</dd>
            <dt class="kudos">Kudos:</dt>
            <dd class="kudos">25</dd>
            <dt class="hits">Hits:</dt>
            <dd class="hits">1,500</dd>
        </dl>
        <div class="userstuff">
            <p>This is a clean paragraph with no AI formatting.</p>
            <p>Another normal paragraph.</p>
        </div>
    </div>
</body>
</html>
"""

HTML_AI = """
<html>
<head><title>AI Work</title></head>
<body>
    <div id="workskin">
        <h2 class="title heading">An AI Work</h2>
        <h3 class="byline heading">by <a href="/users/author2">author2</a></h3>
        <div class="userstuff">
            <p>Normal text.</p>
            <p class="font-claude-response-body break-words whitespace-normal">This is a paragraph copied from Claude.</p>
            <p class="font-claude-response-body">Another paragraph copied from Claude with a very long text to check truncation behavior. "Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua. Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat."</p>
        </div>
        <dl class="stats">
            <dt class="comments">Comments:</dt>
            <dd class="comments">5</dd>
            <dt class="kudos">Kudos:</dt>
            <dd class="kudos">100</dd>
            <dt class="hits">Hits:</dt>
            <dd class="hits">500</dd>
        </dl>
    </div>
</body>
</html>
"""

HTML_ANONYMOUS = """
<html>
<head><title>Anonymous Work</title></head>
<body>
    <div id="workskin">
        <h2 class="title heading">Anonymous Work</h2>
        <div class="userstuff">
            <p>Just some text.</p>
        </div>
    </div>
</body>
</html>
"""

HTML_REL_AUTHOR = """
<html>
<head><title>Rel Author Work</title></head>
<body>
    <div id="workskin">
        <h2 class="title heading">Rel Author Work</h2>
        <a rel="author" href="/users/author3">author3</a>
        <div class="userstuff">
            <p>Just some text.</p>
        </div>
    </div>
</body>
</html>
"""


def test_scan_clean_work() -> None:
    """Tests scanning a work that contains no Claude embeds."""
    result = scan_work_html("12345", HTML_CLEAN)
    assert result.work_id == "12345"
    assert result.title == "A Clean Work"
    assert result.author == "author1"
    assert result.fandoms == "Stranger Things, Marvel"
    assert result.kudos == 25
    assert result.comments == 10
    assert result.hits == 1500
    assert not result.has_embed
    assert result.instances_count == 0
    assert len(result.snippets) == 0


def test_scan_ai_work() -> None:
    """Tests scanning a work that contains Claude embeds."""
    result = scan_work_html("67890", HTML_AI)
    assert result.work_id == "67890"
    assert result.title == "An AI Work"
    assert result.author == "author2"
    assert result.fandoms == "Unknown Fandom"
    assert result.kudos == 100
    assert result.comments == 5
    assert result.hits == 500
    assert result.has_embed
    assert result.instances_count == 2
    assert len(result.snippets) == 2
    assert "copied from Claude" in result.snippets[0]
    # Check truncation
    assert result.snippets[1].endswith("...")
    assert len(result.snippets[1]) <= 153  # 150 limit + 3 dots


def test_scan_anonymous_work() -> None:
    """Tests scanning a work with no byline or author link."""
    result = scan_work_html("11111", HTML_ANONYMOUS)
    assert result.work_id == "11111"
    assert result.title == "Anonymous Work"
    assert result.author == "Anonymous"
    assert not result.has_embed


def test_scan_rel_author_work() -> None:
    """Tests scanning a work with rel=author link instead of byline."""
    result = scan_work_html("22222", HTML_REL_AUTHOR)
    assert result.work_id == "22222"
    assert result.title == "Rel Author Work"
    assert result.author == "author3"
    assert not result.has_embed


HTML_BYLINE_NO_BY = """
<html>
<body>
    <div id="workskin">
        <h2 class="title heading">No By Work</h2>
        <h3 class="byline heading">AuthorFour</h3>
    </div>
</body>
</html>
"""

HTML_EMPTY_EMBED = """
<html>
<body>
    <div id="workskin">
        <h2 class="title heading">Empty Embed Work</h2>
        <h3 class="byline heading">by author</h3>
        <p class="font-claude-response-body"></p>
    </div>
</body>
</html>
"""


def test_scan_byline_no_by() -> None:
    """Tests scanning a work with byline that doesn't start with 'by'."""
    result = scan_work_html("33333", HTML_BYLINE_NO_BY)
    assert result.author == "AuthorFour"


def test_scan_empty_embed() -> None:
    """Tests scanning a work with an empty Claude embed element."""
    result = scan_work_html("44444", HTML_EMPTY_EMBED)
    assert result.has_embed
    assert result.instances_count == 1
    assert len(result.snippets) == 0


def test_scan_work_missing_stats_fields() -> None:
    """Tests scanning a work that has a stats block but is missing specific columns."""
    html_data = """
    <html>
    <body>
        <div id="workskin">
            <h2 class="title">Test</h2>
            <dl class="stats">
                <dt class="bookmarks">Bookmarks:</dt>
                <dd class="bookmarks">12</dd>
            </dl>
        </div>
    </body>
    </html>
    """
    result = scan_work_html("999", html_data)
    assert result.kudos == 0
    assert result.comments == 0
    assert result.hits == 0
