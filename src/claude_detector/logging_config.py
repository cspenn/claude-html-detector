"""Structlog configuration for the AO3 AI Formatting Detector."""

from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING

import orjson
import structlog

if TYPE_CHECKING:
    from structlog.types import Processor


def _build_shared_processors() -> list[Processor]:
    """Processors common to every log level, excluding the terminal renderer.

    A terminal renderer (JSONRenderer or ConsoleRenderer) must be added last
    and exactly once by the caller. Chaining two terminal renderers back to
    back is invalid: the first one converts the event dict into its final
    output type (e.g. bytes), and the second one would then receive that
    output instead of a dict and crash.
    """
    return [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
    ]


def configure_logging(verbose: bool) -> None:
    """Configure structlog for the current process.

    Args:
        verbose: If True, emit INFO-level events to stderr with colors.
            If False, suppress INFO events (only WARNING+ are shown, rendered
            as JSON).
    """
    shared_processors = _build_shared_processors()

    if verbose:
        level = logging.INFO
        renderer: Processor = structlog.dev.ConsoleRenderer(colors=True)
    else:
        level = logging.WARNING
        # orjson is wired here per docs/rules-python.md §3.6, as the terminal
        # renderer for the default (non-verbose) machine-readable JSON path.
        renderer = structlog.processors.JSONRenderer(serializer=orjson.dumps)

    processors: list[Processor] = [*shared_processors, renderer]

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
