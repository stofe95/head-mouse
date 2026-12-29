"""Orientation-independent Pong rules in a normalized square court.

``across`` runs along the paddles and ``along`` runs from the computer's end (0)
to the player's end (1). The window decides how those map onto the screen.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

PADDLE_LENGTH = 0.2
PADDLE_THICKNESS = 0.025
PADDLE_MARGIN = 0.04
BALL_RADIUS = 0.015
SERVE_SPEED = 0.55
MAX_BALL_SPEED = 1.3
SPEED_UP = 1.06
MAX_BOUNCE_ANGLE = math.radians(55)
SERVE_DELAY = 0.8
WINNING_SCORE = 7
MAX_STEP = 0.01


@dataclass(frozen=True)
class Difficulty:
    speed: float
    """Fastest computer paddle movement, in court widths per second."""
    error: float
    """Largest aiming error, as a distance across the court."""


DIFFICULTIES = {
    "easy": Difficulty(speed=0.3, error=0.16),
    "medium": Difficulty(speed=0.5, error=0.12),
    "hard": Difficulty(speed=0.8, error=0.07),
}


class PongGame:
    def __init__(self, difficulty: str = "medium", rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self.difficulty = DIFFICULTIES[difficulty]
        self.player = 0.5
        self.reset()

    def set_difficulty(self, name: str) -> None:
        self.difficulty = DIFFICULTIES[name]

    def reset(self) -> None:
        self.computer = 0.5
        self.player_score = 0
        self.computer_score = 0
        self._serve(toward_player=True)

    @property
    def winner(self) -> str | None:
        if self.player_score >= WINNING_SCORE:
            return "player"
        if self.computer_score >= WINNING_SCORE:
            return "computer"
        return None

    def move_player(self, across: float) -> None:
        if math.isfinite(across):
            self.player = _clamp_paddle(across)

    def step(self, elapsed_seconds: float) -> None:
        remaining = max(elapsed_seconds, 0.0)
        # Small substeps keep a fast ball from passing through a paddle.
        while remaining > 0.0 and self.winner is None:
            step = min(remaining, MAX_STEP)
            self._advance(step)
            remaining -= step

    def _serve(self, toward_player: bool) -> None:
        self.ball_across = 0.5
        self.ball_along = 0.5
        angle = self._rng.uniform(-MAX_BOUNCE_ANGLE / 2, MAX_BOUNCE_ANGLE / 2)
        direction = 1.0 if toward_player else -1.0
        self.velocity_across = SERVE_SPEED * math.sin(angle)
        self.velocity_along = direction * SERVE_SPEED * math.cos(angle)
        self.serve_delay = SERVE_DELAY
        self._pick_error()

    def _pick_error(self) -> None:
        self._error = self._rng.uniform(-self.difficulty.error, self.difficulty.error)

    def _advance(self, elapsed: float) -> None:
        self._move_computer(elapsed)
        if self.serve_delay > 0.0:
            self.serve_delay -= elapsed
            return

        self.ball_across += self.velocity_across * elapsed
        previous_along = self.ball_along
        self.ball_along += self.velocity_along * elapsed

        if self.ball_across < BALL_RADIUS:
            self.ball_across = 2 * BALL_RADIUS - self.ball_across
            self.velocity_across = abs(self.velocity_across)
        elif self.ball_across > 1.0 - BALL_RADIUS:
            self.ball_across = 2 * (1.0 - BALL_RADIUS) - self.ball_across
            self.velocity_across = -abs(self.velocity_across)

        face = PADDLE_MARGIN + PADDLE_THICKNESS + BALL_RADIUS
        if self.velocity_along > 0 and previous_along <= 1.0 - face < self.ball_along:
            self._bounce(self.player, 1.0 - face, direction=-1.0)
        elif self.velocity_along < 0 and previous_along >= face > self.ball_along:
            self._bounce(self.computer, face, direction=1.0)

        if self.ball_along > 1.0 + BALL_RADIUS:
            self.computer_score += 1
            self._serve(toward_player=True)
        elif self.ball_along < -BALL_RADIUS:
            self.player_score += 1
            self._serve(toward_player=False)

    def _bounce(self, paddle: float, face: float, direction: float) -> None:
        reach = PADDLE_LENGTH / 2 + BALL_RADIUS
        offset = (self.ball_across - paddle) / reach
        if abs(offset) > 1.0:
            return
        speed = math.hypot(self.velocity_across, self.velocity_along)
        speed = min(speed * SPEED_UP, MAX_BALL_SPEED)
        angle = offset * MAX_BOUNCE_ANGLE
        self.velocity_across = speed * math.sin(angle)
        self.velocity_along = direction * speed * math.cos(angle)
        self.ball_along = face
        self._pick_error()

    def _move_computer(self, elapsed: float) -> None:
        # Chase the ball only while it approaches; otherwise drift back to the center.
        target = self.ball_across + self._error if self.velocity_along < 0 else 0.5
        limit = self.difficulty.speed * elapsed
        move = min(max(target - self.computer, -limit), limit)
        self.computer = _clamp_paddle(self.computer + move)


def _clamp_paddle(across: float) -> float:
    return min(max(across, PADDLE_LENGTH / 2), 1.0 - PADDLE_LENGTH / 2)
