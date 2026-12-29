from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import QApplication, QLabel

from headmouse.gui.diagnostics import HeadPositionDiagnostics
from headmouse.gui.main_window import MainWindow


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
