"""Unit tests for the scanner module."""

from claude_detector.config import DetectorConfig, default_detectors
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
    assert result.detected_tools == []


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
    assert result.detected_tools == ["Claude"]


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


HTML_DEEPSEEK = """
<html>
<body>
    <div id="workskin">
        <h2 class="title heading">A DeepSeek Work</h2>
        <div class="userstuff">
            <p>Normal text.</p>
            <p class="ds-markdown-paragraph">This paragraph was copied from DeepSeek.</p>
        </div>
    </div>
</body>
</html>
"""

HTML_QWEN = """
<html>
<body>
    <div id="workskin">
        <h2 class="title heading">A Qwen Work</h2>
        <div class="userstuff">
            <p>Normal text.</p>
            <div class="qwen-markdown-paragraph">This paragraph was copied from Qwen.</div>
            <div class="qwen-chat-markdown-tokens">example.com</div>
        </div>
    </div>
</body>
</html>
"""

HTML_CHATGPT = """
<html>
<body>
    <div id="workskin">
        <h2 class="title heading">A ChatGPT Work</h2>
        <div class="userstuff">
            <p>Normal text.</p>
            <p data-start="0" data-end="42">This paragraph was copied from ChatGPT.</p>
            <p data-start="44">This one is missing data-end and should not match.</p>
        </div>
    </div>
</body>
</html>
"""

HTML_GEMINI = """
<html>
<body>
    <div id="workskin">
        <h2 class="title heading">A Gemini Work</h2>
        <div class="userstuff">
            <p>Normal text.</p>
            <p data-path-to-node="0">This <b data-path-to-node="0" data-index-in-node="0">paragraph</b> was copied from Gemini.</p>
        </div>
    </div>
</body>
</html>
"""

HTML_MULTI_TOOL = """
<html>
<body>
    <div id="workskin">
        <h2 class="title heading">A Multi-Tool Work</h2>
        <div class="userstuff">
            <p class="font-claude-response-body">Copied from Claude.</p>
            <p class="ds-markdown-paragraph">Copied from DeepSeek.</p>
        </div>
    </div>
</body>
</html>
"""


def test_scan_deepseek_work() -> None:
    """Tests scanning a work that contains the DeepSeek markdown-paragraph class."""
    result = scan_work_html("55555", HTML_DEEPSEEK, detectors=default_detectors())
    assert result.has_embed
    assert result.instances_count == 1
    assert result.detected_tools == ["DeepSeek"]
    assert "copied from DeepSeek" in result.snippets[0]


def test_scan_qwen_work() -> None:
    """Tests scanning a work that contains Qwen's qwen-markdown-* and
    qwen-chat-markdown-* classes."""
    result = scan_work_html("66666", HTML_QWEN, detectors=default_detectors())
    assert result.has_embed
    assert result.detected_tools == ["Qwen"]
    # Both the qwen-markdown-paragraph and qwen-chat-markdown-tokens elements match
    assert result.instances_count == 2


def test_scan_chatgpt_work() -> None:
    """Tests scanning a work that contains ChatGPT's data-start/data-end attribute pair."""
    result = scan_work_html("77777", HTML_CHATGPT, detectors=default_detectors())
    assert result.has_embed
    assert result.detected_tools == ["ChatGPT"]
    # Only the element with BOTH data-start and data-end should match
    assert result.instances_count == 1
    assert "copied from ChatGPT" in result.snippets[0]


def test_scan_gemini_work() -> None:
    """Tests scanning a work that contains Gemini's data-path-to-node attribute."""
    result = scan_work_html("88888", HTML_GEMINI, detectors=default_detectors())
    assert result.has_embed
    assert result.detected_tools == ["Gemini"]
    # Both the parent <p> and the nested <b> carry data-path-to-node
    assert result.instances_count == 2


def test_scan_multi_tool_work() -> None:
    """Tests scanning a work containing markers from more than one AI tool."""
    result = scan_work_html("99999", HTML_MULTI_TOOL, detectors=default_detectors())
    assert result.has_embed
    assert result.detected_tools == ["Claude", "DeepSeek"]
    assert result.instances_count == 2
    assert len(result.snippets) == 2


def test_scan_uses_configured_detectors_by_default() -> None:
    """Tests that scan_work_html falls back to the application's configured detectors."""
    result = scan_work_html("55555", HTML_DEEPSEEK)
    assert result.has_embed
    assert result.detected_tools == ["DeepSeek"]


def test_scan_with_custom_attrs_detector() -> None:
    """Tests a custom attrs-based detector matching a single required attribute."""
    html_data = '<p data-path-to-node="0">Only one attribute required.</p>'
    custom_detector = DetectorConfig(tool="Custom", match="attrs", attributes=["data-path-to-node"])
    result = scan_work_html("10101", html_data, detectors=[custom_detector])
    assert result.has_embed
    assert result.detected_tools == ["Custom"]
    assert result.instances_count == 1
