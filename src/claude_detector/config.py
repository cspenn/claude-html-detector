"""Configuration module for the AO3 AI Formatting Detector."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

if TYPE_CHECKING:
    from pydantic.fields import FieldInfo


class YamlConfigSettingsSource(PydanticBaseSettingsSource):
    """Load settings from a YAML file.

    pydantic-settings has no built-in YAML support. This custom source
    is required. Without it, BaseSettings silently ignores YAML files.
    """

    def __init__(
        self,
        settings_cls: type[BaseSettings],
        yaml_file: str | Path,
    ) -> None:
        super().__init__(settings_cls)
        self._yaml_file = Path(yaml_file)
        self._yaml_data: dict[str, Any] = {}
        if self._yaml_file.exists():
            import yaml

            with self._yaml_file.open() as f:
                self._yaml_data = yaml.safe_load(f) or {}

    def get_field_value(self, _field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        """Get the field value from the loaded YAML configuration.

        Args:
            _field: The field info object (unused).
            field_name: The name of the settings field.

        Returns:
            A tuple of (field_value, field_name, is_secret).
        """
        field_value = self._yaml_data.get(field_name)
        return field_value, field_name, False

    def __call__(self) -> dict[str, Any]:
        """Return the dictionary of loaded YAML data.

        Returns:
            The raw configuration dictionary.
        """
        return self._yaml_data


class AppConfig(BaseModel):
    """General application settings."""

    model_config = ConfigDict(extra="forbid")

    user_agent: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
    timeout_connect: int = 10
    timeout_max: int = 30


class CrawlerConfig(BaseModel):
    """Crawling and traversal settings."""

    model_config = ConfigDict(extra="forbid")

    default_limit: int = 20
    default_delay: float = 2.0


class DatabaseConfig(BaseModel):
    """Database configuration settings."""

    model_config = ConfigDict(extra="forbid")

    path: str = "scans.db"


class DetectorConfig(BaseModel):
    """A single AI-tool copy-paste marker detector.

    Two matching strategies are supported:
    - "class": an element whose ``class`` attribute matches ``pattern`` (a regex).
    - "attrs": an element that carries every attribute name listed in ``attributes``.
    """

    model_config = ConfigDict(extra="forbid")

    tool: str
    match: Literal["class", "attrs"]
    pattern: str | None = None
    attributes: list[str] = []

    @model_validator(mode="after")
    def _check_required_fields(self) -> DetectorConfig:
        """Validate that the fields required by the chosen match strategy are present.

        Returns:
            The validated DetectorConfig instance.

        Raises:
            ValueError: If a "class" detector has no pattern, or an "attrs"
                detector has no attributes.
        """
        if self.match == "class" and not self.pattern:
            msg = "class detector requires 'pattern'"
            raise ValueError(msg)
        if self.match == "attrs" and not self.attributes:
            msg = "attrs detector requires non-empty 'attributes'"
            raise ValueError(msg)
        return self


def default_detectors() -> list[DetectorConfig]:
    """Return the built-in set of AI copy-paste marker detectors.

    These are used when no ``detectors:`` block is present in the YAML config.

    Returns:
        The list of default DetectorConfig entries, one per known AI tool.
    """
    return [
        DetectorConfig(tool="Claude", match="class", pattern=r"\bfont-claude-response-body\b"),
        DetectorConfig(tool="DeepSeek", match="class", pattern=r"\bds-markdown-paragraph\b"),
        DetectorConfig(tool="Qwen", match="class", pattern=r"qwen-(?:chat-)?markdown"),
        DetectorConfig(tool="ChatGPT", match="attrs", attributes=["data-start", "data-end"]),
        DetectorConfig(tool="Gemini", match="attrs", attributes=["data-path-to-node"]),
    ]


class AppSettings(BaseSettings):
    """Application settings loaded from YAML files."""

    model_config = SettingsConfigDict(extra="forbid")

    app: AppConfig = AppConfig()
    crawler: CrawlerConfig = CrawlerConfig()
    database: DatabaseConfig = DatabaseConfig()
    detectors: list[DetectorConfig] = Field(default_factory=default_detectors)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,  # noqa: ARG003
        file_secret_settings: PydanticBaseSettingsSource,  # noqa: ARG003
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Customize configuration sources loader order.

        Args:
            settings_cls: The BaseSettings subclass.
            init_settings: The initial init settings source.
            env_settings: The environment variables settings source.
            dotenv_settings: Unused dot-env settings source.
            file_secret_settings: Unused file-secrets settings source.

        Returns:
            Tuple of custom settings sources to evaluate in order.
        """
        config_file = os.getenv("CONFIG_FILE", "config.yml")
        return (
            init_settings,
            YamlConfigSettingsSource(settings_cls, config_file),
            env_settings,
        )


_settings: AppSettings | None = None


def get_settings() -> AppSettings:
    """Return the application settings singleton."""
    global _settings  # noqa: PLW0603 -- intentional module-level singleton
    if _settings is None:
        _settings = AppSettings()
    return _settings
