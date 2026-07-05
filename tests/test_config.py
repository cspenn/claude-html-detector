"""Unit tests for the config module."""

import os
import tempfile
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError
from pydantic_settings import BaseSettings

from claude_detector.config import (
    DetectorConfig,
    YamlConfigSettingsSource,
    default_detectors,
    get_settings,
)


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


def test_default_detectors_covers_all_known_tools() -> None:
    """Tests that the built-in detector set covers all five known AI tools."""
    detectors = default_detectors()
    tools = {d.tool for d in detectors}
    assert tools == {"Claude", "DeepSeek", "Qwen", "ChatGPT", "Gemini"}


def test_detector_config_class_match_valid() -> None:
    """Tests a valid class-based detector config."""
    detector = DetectorConfig(tool="Claude", match="class", pattern=r"\bfoo\b")
    assert detector.pattern == r"\bfoo\b"
    assert detector.attributes == []


def test_detector_config_attrs_match_valid() -> None:
    """Tests a valid attrs-based detector config."""
    detector = DetectorConfig(tool="ChatGPT", match="attrs", attributes=["data-start"])
    assert detector.attributes == ["data-start"]
    assert detector.pattern is None


def test_detector_config_class_match_requires_pattern() -> None:
    """Tests that a class-match detector without a pattern raises a validation error."""
    with pytest.raises(ValidationError, match="requires 'pattern'"):
        DetectorConfig(tool="Bad", match="class")


def test_detector_config_attrs_match_requires_attributes() -> None:
    """Tests that an attrs-match detector without attributes raises a validation error."""
    with pytest.raises(ValidationError, match="requires non-empty 'attributes'"):
        DetectorConfig(tool="Bad", match="attrs")


def test_app_settings_loads_detectors_from_config() -> None:
    """Tests that AppSettings exposes the detector list loaded from config.yml."""
    settings = get_settings()
    tools = {d.tool for d in settings.detectors}
    assert tools == {"Claude", "DeepSeek", "Qwen", "ChatGPT", "Gemini"}
