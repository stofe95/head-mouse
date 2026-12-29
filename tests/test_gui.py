from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import QApplication, QLabel

from headmouse.gui.diagnostics import HeadPositionDiagnostics
from headmouse.gui.main_window import MainWindow
from headmouse.input import MouseControlWorker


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
