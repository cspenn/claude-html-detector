"""Unit tests for the config module."""

import os
import tempfile
from unittest.mock import MagicMock

from pydantic_settings import BaseSettings

from claude_detector.config import YamlConfigSettingsSource, get_settings


def test_yaml_config_settings_source() -> None:
    """Tests loading settings from a temporary YAML file."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
        f.write("app:\n  timeout_connect: 42\ncrawler:\n  default_limit: 100\n")
        temp_path = f.name

    try:
        mock_settings_cls = MagicMock(spec=BaseSettings)
        source = YamlConfigSettingsSource(mock_settings_cls, temp_path)
        data = source()

        assert data["app"]["timeout_connect"] == 42
        assert data["crawler"]["default_limit"] == 100

        # Test get_field_value
        val, name, is_secret = source.get_field_value(MagicMock(), "app")
        assert val["timeout_connect"] == 42
        assert name == "app"
        assert not is_secret
    finally:
        os.remove(temp_path)


def test_yaml_config_settings_source_not_exists() -> None:
    """Tests loading settings from a non-existent YAML file."""
    mock_settings_cls = MagicMock(spec=BaseSettings)
    source = YamlConfigSettingsSource(mock_settings_cls, "non_existent_file.yaml")
    data = source()
    assert data == {}


def test_get_settings() -> None:
    """Tests retrieving application settings singleton."""
    settings = get_settings()
    assert settings is not None
    assert settings.app.user_agent is not None

    # Assert settings customise sources lists environment variables
    # config.yml source and init source
    sources = settings.settings_customise_sources(
        type(settings),
        MagicMock(),
        MagicMock(),
        MagicMock(),
        MagicMock(),
    )
    assert len(sources) == 3
