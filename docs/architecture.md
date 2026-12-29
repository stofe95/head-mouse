# Architecture and technical decisions

## Current implementation boundary

The application contains a Qt shell, a GUI-independent JSON configuration
reader, logging, an opt-in live camera preview using Qt Multimedia, and
MediaPipe Face Landmarker tracking and opt-in mouse output. Users can refresh
and select available cameras; camera permission and device errors are shown in
the window. Tracking consumes only the latest camera frame on a worker thread
and reports the normalized center between the eyes and face transformation
matrix rotation. Users can select position or yaw/pitch control. For unmirrored
frames, rotation is extracted as Rz(roll) Ry(yaw) Rx(pitch), with positive yaw
moving right and positive pitch moving down; angles are normalized with ±45°
mapped to 0–1 and clamped. These are model estimates, not calibrated physical
measurements. The cursor controller maps the selected coordinates relative to
a user-calibrated neutral point using a dead zone,
response curve, smoothing and velocity limit. Alternatively, position control
maps the offset linearly to an absolute primary-screen location (neutral at the
centre) with time-based smoothing and no dead zone. Camera capture, tracking and
cursor output stop when the preview stops or the window closes. The model is
downloaded on first use from the LiteRT Community
Face Landmarker repository and cached in the platform's application data
directory; an internet connection is therefore required once. The default
MediaPipe dependency is 1.5.0; Intel macOS uses 0.10.21 for Python 3.11–3.12
because the newer release has no Intel macOS wheel. Intel macOS with Python
3.13 has no supported MediaPipe wheel. Native libraries and model assets must
be included explicitly and tested in each PyInstaller build; a wheel is not a
desktop bundle.

## Games

Games live apart from mouse output: the main window forwards the selected
tracking coordinates to an open game window, which keeps its own neutral point
and keeps cursor control off. Game rules (`headmouse/games/`) are Qt-free and
use normalized coordinates, so tests can step them without a camera and one set
of Pong physics serves both court orientations.

## Proposed component boundaries

- **Camera:** backend-specific device discovery/opening and a capture worker
  publishing a single replaceable frame with a monotonic acquisition timestamp.
  Enumeration is platform-specific and must not interrupt an active stream;
  OpenCV alone does not provide a reliable portable device enumeration API.
- **Tracking:** a worker consumes only the newest frame and returns landmarks,
  timestamp and explicit detection/tracking status; it has no GUI or input
  dependencies. MediaPipe confidence *thresholds* are not a per-frame
  confidence score. Do not invent a numeric confidence if the result lacks one.
- **Pose:** orientation uses an unmirrored frame and tested Euler rotation
  order. Validate behavior against controlled head movements and investigate
  camera-intrinsic assumptions before treating angles as physical measurements.
- **Control:** a pure, elapsed-time-based velocity mapper with neutral
  calibration, dead zones, response curves, acceleration, filtering,
  inversion and velocity limits. Test it using synthetic samples before
  allowing real output. A latest pose plus its timestamp crosses into an
  independent output loop; stale samples must never continue driving motion.
- **Input:** a small interface for relative movement, button press/release and
  scroll, with native backends and explicit error reporting. Implementations
  should release all held buttons on disable, failure and shutdown. Unit tests
  use fakes, not actual pointer injection.
- **GUI/coordinator:** Qt signals carry bounded, latest-only updates to the GUI.
  Capture, inference and input run off the GUI thread. Do not enqueue an
  unbounded stream of preview signals if rendering falls behind. Camera,
  tracking and input failures must be surfaced visibly.

Use monotonic timestamps throughout and measure elapsed time, not assumed
frame rates. A measurement beginning when a frame is returned by a camera
does not include exposure, driver or display latency; label it as an estimate
and measure the full pipeline separately where possible. The requested 60 FPS
capture, 30–60 FPS inference, 125–250 Hz output and sub-50 ms latency are
engineering targets, not guarantees.

Cursor control must start off and require explicit opt-in after calibration.
Tracking loss, stale data, camera disconnection, inference exceptions, or
output failures must immediately stop motion, release held buttons, and
require explicit re-enabling after recovery. An emergency stop must be usable
while the application is running; a system-wide hotkey requires separate
platform/permission investigation and must not be promised universally.
Stopping tracking or closing the application also disables output. These are
requirements for later phases, not implemented functionality.

## MediaPipe Face Landmarker research

The upstream [Python implementation](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/tasks/python/vision/face_landmarker.py)
defines `FaceLandmarkerOptions` with `base_options`, `running_mode`,
`num_faces`, confidence thresholds and
`output_facial_transformation_matrixes`. Its `FaceLandmarkerResult` contains
normalized landmarks, optional blendshapes and optional transformation
matrices. `detect_for_video` accepts a MediaPipe image and monotonically
increasing timestamps in milliseconds; live-stream mode uses a result
callback. Configure a model asset through `BaseOptions` and use the compatible
Face Landmarker `.task` bundle, not a generic face detection model. The
[official Python sample](https://github.com/google-ai-edge/mediapipe-samples/blob/main/examples/face_landmarker/python/face_landmarker.py)
currently uses `face_landmarker.task` from the
`litert-community/MediaPipe-FaceLandmarker` model repository. Model
distribution, license, checksum, asset path, packaging and offline operation
must be resolved and tested in Phase 2; no model is downloaded by Phase 1.
The model download endpoint was not accessible from this environment, so
the asset itself has not been validated.

The source describes the transformation as mapping a canonical face to the
detected face for effects, not as calibrated physical head angles. Its
coordinate conventions and scale must be investigated for the chosen model,
including any rotation extraction, mirror and camera-intrinsic assumptions.
Validate against controlled orientations rather than assuming matrix-to-Euler
conversion is physically accurate.

The [MediaPipe PyPI metadata](https://pypi.org/pypi/mediapipe/json), checked
for this foundation, lists version 1.5.0 wheels for Linux x86-64/aarch64,
Windows x86-64/ARM64 and macOS ARM64, but not Intel macOS. Version 0.10.21
lists Intel macOS wheels for Python 3.9–3.12. This is not a commitment that an
older version is compatible with every feature or dependency: verify API,
security and model compatibility on real Intel hardware before selecting it,
or document Intel tracking as unsupported. Qt-only Phase 1 is not evidence
that tracking works on any platform.

## Mouse output options and permissions

No mouse backend is installed or selected definitively yet. `pynput` offers a
cross-platform facade, but its own [platform limitations](https://github.com/moses-palmer/pynput/blob/master/docs/limitations.rst)
describe X/uinput differences and restricted Wayland support. A common Python
API does not guarantee equivalent permissions or behavior:

- **Windows:** evaluate native `SendInput` for relative movement, clicks and
  wheel events. Windows UIPI can block injection into higher-integrity
  processes; surface failures and do not claim universal control.
- **macOS:** evaluate Quartz `CGEvent` posting via PyObjC. Accessibility
  permission is normally needed; identity and permission prompts can differ
  between development and packaged builds. Camera permission is separate.
- **Linux:** evaluate X11 XTest for X11 sessions; it does not provide general
  native Wayland control. Wayland may require a compositor-supported Remote
  Desktop portal with explicit user consent, or a separately configured
  `/dev/uinput` virtual device with appropriate permissions. Support varies
  by desktop and must be detected and explained. Do not instruct users to
  run the GUI as root or broadly relax device permissions.

Prior to enabling any backend, validate its relative motion, buttons,
scrolling, permissions, failure handling and safe release on each supported
OS/session. Headless CI and this foundation do not constitute that validation.
