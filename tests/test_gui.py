from PySide6.QtWidgets import QApplication, QLabel

from headmouse.gui.main_window import MainWindow


def test_window_reports_safe_unavailable_state():
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    labels = [label.text() for label in window.findChildren(QLabel)]
    assert "CURSOR CONTROL OFF" in labels
    assert any("Mouse output unavailable" in label for label in labels)
    window.show()
    app.processEvents()
    assert window.isVisible()
    window.close()
