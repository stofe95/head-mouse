from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication

from headmouse.gui.diagnostics import HeadPositionDiagnostics


def test_head_position_diagnostics_renders_tracking_and_cursor_data():
    app = QApplication.instance() or QApplication([])
    diagnostics = HeadPositionDiagnostics()
    diagnostics.resize(400, 170)
    diagnostics.set_position(0.6, 0.4)
    diagnostics.set_neutral(0.5, 0.5)
    diagnostics.set_cursor_output(120.0, -80.0, 1, -1)

    diagnostics.render(QPixmap(diagnostics.size()))

    assert diagnostics._position == (0.6, 0.4)
    assert diagnostics._neutral == (0.5, 0.5)
    assert diagnostics._velocity == (120.0, -80.0)
    assert diagnostics._movement == (1, -1)
    diagnostics.close()
    app.processEvents()
