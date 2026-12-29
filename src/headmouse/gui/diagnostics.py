"""Visual diagnostics for tracked head position and cursor output."""

from __future__ import annotations

import math

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget


class HeadPositionDiagnostics(QWidget):
    """Plot normalized face position relative to calibration and show cursor output."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._position: tuple[float, float] | None = None
        self._neutral: tuple[float, float] | None = None
        self._velocity = (0.0, 0.0)
        self._movement = (0, 0)
        self._target: tuple[int, int] | None = None
        self._rotation_mode = False
        self.setObjectName("headPositionDiagnostics")
        self.setMinimumHeight(130)
        self.setMaximumHeight(145)

    def set_position(self, x: float, y: float) -> None:
        if math.isfinite(x) and math.isfinite(y) and 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0:
            self._position = (x, y)
        else:
            self._position = None
        self.update()

    def set_rotation_mode(self, enabled: bool) -> None:
        self._rotation_mode = enabled
        self.clear_position()
        self.clear_neutral()

    def clear_position(self) -> None:
        self._position = None
        self._velocity = (0.0, 0.0)
        self._movement = (0, 0)
        self._target = None
        self.update()

    def set_neutral(self, x: float, y: float) -> None:
        self._neutral = (x, y)
        self.update()

    def clear_neutral(self) -> None:
        self._neutral = None
        self.update()

    def set_cursor_output(self, vx: float, vy: float, dx: int, dy: int) -> None:
        self._velocity = (vx, vy)
        self._movement = (dx, dy)
        self._target = None
        self.update()

    def set_cursor_target(self, x: int, y: int) -> None:
        self._target = (x, y)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(Qt.GlobalColor.gray, 1))
        heading = (
            "HEAD ROTATION  ·  normalized yaw / pitch"
            if self._rotation_mode
            else "HEAD POSITION  ·  normalized camera coordinates"
        )
        painter.drawText(0, 16, heading)

        plot = self.rect().adjusted(12, 27, -12, -38)
        painter.setPen(QPen(Qt.GlobalColor.darkGray, 1))
        painter.drawRect(plot)
        painter.drawLine(
            plot.left() + plot.width() // 2,
            plot.top(),
            plot.left() + plot.width() // 2,
            plot.bottom(),
        )
        painter.drawLine(
            plot.left(),
            plot.top() + plot.height() // 2,
            plot.right(),
            plot.top() + plot.height() // 2,
        )
        painter.setPen(QPen(Qt.GlobalColor.gray, 1))
        painter.drawText(plot.left(), plot.bottom() + 14, "0")
        painter.drawText(plot.right() - 8, plot.bottom() + 14, "1")
        painter.drawText(plot.left() + 5, plot.top() + 12, "0")
        painter.drawText(plot.left() + 5, plot.bottom() - 2, "1")

        if self._neutral is not None:
            point = self._map_point(plot, self._neutral)
            painter.setPen(QPen(Qt.GlobalColor.yellow, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(point, 7, 7)
            painter.drawText(point.x() + 9, point.y() - 5, "neutral")

        if self._position is not None:
            point = self._map_point(plot, self._position)
            painter.setPen(QPen(Qt.GlobalColor.cyan, 2))
            painter.setBrush(Qt.GlobalColor.cyan)
            painter.drawEllipse(point, 4, 4)
            painter.drawText(
                point.x() + 8, point.y() + 15, "head" if self._rotation_mode else "face"
            )

        output = (
            f"Velocity: {self._velocity[0]:+.0f}, {self._velocity[1]:+.0f} px/s    "
            f"Output: {self._movement[0]:+d}, {self._movement[1]:+d} px/tick"
            if self._target is None
            else f"Target: {self._target[0]}, {self._target[1]} px"
        )
        status = (
            f"{'Rotation' if self._rotation_mode else 'Face'}: "
            f"{self._format_position(self._position)}    "
            f"Neutral: {self._format_position(self._neutral)}    "
            f"{output}"
        )
        painter.setPen(QPen(Qt.GlobalColor.white, 1))
        painter.drawText(0, self.height() - 7, status)

    @staticmethod
    def _map_point(plot: QRect, position: tuple[float, float]) -> QPoint:
        return QPoint(
            plot.left() + round(position[0] * plot.width()),
            plot.top() + round(position[1] * plot.height()),
        )

    @staticmethod
    def _format_position(position: tuple[float, float] | None) -> str:
        if position is None:
            return "—"
        return f"{position[0]:.3f}, {position[1]:.3f}"
