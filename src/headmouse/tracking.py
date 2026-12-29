"""MediaPipe face tracking and its camera-frame worker."""

from __future__ import annotations

import importlib
import logging
import math
import os
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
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


def face_rotation(matrix: Any) -> tuple[float, float] | None:
    """Map yaw and pitch to normalized cursor coordinates from an unmirrored frame."""
    try:
        if len(matrix) != 4 or any(len(row) != 4 for row in matrix):
            return None
        values = [[float(matrix[row][col]) for col in range(3)] for row in range(3)]
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(value) for row in values for value in row):
        return None
    columns = [tuple(values[row][col] for row in range(3)) for col in range(3)]
    lengths = [math.sqrt(sum(value * value for value in col)) for col in columns]
    if any(not math.isfinite(length) or length < 1e-6 for length in lengths):
        return None
    columns = [
        tuple(value / length for value in col) for col, length in zip(columns, lengths, strict=True)
    ]
    if any(
        abs(sum(a * b for a, b in zip(columns[i], columns[j], strict=True))) > 0.1
        for i, j in ((0, 1), (0, 2), (1, 2))
    ):
        return None
    cross = (
        columns[0][1] * columns[1][2] - columns[0][2] * columns[1][1],
        columns[0][2] * columns[1][0] - columns[0][0] * columns[1][2],
        columns[0][0] * columns[1][1] - columns[0][1] * columns[1][0],
    )
    if sum(a * b for a, b in zip(cross, columns[2], strict=True)) < 0.9:
        return None
    # R = Rz(roll) Ry(yaw) Rx(pitch); MediaPipe uses x right, y up, z toward camera.
    yaw = math.atan2(-columns[0][2], math.hypot(columns[0][0], columns[0][1]))
    if abs(math.cos(yaw)) < 1e-6:
        return None
    pitch = math.atan2(columns[1][2], columns[2][2])
    return (
        min(max(0.5 + yaw / (math.pi / 2), 0.0), 1.0),
        min(max(0.5 + pitch / (math.pi / 2), 0.0), 1.0),
    )


@dataclass(frozen=True)
class FaceSample:
    position: tuple[float, float] | None
    rotation: tuple[float, float] | None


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
                output_facial_transformation_matrixes=True,
            )
            self._landmarker = vision.FaceLandmarker.create_from_options(options)
        except TrackingError:
            raise
        except Exception as exc:
            raise TrackingError(f"Could not initialize the face tracker: {exc}") from exc

    def detect(self, frame: QImage, timestamp_ms: int) -> FaceSample | None:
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
        matrices = result.facial_transformation_matrixes
        rotation = face_rotation(matrices[0]) if matrices is not None and len(matrices) else None
        return FaceSample(position, rotation)

    def close(self) -> None:
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None


class FaceTrackingWorker(QObject):
    """Processes only the newest frame, keeping inference off the GUI thread."""

    statusChanged = Signal(str)
    sampleChanged = Signal(object)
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
            sample = self._tracker.detect(frame, timestamp_ms)
        except Exception as exc:
            logger.exception("Face tracking failed while processing a frame")
            self.statusChanged.emit(f"Tracking error: {exc}")
            self._finish()
            return
        self.sampleChanged.emit(sample)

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
