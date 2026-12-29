"""MediaPipe face tracking and its camera-frame worker."""

from __future__ import annotations

import importlib
import logging
import os
import tempfile
from collections.abc import Sequence
from pathlib import Path
from threading import Lock
from typing import Any
from urllib import error, request

from PySide6.QtCore import QObject, QStandardPaths, QTimer, Signal, Slot
from PySide6.QtGui import QImage

MODEL_URL = (
    "https://huggingface.co/litert-community/MediaPipe-FaceLandmarker/"
    "resolve/main/face_landmarker.task"
)
MODEL_FILENAME = "face_landmarker.task"
MAX_MODEL_BYTES = 100 * 1024 * 1024
DOWNLOAD_TIMEOUT_SECONDS = 30
logger = logging.getLogger(__name__)


class TrackingError(RuntimeError):
    """Head tracking could not be started or continued."""


def default_model_path() -> Path:
    app_data = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    if not app_data:
        raise TrackingError("No application data directory is available for the tracking model.")
    return Path(app_data) / "models" / MODEL_FILENAME


def download_model(model_path: Path) -> None:
    """Download the official model once, publishing it only after a complete transfer."""
    temporary_path: Path | None = None
    try:
        if model_path.is_file() and model_path.stat().st_size > 0:
            return
        model_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=model_path.parent,
            prefix=f"{MODEL_FILENAME}.",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            with request.urlopen(MODEL_URL, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
                content_length = response.headers.get("Content-Length")
                if content_length is not None and int(content_length) > MAX_MODEL_BYTES:
                    raise TrackingError("The tracking model exceeds the 100 MB size limit.")

                size = 0
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_MODEL_BYTES:
                        raise TrackingError("The tracking model exceeds the 100 MB size limit.")
                    temporary_file.write(chunk)
        if size == 0:
            raise TrackingError("The tracking model download was empty.")
        os.replace(temporary_path, model_path)
    except TrackingError:
        raise
    except (OSError, error.URLError, ValueError) as exc:
        raise TrackingError(f"Could not download the head-tracking model: {exc}") from exc
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError as exc:
                raise TrackingError(
                    f"Could not remove the temporary tracking model: {exc}"
                ) from exc


def face_position(landmarks: Sequence[Any]) -> tuple[float, float] | None:
    """Return the normalized center of the eyes, or None for invalid landmarks."""
    if len(landmarks) <= 263:
        return None
    left_eye = landmarks[33]
    right_eye = landmarks[263]
    return ((left_eye.x + right_eye.x) / 2, (left_eye.y + right_eye.y) / 2)


class FaceTracker:
    def __init__(self, model_path: Path) -> None:
        self._model_path = model_path
        self._landmarker: Any | None = None
        self._mediapipe: Any | None = None
        self._last_timestamp_ms = -1

    def start(self) -> None:
        try:
            self._mediapipe = importlib.import_module("mediapipe")
            tasks_python = importlib.import_module("mediapipe.tasks.python")
            vision = importlib.import_module("mediapipe.tasks.python.vision")
        except ImportError as exc:
            raise TrackingError(
                "MediaPipe is unavailable for this Python and platform combination."
            ) from exc

        try:
            download_model(self._model_path)
            options = vision.FaceLandmarkerOptions(
                base_options=tasks_python.BaseOptions(model_asset_path=str(self._model_path)),
                running_mode=vision.RunningMode.VIDEO,
                num_faces=1,
            )
            self._landmarker = vision.FaceLandmarker.create_from_options(options)
        except TrackingError:
            raise
        except Exception as exc:
            raise TrackingError(f"Could not initialize the face tracker: {exc}") from exc

    def detect(self, frame: QImage, timestamp_ms: int) -> tuple[float, float] | None:
        if self._landmarker is None or self._mediapipe is None:
            raise TrackingError("The face tracker is not initialized.")
        if frame.isNull():
            return None

        numpy = importlib.import_module("numpy")
        rgb_frame = frame.convertToFormat(QImage.Format.Format_RGB888)
        row_bytes = numpy.frombuffer(
            rgb_frame.constBits(),
            dtype=numpy.uint8,
            count=rgb_frame.bytesPerLine() * rgb_frame.height(),
        ).reshape(rgb_frame.height(), rgb_frame.bytesPerLine())
        pixels = numpy.ascontiguousarray(
            row_bytes[:, : rgb_frame.width() * 3].reshape(rgb_frame.height(), rgb_frame.width(), 3)
        )
        image = self._mediapipe.Image(
            image_format=self._mediapipe.ImageFormat.SRGB,
            data=pixels,
        )
        self._last_timestamp_ms = max(timestamp_ms, self._last_timestamp_ms + 1)
        result = self._landmarker.detect_for_video(image, self._last_timestamp_ms)
        if not result.face_landmarks:
            logger.debug("No face detected in frame at %d ms", self._last_timestamp_ms)
            return None
        position = face_position(result.face_landmarks[0])
        if position is not None:
            logger.debug(
                "Detected face position x=%.4f y=%.4f at %d ms",
                position[0],
                position[1],
                self._last_timestamp_ms,
            )
        return position

    def close(self) -> None:
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None


class FaceTrackingWorker(QObject):
    """Processes only the newest frame, keeping inference off the GUI thread."""

    statusChanged = Signal(str)
    positionChanged = Signal(bool, float, float)
    finished = Signal()

    def __init__(self, model_path: Path) -> None:
        super().__init__()
        self._tracker = FaceTracker(model_path)
        self._lock = Lock()
        self._latest_frame: tuple[QImage, int] | None = None
        self._stop_requested = False
        self._finished = False
        self._timer: QTimer | None = None

    def submit_frame(self, frame: QImage, timestamp_ms: int) -> None:
        with self._lock:
            self._latest_frame = (frame, timestamp_ms)

    def request_stop(self) -> None:
        with self._lock:
            self._stop_requested = True

    @Slot()
    def start(self) -> None:
        self.statusChanged.emit("Preparing head tracking (model download may take a moment)…")
        logger.info("Starting face tracking")
        try:
            self._tracker.start()
        except TrackingError as exc:
            logger.exception("Could not start face tracking")
            self.statusChanged.emit(f"Tracking error: {exc}")
            self._finish()
            return

        self.statusChanged.emit("Head tracking is active. Looking for a face…")
        logger.info("Face tracking is active")
        self._timer = QTimer(self)
        self._timer.setInterval(10)
        self._timer.timeout.connect(self._process_latest_frame)
        self._timer.start()

    @Slot()
    def _process_latest_frame(self) -> None:
        with self._lock:
            if self._stop_requested:
                frame_to_process = None
            else:
                frame_to_process = self._latest_frame
                self._latest_frame = None

        if self._stop_requested:
            self._finish()
            return
        if frame_to_process is None:
            return

        frame, timestamp_ms = frame_to_process
        try:
            position = self._tracker.detect(frame, timestamp_ms)
        except Exception as exc:
            logger.exception("Face tracking failed while processing a frame")
            self.statusChanged.emit(f"Tracking error: {exc}")
            self._finish()
            return
        if position is None:
            self.positionChanged.emit(False, 0.0, 0.0)
        else:
            self.positionChanged.emit(True, position[0], position[1])

    def _finish(self) -> None:
        if self._finished:
            return
        self._finished = True
        if self._timer is not None:
            self._timer.stop()
        try:
            self._tracker.close()
        except Exception as exc:
            self.statusChanged.emit(f"Tracking error while stopping: {exc}")
        finally:
            self.finished.emit()
