"""Pure head-pose-to-cursor velocity and position mapping."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class CursorSettings:
    dead_zone: float = 0.025
    sensitivity: float = 900.0
    smoothing: float = 0.35
    max_velocity: float = 1600.0
    # Screen widths/heights travelled per unit of normalized head movement.
    position_scale: float = 3.0
    position_smoothing_seconds: float = 0.08


class CursorController:
    """Map a calibrated face position to cursor velocity or screen position."""

    def __init__(self, settings: CursorSettings | None = None) -> None:
        self.settings = settings or CursorSettings()
        self._neutral: tuple[float, float] | None = None
        self._filtered_velocity = (0.0, 0.0)
        self._filtered_target: tuple[float, float] | None = None

    @property
    def calibrated(self) -> bool:
        return self._neutral is not None

    def calibrate(self, x: float, y: float) -> None:
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("Calibration position must contain finite coordinates.")
        if not 0.0 <= x <= 1.0 or not 0.0 <= y <= 1.0:
            raise ValueError("Calibration position must be normalized between 0 and 1.")
        self._neutral = (x, y)
        self.stop()

    def reset(self) -> None:
        self._neutral = None
        self.stop()

    def update(self, x: float, y: float, elapsed_seconds: float) -> tuple[float, float]:
        del elapsed_seconds
        if self._neutral is None:
            return (0.0, 0.0)
        if not math.isfinite(x) or not math.isfinite(y):
            return (0.0, 0.0)

        dx = x - self._neutral[0]
        dy = y - self._neutral[1]
        vx = self._axis_velocity(dx)
        vy = self._axis_velocity(dy)

        smoothing = min(max(self.settings.smoothing, 0.0), 1.0)
        vx = smoothing * self._filtered_velocity[0] + (1.0 - smoothing) * vx
        vy = smoothing * self._filtered_velocity[1] + (1.0 - smoothing) * vy
        self._filtered_velocity = (vx, vy)

        limit = max(0.0, self.settings.max_velocity)
        vx = min(max(vx, -limit), limit)
        vy = min(max(vy, -limit), limit)
        return (vx, vy)

    def target(self, x: float, y: float, elapsed_seconds: float) -> tuple[float, float] | None:
        """Return the screen position as 0-1 fractions, with neutral at the center."""
        if self._neutral is None or not math.isfinite(x) or not math.isfinite(y):
            return None

        scale = max(0.0, self.settings.position_scale)
        tx = min(max(0.5 + (x - self._neutral[0]) * scale, 0.0), 1.0)
        ty = min(max(0.5 + (y - self._neutral[1]) * scale, 0.0), 1.0)

        time_constant = self.settings.position_smoothing_seconds
        if self._filtered_target is not None and time_constant > 0.0:
            keep = math.exp(-max(elapsed_seconds, 0.0) / time_constant)
            tx = keep * self._filtered_target[0] + (1.0 - keep) * tx
            ty = keep * self._filtered_target[1] + (1.0 - keep) * ty
        self._filtered_target = (tx, ty)
        return (tx, ty)

    def stop(self) -> tuple[float, float]:
        self._filtered_velocity = (0.0, 0.0)
        self._filtered_target = None
        return (0.0, 0.0)

    def _axis_velocity(self, distance: float) -> float:
        dead_zone = max(0.0, self.settings.dead_zone)
        if abs(distance) <= dead_zone:
            return 0.0
        magnitude = (abs(distance) - dead_zone) / max(1.0 - dead_zone, 1e-6)
        magnitude = min(magnitude, 1.0)
        direction = 1.0 if distance > 0.0 else -1.0
        return direction * magnitude * magnitude * max(0.0, self.settings.sensitivity)
