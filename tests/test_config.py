import json

import pytest

from headmouse.config import ConfigurationError, Settings, default_config_path, load_settings


def test_missing_configuration_uses_defaults(tmp_path):
    assert load_settings(tmp_path / "missing.json") == Settings()


def test_loads_log_level(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"log_level": "DEBUG"}), encoding="utf-8")
    assert load_settings(path).log_level == "DEBUG"


@pytest.mark.parametrize("text", ["{", "[]", '{"unknown": 1}', '{"log_level": "verbose"}'])
def test_rejects_invalid_configuration(tmp_path, text):
    path = tmp_path / "config.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_settings(path)


def test_config_path_is_absolute():
    assert default_config_path().is_absolute()


def test_rejects_non_utf8_configuration(tmp_path):
    path = tmp_path / "config.json"
    path.write_bytes(b"\xff")
    with pytest.raises(ConfigurationError, match="UTF-8"):
        load_settings(path)


def test_reports_unreadable_configuration(tmp_path):
    with pytest.raises(ConfigurationError, match="Cannot read configuration"):
        load_settings(tmp_path)
