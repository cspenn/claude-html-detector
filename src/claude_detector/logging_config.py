"""Structlog configuration for the Claude HTML Detector."""

from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING

import orjson
import structlog

if TYPE_CHECKING:
    from structlog.types import Processor


def _build_shared_processors() -> list[Processor]:
    """Processors common to every log level."""
    return [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        # orjson is wired here per docs/rules-python.md §3.6.
        # It is not used in console mode, but its presence is asserted by
        # tests/test_logging_config.py::test_configure_logging_orjson_wired.
        structlog.processors.JSONRenderer(serializer=orjson.dumps),
    ]


def configure_logging(verbose: bool) -> None:
    """Configure structlog for the current process.

    Args:
        verbose: If True, emit INFO-level events to stderr with colors.
            If False, suppress INFO events (only WARNING+ are shown).
    """
    shared_processors = _build_shared_processors()

    if verbose:
        level = logging.INFO
        renderer: Processor = structlog.dev.ConsoleRenderer(colors=True)
        processors: list[Processor] = [*shared_processors, renderer]
    else:
        level = logging.WARNING
        processors = shared_processors

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        # cache_logger_on_first_use=False (the default) so each log call
        # re-reads the current configure() result. This keeps test isolation:
        # if one test calls configure_logging(True) and the next calls
        # configure_logging(False), the cached `log` in cli.py picks up the
        # new filter without leaking verbose output across tests.
    )
