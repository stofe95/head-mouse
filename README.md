# HeadMouse

HeadMouse is a camera-based head-controlled mouse for Windows, Linux, and
macOS. The application provides live camera preview, MediaPipe face tracking,
and opt-in cursor control using the head's calibrated neutral position.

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

Start the camera preview, then select **Start tracking**. On first use,
HeadMouse downloads the Face Landmarker model from the official
[LiteRT Community model repository](https://huggingface.co/litert-community/MediaPipe-FaceLandmarker)
and caches it in the application data directory. An internet connection is
required for that first download. Hold your head in a comfortable neutral
position, choose **Face position** (the default) or **Head rotation (yaw / pitch)**
under **Movement method**, wait for a face to be detected, and select **Calibrate**. Then select
**Enable cursor control**. Cursor control stops automatically if the face is
lost or tracking becomes stale. The diagnostic plot shows the detected face
position or rotation, calibrated neutral point, cursor velocity, and per-tick
mouse output. Rotation mode maps yaw to horizontal movement and pitch to
vertical movement; the plot normalizes approximately -45 to +45 degrees to
0–1 on each axis. Changing methods stops cursor control and requires a new
calibration. The selected method resets when the application closes.

**Control mode** chooses how head movement drives the cursor. **Velocity** (the
default) sets cursor speed from your offset from neutral. **Position** moves the
cursor to a place on the primary screen: neutral is the screen centre, and at 1×
gain an offset of one third of the normalized range spans the whole screen width
or height. Position mode overrides the physical mouse, so press **Esc** while
the HeadMouse window is focused to turn cursor control off (this works in both
modes). Changing mode turns control off but keeps the calibration.

For steadier position control, choose **One Euro** under **Position filter**.
It smooths tracking samples while adapting to faster movement. **None** is the
default; the filter does not affect velocity control. The existing position
output smoothing remains active with either setting.

Select **Flip preview horizontally** to reverse the camera preview. This affects
only the displayed image, not tracking or cursor direction. Both options remain
set when tracking restarts and reset when the application closes.

Adjust **Cursor gain** from 0.1× to 100× to change cursor speed (or, in position
mode, travel distance), including while cursor control is active. The default 1×
preserves the original velocity response; the maximum cursor velocity still
applies in velocity mode. Gain remains set when tracking is
restarted, but resets when the application closes.
To see detailed tracking and cursor-control events in the console, set
`"log_level": "DEBUG"` in the configuration file.
Intel macOS uses MediaPipe 0.10.21 and is limited to Python 3.11–3.12;
tracking is unavailable on Intel macOS with Python 3.13.

## Games

### Pong

Start tracking, then select **Play Pong** to play against the computer (first to
7 wins). Your mouse is not moved, and cursor control stays off while the game is
open. Calibration in the main window is not needed.

Choose a court layout:

- **Ball up/down:** your paddle is at the bottom. Move your head left or right.
- **Ball left/right:** your paddle is on the left. Move or tilt your head up or down.

The game follows **Movement method**: with **Head rotation** selected, turn your
head (yaw) for the first layout and nod (pitch) for the second. Hold a
comfortable position and press **Space** to start. That position becomes the
paddle's center; press **C** to recenter at any time. **R** restarts and **Esc**
pauses. The game also pauses if your face is lost. You can change difficulty and
sensitivity, or select **Invert** if the paddle moves the wrong way (some cameras
mirror their image).

Run the same checks as CI:

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src
uv run --locked pytest
```

## Roadmap and platform considerations

The next phases add synthetic pose-driven cursor simulation and finally
platform-specific mouse backends. Packaging with PyInstaller is planned after
the remaining tracking and input integrations are verified.

Mouse injection has different permission and session requirements across
platforms; in particular, macOS Accessibility authorization and Linux
Wayland/uinput access need explicit handling. Current MediaPipe releases also
have an Intel macOS wheel gap. See [architecture and research](docs/architecture.md)
for the proposed design, verified sources, and unresolved compatibility work.
