"""Tests for the structlog configuration module."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest
import structlog

from claude_detector.logging_config import configure_logging

if TYPE_CHECKING:
    from collections.abc import Generator

    from structlog.types import Processor


@pytest.fixture(autouse=True)
def _reset_structlog() -> Generator[None, None, None]:
    """Reset structlog + stdlib logging config around each test."""
    yield
    structlog.reset_defaults()
    logging.disable(logging.NOTSET)


def test_configure_logging_quiet_by_default() -> None:
    """Default config sets WARNING level — INFO events are silent."""
    configure_logging(verbose=False)
    with structlog.testing.capture_logs() as logs:
        structlog.get_logger().info("test.event", work_id="12345")
    assert logs == []


def test_configure_logging_verbose_emits_info() -> None:
    """Verbose config lets INFO events through capture."""
    configure_logging(verbose=True)
    with structlog.testing.capture_logs() as logs:
        structlog.get_logger().info("test.event", work_id="12345")
    assert len(logs) == 1
    assert logs[0]["event"] == "test.event"
    assert logs[0]["work_id"] == "12345"
    assert logs[0]["log_level"] == "info"


def test_configure_logging_orjson_wired() -> None:
    """The default (non-verbose) processor chain renders JSON via orjson."""
    configure_logging(verbose=False)
    cfg = structlog.get_config()
    processors: list[Processor] = cfg["processors"]

    import orjson
    from structlog.processors import JSONRenderer

    json_renderers = [p for p in processors if isinstance(p, JSONRenderer)]
    assert len(json_renderers) == 1, "expected exactly one JSONRenderer in chain"
    renderer = json_renderers[0]
    assert renderer._dumps is orjson.dumps  # structlog stores serializer as _dumps


def test_configure_logging_verbose_has_no_json_renderer() -> None:
    """Verbose mode must not chain JSONRenderer ahead of ConsoleRenderer.

    Regression test: JSONRenderer is a terminal renderer that converts the
    event dict into its final (bytes) output. Chaining a second terminal
    renderer (ConsoleRenderer) after it crashes with
    AttributeError: 'bytes' object has no attribute 'pop'.
    """
    configure_logging(verbose=True)
    cfg = structlog.get_config()
    processors: list[Processor] = cfg["processors"]

    from structlog.processors import JSONRenderer

    assert not any(isinstance(p, JSONRenderer) for p in processors)


def test_configure_logging_verbose_console_render_does_not_crash(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Regression test: verbose logging must actually render without raising.

    Uses the real configured processor chain (not structlog.testing.capture_logs,
    which bypasses configured processors entirely) so this exercises exactly
    what production `--verbose` runs do.
    """
    configure_logging(verbose=True)
    structlog.get_logger().info("test.event", work_id="12345")
    captured = capsys.readouterr()
    assert "test.event" in captured.err
