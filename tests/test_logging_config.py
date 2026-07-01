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
    """The processor chain contains a JSONRenderer with orjson serializer."""
    configure_logging(verbose=True)
    cfg = structlog.get_config()
    processors: list[Processor] = cfg["processors"]

    import orjson
    from structlog.processors import JSONRenderer

    json_renderers = [p for p in processors if isinstance(p, JSONRenderer)]
    assert len(json_renderers) == 1, "expected exactly one JSONRenderer in chain"
    renderer = json_renderers[0]
    assert renderer._dumps is orjson.dumps  # structlog stores serializer as _dumps
