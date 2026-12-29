"""Time-aware filters for two-dimensional tracking samples."""

import math
from typing import Protocol


class PositionFilter(Protocol):
    def update(self, x: float, y: float, timestamp: float) -> tuple[float, float]: ...

    def reset(self) -> None: ...


class OneEuroFilter:
    """Reduce jitter at low speeds while responding quickly to larger movements."""

    def __init__(
        self, min_cutoff: float = 1.0, beta: float = 1.0, derivative_cutoff: float = 1.0
    ) -> None:
        self._min_cutoff = min_cutoff
        self._beta = beta
        self._derivative_cutoff = derivative_cutoff
        self.reset()

    def reset(self) -> None:
        self._timestamp: float | None = None
        self._raw = (0.0, 0.0)
        self._value = (0.0, 0.0)
        self._derivative = (0.0, 0.0)

    @staticmethod
    def _alpha(cutoff: float, elapsed: float) -> float:
        return 1.0 / (1.0 + 1.0 / (2.0 * math.pi * cutoff * elapsed))

    def update(self, x: float, y: float, timestamp: float) -> tuple[float, float]:
        if self._timestamp is None:
            self._timestamp = timestamp
            self._raw = self._value = (x, y)
            return self._value
        elapsed = timestamp - self._timestamp
        if elapsed <= 0:
            return self._value
        derivative_alpha = self._alpha(self._derivative_cutoff, elapsed)
        values = (x, y)
        derivatives = tuple(
            derivative_alpha * ((value - raw) / elapsed) + (1 - derivative_alpha) * previous
            for value, raw, previous in zip(values, self._raw, self._derivative, strict=True)
        )
        filtered = []
        for value, previous, derivative in zip(values, self._value, derivatives, strict=True):
            alpha = self._alpha(self._min_cutoff + self._beta * abs(derivative), elapsed)
            filtered.append(alpha * value + (1 - alpha) * previous)
        self._timestamp = timestamp
        self._raw = values
        self._derivative = (derivatives[0], derivatives[1])
        self._value = (filtered[0], filtered[1])
        return self._value
