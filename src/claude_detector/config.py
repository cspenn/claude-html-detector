"""Configuration module for the Claude HTML Detector."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict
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


class AppSettings(BaseSettings):
    """Application settings loaded from YAML files."""

    model_config = SettingsConfigDict(extra="forbid")

    app: AppConfig = AppConfig()
    crawler: CrawlerConfig = CrawlerConfig()
    database: DatabaseConfig = DatabaseConfig()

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
