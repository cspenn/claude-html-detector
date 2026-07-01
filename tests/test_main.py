"""Unit tests for the main module."""

from unittest.mock import MagicMock, patch

from claude_detector.main import main


@patch("claude_detector.main.app")
def test_main_runs_app(mock_app: MagicMock) -> None:
    """Tests that main() calls the Typer app."""
    main()
    mock_app.assert_called_once()
