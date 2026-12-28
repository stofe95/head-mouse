"""Application entry point."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtWidgets import QApplication

from headmouse import __version__
from headmouse.config import ConfigurationError, default_config_path, load_settings
from headmouse.gui.main_window import MainWindow


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="HeadMouse desktop application")
    parser.add_argument("--version", action="version", version=f"HeadMouse {__version__}")
    parser.add_argument("--config", type=Path, default=default_config_path())
    args = parser.parse_args(argv)
    try:
        settings = load_settings(args.config)
    except ConfigurationError as exc:
        print(f"HeadMouse: {exc}", file=sys.stderr)
        return 2

    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger(__name__).info("Starting HeadMouse %s", __version__)
    app = QApplication([sys.argv[0]])
    app.setApplicationName("HeadMouse")
    window = MainWindow()
    window.show()
    return app.exec()
