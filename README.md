# HeadMouse

HeadMouse is a planned camera-based head-controlled mouse for Windows, Linux,
and macOS. **This repository currently implements Phase 1 only**: a desktop
application shell, configuration and logging infrastructure, and development
tooling. It does not access a camera, perform tracking, or send mouse input.
Cursor control is unavailable and cannot be enabled in this version.

## Requirements

- Python 3.11 or newer and [uv](https://docs.astral.sh/uv/)
- A desktop session supported by Qt

The currently locked Qt wheels require macOS 14 or newer.
On Linux, Qt's xcb platform plugin may require additional system libraries.
For headless tests, use `QT_QPA_PLATFORM=offscreen`.

## Develop

```sh
uv sync --locked
uv run --locked headmouse
```

Or run `uv run --locked python -m headmouse`. The application writes logs to
standard error. It reads an optional JSON configuration file from the platform's
user configuration directory (`HeadMouse/config.json`). An alternative path
can be supplied with `--config PATH`. The only current setting is:

```json
{"log_level": "INFO"}
```

Valid levels are `DEBUG`, `INFO`, `WARNING`, `ERROR`, and `CRITICAL`. Missing
configuration uses defaults; invalid or unreadable configuration is reported
and prevents startup. Nothing is written automatically.

Run the same checks as CI:

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src
uv run --locked pytest
```

## Roadmap and platform considerations

The next phases add camera acquisition and MediaPipe tracking, synthetic
pose-driven cursor simulation, and finally platform-specific mouse backends.
No model is bundled or downloaded yet. Packaging with PyInstaller is planned
after the camera and model dependencies are integrated and verified.

Mouse injection has different permission and session requirements across
platforms; in particular, macOS Accessibility authorization and Linux
Wayland/uinput access need explicit handling. Current MediaPipe releases also
have an Intel macOS wheel gap. See [architecture and research](docs/architecture.md)
for the proposed design, verified sources, and unresolved compatibility work.
