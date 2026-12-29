import random
import time

from PySide6.QtWidgets import QApplication

from headmouse.games.pong import MAX_BALL_SPEED, PADDLE_LENGTH, WINNING_SCORE, PongGame
from headmouse.gui.pong_window import PongWindow


def _game(**ball):
    game = PongGame(rng=random.Random(1))
    game.serve_delay = 0.0
    for name, value in ball.items():
        setattr(game, name, value)
    return game


def test_paddle_returns_ball_and_steers_by_hit_position():
    game = _game(ball_across=0.56, ball_along=0.85, velocity_across=0.0, velocity_along=1.0)
    game.move_player(0.5)
    game.step(0.1)
    assert game.velocity_along < 0
    assert game.velocity_across > 0

    game.velocity_along = -MAX_BALL_SPEED
    game.velocity_across = 0.0
    game.ball_across, game.ball_along, game.computer = 0.5, 0.12, 0.5
    game.step(0.05)
    assert game.velocity_along > 0
    assert abs(game.velocity_along) <= MAX_BALL_SPEED


def test_miss_scores_and_game_ends_at_winning_score():
    game = _game(ball_across=0.9, ball_along=0.85, velocity_across=0.0, velocity_along=1.0)
    game.move_player(0.0)
    assert game.player == PADDLE_LENGTH / 2
    game.step(0.3)
    assert game.computer_score == 1
    assert game.serve_delay > 0

    game.computer_score = WINNING_SCORE
    assert game.winner == "computer"
    position = game.ball_along
    game.step(1.0)
    assert game.ball_along == position


def test_computer_is_speed_limited_and_hard_is_faster():
    moved = {}
    for name in ("easy", "hard"):
        game = _game(ball_across=0.95, ball_along=0.6, velocity_across=0.0, velocity_along=-0.1)
        game.set_difficulty(name)
        game.step(0.1)
        moved[name] = game.computer - 0.5
    assert 0 < moved["easy"] < moved["hard"] <= 0.081


def test_paddle_follows_head_in_both_layouts():
    app = QApplication.instance() or QApplication([])
    window = PongWindow()
    window.submit_sample((0.5, 0.5))
    window.recenter()

    def move(x, y):
        window._filter.reset()
        window.submit_sample((x, y))
        return window.game.player

    # Moving toward the user's right lowers x in an unmirrored frame.
    assert move(0.4, 0.5) > 0.5
    window.invert.setChecked(True)
    assert move(0.4, 0.5) < 0.5
    window.invert.setChecked(False)

    window.court_layout.setCurrentIndex(1)
    assert move(0.4, 0.5) == 0.5
    assert move(0.5, 0.6) > 0.5
    window.show()
    window.grab()
    window.close()
    app.processEvents()


def test_pong_pauses_on_face_loss_and_stale_tracking():
    app = QApplication.instance() or QApplication([])
    window = PongWindow()
    window.toggle_running()
    assert not window.running

    window.submit_sample((0.5, 0.5))
    window.toggle_running()
    assert window.running
    window.submit_sample(None)
    assert not window.running

    window.submit_sample((0.5, 0.5))
    window.toggle_running()
    window._sample_time = time.monotonic() - 1.0
    window._tick()
    assert not window.running
    window.close()
    app.processEvents()
