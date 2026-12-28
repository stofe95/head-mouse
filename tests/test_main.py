from headmouse.main import main


def test_invalid_config_fails_before_starting_gui(tmp_path, capsys):
    path = tmp_path / "config.json"
    path.write_text("{", encoding="utf-8")
    assert main(["--config", str(path)]) == 2
    assert "Invalid JSON" in capsys.readouterr().err
