import io
import logging
from types import SimpleNamespace

import pytest
from PySide6.QtGui import QImage

from headmouse import tracking


class ModelResponse(io.BytesIO):
    headers: dict[str, str] = {}


def test_face_position_uses_eye_center():
    landmarks = [SimpleNamespace(x=0.0, y=0.0) for _ in range(264)]
    landmarks[33] = SimpleNamespace(x=0.3, y=0.4)
    landmarks[263] = SimpleNamespace(x=0.7, y=0.6)

    assert tracking.face_position(landmarks) == (0.5, 0.5)


def test_face_position_returns_none_for_incomplete_landmarks():
    assert tracking.face_position([]) is None


def test_tracker_processes_rgb_frames_with_monotonic_timestamps(tmp_path, monkeypatch, caplog):
    model_path = tmp_path / "face_landmarker.task"
    model_path.write_bytes(b"model")
    landmarks = [SimpleNamespace(x=0.0, y=0.0) for _ in range(264)]
    landmarks[33] = SimpleNamespace(x=0.3, y=0.4)
    landmarks[263] = SimpleNamespace(x=0.7, y=0.6)
    timestamps = []
    images = []

    class FakeLandmarker:
        def detect_for_video(self, image, timestamp_ms):
            images.append(image)
            timestamps.append(timestamp_ms)
            return SimpleNamespace(face_landmarks=[landmarks])

        def close(self):
            pass

    landmarker = FakeLandmarker()
    media_pipe = SimpleNamespace(
        Image=lambda **kwargs: kwargs,
        ImageFormat=SimpleNamespace(SRGB="srgb"),
    )
    tasks_python = SimpleNamespace(BaseOptions=lambda **kwargs: kwargs)
    vision = SimpleNamespace(
        FaceLandmarkerOptions=lambda **kwargs: kwargs,
        RunningMode=SimpleNamespace(VIDEO="video"),
        FaceLandmarker=SimpleNamespace(
            create_from_options=lambda options: landmarker,
        ),
    )
    modules = {
        "mediapipe": media_pipe,
        "mediapipe.tasks.python": tasks_python,
        "mediapipe.tasks.python.vision": vision,
    }
    import_module = tracking.importlib.import_module
    monkeypatch.setattr(
        tracking.importlib,
        "import_module",
        lambda name: modules[name] if name in modules else import_module(name),
    )

    tracker = tracking.FaceTracker(model_path)
    caplog.set_level(logging.DEBUG, logger=tracking.__name__)
    tracker.start()
    frame = QImage(2, 2, QImage.Format.Format_RGB888)
    frame.fill(0)

    assert tracker.detect(frame, 20) == (0.5, 0.5)
    assert tracker.detect(frame, 19) == (0.5, 0.5)
    tracker.close()

    assert timestamps == [20, 21]
    assert images[0]["image_format"] == "srgb"
    assert images[0]["data"].shape == (2, 2, 3)
    assert "Detected face position x=0.5000 y=0.5000" in caplog.text


def test_download_model_publishes_file_and_reuses_cache(tmp_path, monkeypatch):
    model_path = tmp_path / "models" / "face_landmarker.task"
    payload = b"model-data"
    downloads = 0

    def open_model(*args, **kwargs):
        nonlocal downloads
        downloads += 1
        return ModelResponse(payload)

    monkeypatch.setattr(tracking.request, "urlopen", open_model)
    tracking.download_model(model_path)
    tracking.download_model(model_path)

    assert model_path.read_bytes() == payload
    assert downloads == 1
    assert list(model_path.parent.iterdir()) == [model_path]


def test_download_model_rejects_empty_response(tmp_path, monkeypatch):
    model_path = tmp_path / "face_landmarker.task"
    monkeypatch.setattr(tracking.request, "urlopen", lambda *args, **kwargs: ModelResponse())

    with pytest.raises(tracking.TrackingError, match="download was empty"):
        tracking.download_model(model_path)

    assert not model_path.exists()
