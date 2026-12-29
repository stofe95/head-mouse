"""Mouse input backends and the cursor-control output worker."""

from __future__ import annotations

import logging
import math
import time
from dataclasses import replace
from threading import Lock
from typing import Protocol

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from headmouse.control import CursorController, CursorSettings
from headmouse.filters import OneEuroFilter, PositionFilter

logger = logging.getLogger(__name__)


class MouseInputError(RuntimeError):
    """The operating system rejected or could not perform mouse output."""


class MouseInput(Protocol):
    def move_relative(self, dx: int, dy: int) -> None:
        """Move the cursor by a relative integer offset."""

    def move_absolute(self, x: int, y: int) -> None:
        """Move the cursor to a desktop position."""

    def release_buttons(self) -> None:
        """Release every button held by the input backend."""

    def close(self) -> None:
        """Release resources and held input."""


class PynputMouseInput:
    """Cross-platform mouse output using pynput."""

    def __init__(self) -> None:
        try:
            from pynput import mouse  # type: ignore[import-untyped]
        except (ImportError, RuntimeError) as exc:
            raise MouseInputError(
                "Mouse control is unavailable. Install pynput and use a supported desktop session."
            ) from exc
        try:
            self._controller = mouse.Controller()
        except Exception as exc:
            raise MouseInputError(f"Could not initialize mouse output: {exc}") from exc
        self._held_buttons: set[object] = set()
        self._mouse = mouse

    def move_relative(self, dx: int, dy: int) -> None:
        if dx == 0 and dy == 0:
            return
        try:
            x, y = self._controller.position
            self._controller.position = (x + dx, y + dy)
        except Exception as exc:
            raise MouseInputError(f"Could not move the cursor: {exc}") from exc

    def move_absolute(self, x: int, y: int) -> None:
        try:
            self._controller.position = (x, y)
        except Exception as exc:
            raise MouseInputError(f"Could not move the cursor: {exc}") from exc

    def release_buttons(self) -> None:
        for button in tuple(self._held_buttons):
            try:
                self._controller.release(button)
            except Exception:
                pass
            finally:
                self._held_buttons.discard(button)

    def close(self) -> None:
        self.release_buttons()


class MouseControlWorker(QObject):
    """Runs a bounded latest-pose loop and fails safe on stale or lost tracking."""

    stateChanged = Signal(str)
    statusChanged = Signal(str)
    calibrationChanged = Signal(float, float)
    cursorDiagnosticsChanged = Signal(float, float, int, int)
    cursorTargetChanged = Signal(int, int)
    finished = Signal()

    def __init__(
        self,
        mouse_input: MouseInput | None = None,
        stale_seconds: float = 0.20,
        output_interval_seconds: float = 0.008,
        gain: float = 1.0,
    ) -> None:
        super().__init__()
        self._lock = Lock()
        self._controller_lock = Lock()
        self._controller = CursorController()
        self._position_mode = False
        self._position_filter: PositionFilter | None = None
        self._screen_area: tuple[int, int, int, int] | None = None
        self._last_target: tuple[int, int] | None = None
        self.set_gain(gain)
        self._mouse_input = mouse_input
        self._stale_seconds = stale_seconds
        self._output_interval_seconds = output_interval_seconds
        self._latest_pose: tuple[bool, float, float, float] | None = None
        self._enabled = False
        self._stop_requested = False
        self._timer: QTimer | None = None
        self._last_output_time = time.monotonic()
        self._mouse_error: str | None = None
        self._finished = False

    @property
    def calibrated(self) -> bool:
        with self._controller_lock:
            return self._controller.calibrated

    def set_gain(self, gain: float) -> None:
        sensitivity = CursorSettings().sensitivity * gain
        if not math.isfinite(sensitivity) or gain <= 0:
            raise ValueError("Cursor gain must be positive and produce a finite sensitivity.")
        with self._controller_lock:
            self._controller.settings = replace(
                self._controller.settings,
                sensitivity=sensitivity,
                position_scale=CursorSettings().position_scale * gain,
            )

    def set_position_mode(self, enabled: bool) -> None:
        """Select position control (True) or velocity control; turns cursor control off."""
        if enabled == self._position_mode:
            return
        self.disable("Control mode changed. Enable cursor control to continue.")
        with self._lock:
            self._position_mode = enabled
            if self._position_filter is not None:
                self._position_filter.reset()

    def set_position_filter(self, name: str) -> None:
        """Select a filter for position-mode tracking samples."""
        filters: dict[str, type[PositionFilter]] = {"one_euro": OneEuroFilter}
        if name != "none" and name not in filters:
            raise ValueError(f"Unknown position filter: {name}")
        with self._lock:
            self._position_filter = filters[name]() if name != "none" else None

    def set_screen_area(self, left: int, top: int, width: int, height: int) -> None:
        """Set the desktop rectangle, in mouse coordinates, used by position control."""
        self._screen_area = (left, top, width, height)

    def reset_calibration(self) -> None:
        self.disable("Movement method changed. Calibrate again before enabling cursor control.")
        with self._lock:
            self._latest_pose = None
        with self._controller_lock:
            self._controller.reset()

    @Slot()
    def start(self) -> None:
        if self._mouse_input is None:
            try:
                self._mouse_input = PynputMouseInput()
            except MouseInputError as exc:
                logger.warning("Mouse output unavailable: %s", exc)
                self.statusChanged.emit(str(exc))
                self.stateChanged.emit("unavailable")
                self._finish()
                return

        logger.info("Mouse output initialized with %s", type(self._mouse_input).__name__)
        self.stateChanged.emit("disabled")
        self._timer = QTimer(self)
        self._timer.setInterval(max(4, round(self._output_interval_seconds * 1000)))
        self._timer.timeout.connect(self._output_latest)
        self._timer.start()

    def submit_pose(self, found: bool, x: float, y: float) -> None:
        with self._lock:
            if self._stop_requested:
                return
            now = time.monotonic()
            if self._position_filter is not None:
                if not found or not math.isfinite(x) or not math.isfinite(y):
                    self._position_filter.reset()
                elif self._position_mode:
                    x, y = self._position_filter.update(x, y, now)
            self._latest_pose = (found, x, y, now)

    def calibrate(self) -> bool:
        with self._lock:
            pose = self._latest_pose
        if pose is None or not pose[0]:
            self.statusChanged.emit(
                "Move the head to the desired neutral position, then calibrate."
            )
            return False
        with self._controller_lock:
            try:
                self._controller.calibrate(pose[1], pose[2])
            except ValueError as exc:
                self.statusChanged.emit(str(exc))
                return False
        logger.info("Cursor calibrated at x=%.4f y=%.4f", pose[1], pose[2])
        self.calibrationChanged.emit(pose[1], pose[2])
        self.statusChanged.emit("Neutral position calibrated. Cursor control is still off.")
        self.stateChanged.emit("calibrated")
        return True

    def enable(self) -> bool:
        with self._controller_lock:
            calibrated = self._controller.calibrated
        if not calibrated:
            self.statusChanged.emit(
                "Calibrate the neutral head position before enabling cursor control."
            )
            return False
        if self._position_mode and self._screen_area is None:
            self.statusChanged.emit("Position control needs a screen, but none was detected.")
            return False
        with self._controller_lock:
            self._controller.stop()
        self._last_target = None
        with self._lock:
            self._enabled = True
        logger.info("Cursor control enabled")
        self.statusChanged.emit("Cursor control is on.")
        self.stateChanged.emit("enabled")
        return True

    def disable(self, reason: str = "Cursor control disabled.") -> None:
        with self._lock:
            was_enabled = self._enabled
            self._enabled = False
            if self._position_filter is not None:
                self._position_filter.reset()
        if was_enabled:
            logger.info("Cursor control disabled: %s", reason)
        with self._controller_lock:
            self._controller.stop()
        if self._mouse_input is not None:
            try:
                self._mouse_input.release_buttons()
            except MouseInputError as exc:
                reason = f"{reason} {exc}"
        self.statusChanged.emit(reason)
        self.stateChanged.emit("disabled")

    def request_stop(self) -> None:
        with self._lock:
            self._stop_requested = True
        self.disable("Cursor control stopped.")
        self._finish()

    @Slot()
    def _output_latest(self) -> None:
        now = time.monotonic()
        with self._lock:
            pose = self._latest_pose
            stop_requested = self._stop_requested
            enabled = self._enabled
        if stop_requested:
            self._finish()
            return
        if not enabled:
            return
        if pose is None or not pose[0] or now - pose[3] > self._stale_seconds:
            self.disable("Cursor control stopped: tracking is lost or stale.")
            return

        elapsed = min(now - self._last_output_time, 0.1)
        self._last_output_time = now
        if self._position_mode:
            self._output_position(pose[1], pose[2], elapsed)
            return
        with self._controller_lock:
            vx, vy = self._controller.update(pose[1], pose[2], elapsed)
        dx = round(vx * elapsed)
        dy = round(vy * elapsed)
        self.cursorDiagnosticsChanged.emit(vx, vy, dx, dy)
        if dx == 0 and dy == 0:
            return
        try:
            if self._mouse_input is None:
                raise MouseInputError("Mouse output is unavailable.")
            self._mouse_input.move_relative(dx, dy)
            logger.debug(
                "Cursor output pose=(%.4f, %.4f) velocity=(%.1f, %.1f) px/s movement=(%d, %d) px",
                pose[1],
                pose[2],
                vx,
                vy,
                dx,
                dy,
            )
        except MouseInputError as exc:
            self._fail_output(exc)

    def _output_position(self, x: float, y: float, elapsed: float) -> None:
        with self._controller_lock:
            target = self._controller.target(x, y, elapsed)
        if target is None or self._screen_area is None:
            return
        left, top, width, height = self._screen_area
        pixel = (left + round(target[0] * (width - 1)), top + round(target[1] * (height - 1)))
        self.cursorTargetChanged.emit(*pixel)
        if pixel == self._last_target:
            return
        try:
            if self._mouse_input is None:
                raise MouseInputError("Mouse output is unavailable.")
            self._mouse_input.move_absolute(*pixel)
            self._last_target = pixel
            logger.debug("Cursor output pose=(%.4f, %.4f) position=(%d, %d) px", x, y, *pixel)
        except MouseInputError as exc:
            self._fail_output(exc)

    def _fail_output(self, exc: MouseInputError) -> None:
        self._mouse_error = str(exc)
        logger.error("Mouse output failed", exc_info=exc)
        self.disable(f"Cursor control stopped: {exc}")
        self._finish()

    def _finish(self) -> None:
        if self._finished:
            return
        self._finished = True
        if self._timer is not None:
            self._timer.stop()
        if self._mouse_input is not None:
            try:
                self._mouse_input.close()
            except MouseInputError as exc:
                self.statusChanged.emit(f"Mouse output cleanup error: {exc}")
        self.finished.emit()
