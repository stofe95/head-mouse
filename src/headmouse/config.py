"""User configuration, independent of the GUI."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


class ConfigurationError(ValueError):
    """Configuration cannot be read or is invalid."""


@dataclass(frozen=True)
class Settings:
    log_level: str = "INFO"


def default_config_path() -> Path:
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        xdg_config = os.environ.get("XDG_CONFIG_HOME")
        root = (
            Path(xdg_config)
            if xdg_config and Path(xdg_config).is_absolute()
            else Path.home() / ".config"
        )
    return root / "HeadMouse" / "config.json"


def load_settings(path: Path) -> Settings:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Settings()
    except UnicodeError as exc:
        raise ConfigurationError(f"Invalid UTF-8 in {path}: {exc}") from exc
    except OSError as exc:
        raise ConfigurationError(f"Cannot read configuration {path}: {exc}") from exc

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"Invalid JSON in {path}: {exc}") from exc

    if not isinstance(data, dict) or set(data) - {"log_level"}:
        raise ConfigurationError("Configuration must be an object containing only 'log_level'.")
    level = data.get("log_level", "INFO")
    if not isinstance(level, str) or level not in LOG_LEVELS:
        raise ConfigurationError(f"log_level must be one of {', '.join(sorted(LOG_LEVELS))}.")
    return Settings(log_level=level)
