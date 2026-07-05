"""Main entrypoint for the AO3 AI Formatting Detector.

This module orchestrates the CLI app initialization and run loop.
"""

from claude_detector.cli import app


def main() -> None:
    """Orchestrates the CLI execution by running the Typer app."""
    app()


if __name__ == "__main__":
    main()
