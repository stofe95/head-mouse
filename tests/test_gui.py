from PySide6.QtGui import QColor, QImage
from PySide6.QtMultimedia import QMediaDevices, QVideoFrame
from PySide6.QtWidgets import QApplication, QLabel

from headmouse.gui.diagnostics import HeadPositionDiagnostics
from headmouse.gui.main_window import MainWindow
from headmouse.input import MouseControlWorker
from headmouse.tracking import FaceSample


def test_window_shows_camera_feedback_without_starting_camera():
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    labels = [label.text() for label in window.findChildren(QLabel)]
    assert "CURSOR CONTROL OFF" in labels
    assert any("Head tracking available" in label for label in labels)
    assert any("Mouse output opt-in" in label for label in labels)
    assert window._camera_selector.count() == len(QMediaDevices.videoInputs())
    assert window._camera is None
    assert window._preview_button.text() == "Start preview"
    assert window._tracking_button.text() == "Start tracking"
    assert not window._tracking_button.isEnabled()
    assert window._preview_button.isEnabled() == bool(QMediaDevices.videoInputs())
    assert window.findChild(HeadPositionDiagnostics) is window._diagnostics
    window.show()
    app.processEvents()
    assert window.isVisible()
    window.close()


def test_gain_changes_live_cursor_output(monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    now = [1.0]
    monkeypatch.setattr("headmouse.input.time.monotonic", lambda: now[0])

    class FakeMouse:
        def __init__(self):
            self.moves = []

        def move_relative(self, dx, dy):
            self.moves.append((dx, dy))

        def release_buttons(self):
            pass

        def close(self):
            pass

    mouse = FakeMouse()
    window._gain_control.setValue(2.0)
    worker = MouseControlWorker(mouse_input=mouse, gain=window._gain_control.value())
    window._cursor_worker = worker
    worker.submit_pose(True, 0.5, 0.5)
    assert worker.calibrate()
    assert worker.enable()
    worker.submit_pose(True, 0.7, 0.5)
    now[0] += 0.1
    worker._output_latest()
    initial_move = mouse.moves[-1][0]
    assert initial_move == 4

    window._gain_control.setValue(10.0)
    now[0] += 0.1
    worker.submit_pose(True, 0.7, 0.5)
    worker._output_latest()
    assert mouse.moves[-1][0] > initial_move
    assert worker.calibrated

    window._gain_control.setValue(100.0)
    now[0] += 0.1
    worker.submit_pose(True, 1.0, 0.5)
    worker._output_latest()
    assert mouse.moves[-1][0] == 160
    worker.disable()
    window._cursor_worker = None
    window.close()
    app.processEvents()


def test_position_mode_moves_to_screen_position_and_escape_stops(monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    now = [1.0]
    monkeypatch.setattr("headmouse.input.time.monotonic", lambda: now[0])

    class FakeMouse:
        def __init__(self):
            self.positions = []

        def move_absolute(self, x, y):
            self.positions.append((x, y))

        def release_buttons(self):
            pass

        def close(self):
            pass

    mouse = FakeMouse()
    worker = MouseControlWorker(mouse_input=mouse)
    worker.set_screen_area(100, 50, 1001, 501)
    window._cursor_worker = worker
    window._control_mode.setCurrentIndex(1)
    worker.submit_pose(True, 0.5, 0.5)
    assert worker.calibrate()
    assert worker.enable()

    for _ in range(2):
        now[0] += 0.1
        worker.submit_pose(True, 0.5, 0.5)
        worker._output_latest()
    assert mouse.positions == [(600, 300)]

    worker.disable()
    assert worker.enable()
    worker.submit_pose(True, 1.0, 0.0)
    now[0] += 0.1
    worker._output_latest()
    assert mouse.positions[-1] == (1100, 50)

    window._stop_shortcut.activated.emit()
    assert not worker._enabled
    assert worker.enable()
    window._control_mode.setCurrentIndex(0)
    assert not worker._enabled
    assert worker.calibrated
    window._cursor_worker = None
    window.close()
    app.processEvents()


def test_switching_movement_method_stops_and_requires_new_calibration(monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    now = [1.0]
    monkeypatch.setattr("headmouse.input.time.monotonic", lambda: now[0])

    class FakeMouse:
        def __init__(self):
            self.moves = []

        def move_relative(self, dx, dy):
            self.moves.append((dx, dy))

        def release_buttons(self):
            pass

        def close(self):
            pass

    mouse = FakeMouse()
    worker = MouseControlWorker(mouse_input=mouse)
    window._cursor_worker = worker
    sample = FaceSample((0.3, 0.4), (0.6, 0.7))
    window._on_tracking_sample(sample)
    assert worker.calibrate()
    assert worker.enable()

    window._movement_method.setCurrentIndex(1)
    assert not worker.calibrated
    assert not worker.enable()
    assert not worker.calibrate()
    assert window._diagnostics._neutral is None

    window._on_tracking_sample(sample)
    assert window._diagnostics._position == (0.6, 0.7)
    assert worker.calibrate()
    assert window._diagnostics._position != sample.position
    assert worker.enable()
    window._on_tracking_sample(FaceSample((0.3, 0.4), (0.9, 0.9)))
    now[0] += 0.1
    worker._output_latest()
    assert mouse.moves[-1][0] > 0
    assert mouse.moves[-1][1] > 0
    window._on_tracking_sample(FaceSample((0.3, 0.4), None))
    assert not window._calibrate_button.isEnabled()
    assert not worker._enabled
    window._cursor_worker = None
    window.close()
    app.processEvents()


def test_open_game_receives_samples_and_blocks_cursor_control():
    app = QApplication.instance() or QApplication([])
    window = MainWindow()

    class FakeMouse:
        def release_buttons(self):
            pass

        def close(self):
            pass

    worker = MouseControlWorker(mouse_input=FakeMouse())
    worker.stateChanged.connect(window._on_cursor_state_changed)
    window._cursor_worker = worker
    sample = FaceSample((0.5, 0.5), (0.5, 0.5))
    window._on_tracking_sample(sample)
    assert worker.calibrate()
    window._toggle_cursor_control()
    assert worker._enabled

    window._pong_button.click()
    assert not worker._enabled
    window._on_tracking_sample(sample)
    assert window._pong._sample == sample.position
    assert not window._cursor_button.isEnabled()
    window._toggle_cursor_control()
    assert not worker._enabled

    window._pong.close()
    assert window._cursor_button.isEnabled()
    window._cursor_worker = None
    window.close()
    app.processEvents()


def test_preview_flip_and_filter_controls_keep_tracking_coordinates():
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    worker = MouseControlWorker()
    window._cursor_worker = worker
    window._control_mode.setCurrentIndex(1)
    window._position_filter.setCurrentIndex(1)
    assert worker._position_filter is not None

    class FrameReceiver:
        def __init__(self):
            self.image = None

        def submit_frame(self, image, timestamp):
            self.image = image

    receiver = FrameReceiver()
    window._tracking_worker = receiver
    image = QImage(2, 1, QImage.Format.Format_RGB32)
    image.setPixelColor(0, 0, QColor("red"))
    image.setPixelColor(1, 0, QColor("blue"))
    window._flip_preview.setChecked(True)
    assert window._video_widget.transform().m11() == -1
    window._on_video_frame(QVideoFrame(image))
    assert receiver.image.pixelColor(0, 0) == QColor("red")
    window._flip_preview.setChecked(False)
    assert window._video_widget.transform().m11() == 1
    window._tracking_worker = None
    window._cursor_worker = None
    window.close()
    app.processEvents()
