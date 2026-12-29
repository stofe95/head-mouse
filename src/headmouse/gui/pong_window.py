"""Head-controlled Pong window."""

from __future__ import annotations

import time

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QColor, QKeySequence, QPainter, QPaintEvent, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from headmouse.control import CursorSettings
from headmouse.filters import OneEuroFilter
from headmouse.games.pong import (
    BALL_RADIUS,
    PADDLE_LENGTH,
    PADDLE_MARGIN,
    PADDLE_THICKNESS,
    PongGame,
)

FRAME_MS = 16
MAX_FRAME_SECONDS = 0.05
STALE_SECONDS = 0.5


class PongCourt(QWidget):
    """Draw the court with the player at the bottom, or on the left when horizontal."""

    def __init__(self, game: PongGame) -> None:
        super().__init__()
        self._game = game
        self.horizontal = False
        self.setMinimumSize(360, 360)

    def _rect(self, across: float, along: float, width: float, depth: float) -> QRectF:
        """Map a centered court-space rectangle to widget pixels."""
        side = min(self.width(), self.height())
        left = (self.width() - side) / 2
        top = (self.height() - side) / 2
        x, y = across, along
        if self.horizontal:
            x, y = 1.0 - along, across
            width, depth = depth, width
        return QRectF(
            left + (x - width / 2) * side,
            top + (y - depth / 2) * side,
            width * side,
            depth * side,
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.fillRect(self._rect(0.5, 0.5, 1.0, 1.0), QColor("#172330"))
        for index in range(20):
            painter.fillRect(self._rect((index + 0.5) / 20, 0.5, 0.025, 0.005), QColor("#455a70"))
        game = self._game
        offset = PADDLE_MARGIN + PADDLE_THICKNESS / 2
        painter.fillRect(
            self._rect(game.player, 1.0 - offset, PADDLE_LENGTH, PADDLE_THICKNESS),
            QColor("#5cc8ff"),
        )
        painter.fillRect(
            self._rect(game.computer, offset, PADDLE_LENGTH, PADDLE_THICKNESS),
            QColor("#ffb454"),
        )
        painter.setBrush(QColor("#edf3fa"))
        painter.drawEllipse(
            self._rect(game.ball_across, game.ball_along, BALL_RADIUS * 2, BALL_RADIUS * 2)
        )


class PongWindow(QWidget):
    """Play Pong against the computer using face position or head rotation."""

    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("HeadMouse Pong")
        self.resize(680, 720)
        self.game = PongGame()
        self._sample: tuple[float, float] | None = None
        self._sample_time = 0.0
        self._neutral: tuple[float, float] | None = None
        self._filter = OneEuroFilter()
        self._last_frame = 0.0
        self.running = False

        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.court_layout = QComboBox()
        self.court_layout.addItem("Ball up/down — move left/right", "vertical")
        self.court_layout.addItem("Ball left/right — move up/down", "horizontal")
        controls.addWidget(self.court_layout)
        self.difficulty = QComboBox()
        for name in ("Easy", "Medium", "Hard"):
            self.difficulty.addItem(name, name.lower())
        self.difficulty.setCurrentIndex(1)
        controls.addWidget(self.difficulty)
        controls.addWidget(QLabel("Sensitivity"))
        self.sensitivity = QDoubleSpinBox()
        self.sensitivity.setRange(0.2, 10.0)
        self.sensitivity.setSingleStep(0.2)
        self.sensitivity.setDecimals(1)
        self.sensitivity.setSuffix("×")
        self.sensitivity.setValue(1.0)
        controls.addWidget(self.sensitivity)
        self.invert = QCheckBox("Invert")
        controls.addWidget(self.invert)
        layout.addLayout(controls)

        self.score = QLabel()
        self.score.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.score.setStyleSheet("font-size: 20px; font-weight: 700;")
        layout.addWidget(self.score)
        self.court = PongCourt(self.game)
        layout.addWidget(self.court, 1)
        self.status = QLabel()
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        buttons = QHBoxLayout()
        self.start_button = QPushButton("Start (Space)")
        self.recenter_button = QPushButton("Recenter (C)")
        self.restart_button = QPushButton("Restart (R)")
        for button in (self.start_button, self.recenter_button, self.restart_button):
            buttons.addWidget(button)
        layout.addLayout(buttons)

        # Keep Space, C and R available as game keys after clicking a control.
        for widget in (
            self.court_layout,
            self.difficulty,
            self.sensitivity,
            self.invert,
            self.start_button,
            self.recenter_button,
            self.restart_button,
        ):
            widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.start_button.clicked.connect(self.toggle_running)
        self.recenter_button.clicked.connect(self.recenter)
        self.restart_button.clicked.connect(self.restart)
        self.court_layout.currentIndexChanged.connect(self._on_layout_changed)
        self.difficulty.currentIndexChanged.connect(
            lambda: self.game.set_difficulty(self.difficulty.currentData())
        )
        for key, slot in (
            (Qt.Key.Key_Space, self.toggle_running),
            (Qt.Key.Key_C, self.recenter),
            (Qt.Key.Key_R, self.restart),
        ):
            QShortcut(QKeySequence(key), self).activated.connect(slot)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self).activated.connect(self.pause)

        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self._show_status("Start tracking in the main window, then press Space to play.")
        self._refresh()

    def submit_sample(self, coordinates: tuple[float, float] | None) -> None:
        """Accept the latest normalized face position or rotation; None means unavailable."""
        if coordinates is None:
            self._sample = None
            self._filter.reset()
            self.pause("Face lost. Press Space to resume.")
            return
        now = time.monotonic()
        self._sample = self._filter.update(*coordinates, now)
        self._sample_time = now
        self._move_paddle()

    def reset_input(self) -> None:
        """Forget the neutral position, for when the movement method changes."""
        self.pause("Movement method changed. Press Space to recenter and resume.")
        self._sample = None
        self._neutral = None
        self._filter.reset()

    def toggle_running(self) -> None:
        if self.running:
            self.pause()
            return
        if self._sample is None or time.monotonic() - self._sample_time > STALE_SECONDS:
            self._show_status("No face detected. Start tracking in the main window first.")
            return
        if self.game.winner is not None:
            self.game.reset()
        if self._neutral is None:
            self.recenter()
        self.running = True
        self._last_frame = time.monotonic()
        self._timer.start()
        self.start_button.setText("Pause (Space)")
        self._show_status("Playing. Esc pauses.")

    def pause(self, message: str = "Paused. Press Space to resume.") -> None:
        if not self.running:
            return
        self.running = False
        self._timer.stop()
        self.start_button.setText("Start (Space)")
        self._show_status(message)

    def recenter(self) -> None:
        if self._sample is None:
            self._show_status("No face detected, so there is nothing to center on.")
            return
        self._neutral = self._sample
        self._move_paddle()

    def restart(self) -> None:
        self.pause()
        self.game.reset()
        self._show_status("New game. Press Space to play.")
        self._refresh()

    def _on_layout_changed(self) -> None:
        self.pause()
        self.court.horizontal = self.court_layout.currentData() == "horizontal"
        self._move_paddle()
        self._refresh()

    def _move_paddle(self) -> None:
        if self._sample is None or self._neutral is None:
            return
        if self.court.horizontal:
            offset = self._sample[1] - self._neutral[1]
        else:
            # Camera frames are unmirrored, so negate x to move the way the player does.
            offset = self._neutral[0] - self._sample[0]
        if self.invert.isChecked():
            offset = -offset
        scale = CursorSettings().position_scale * self.sensitivity.value()
        self.game.move_player(0.5 + offset * scale)
        self.court.update()

    def _tick(self) -> None:
        now = time.monotonic()
        if now - self._sample_time > STALE_SECONDS:
            self.pause("Tracking stopped. Press Space to resume.")
            return
        self.game.step(min(now - self._last_frame, MAX_FRAME_SECONDS))
        self._last_frame = now
        if self.game.winner is not None:
            won = self.game.winner == "player"
            self.pause(f"{'You win!' if won else 'Computer wins.'} Press Space to play again.")
        self._refresh()

    def _show_status(self, message: str) -> None:
        self.status.setText(message)

    def _refresh(self) -> None:
        self.score.setText(f"Computer {self.game.computer_score}  ·  You {self.game.player_score}")
        self.court.update()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.pause()
        super().closeEvent(event)
        self.closed.emit()
