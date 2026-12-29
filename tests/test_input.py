import pytest

from headmouse.input import MouseControlWorker


@pytest.mark.parametrize("gain", [0.0, -1.0, float("inf"), float("nan"), 1e308])
def test_cursor_gain_rejects_invalid_values(gain):
    worker = MouseControlWorker()
    with pytest.raises(ValueError, match="positive and produce a finite sensitivity"):
        worker.set_gain(gain)


def test_position_filter_uses_new_samples_and_resets_on_loss(monkeypatch):
    now = [1.0]
    monkeypatch.setattr("headmouse.input.time.monotonic", lambda: now[0])
    worker = MouseControlWorker()
    worker.set_position_filter("one_euro")
    worker.set_position_mode(True)
    worker.submit_pose(True, 0.5, 0.5)
    assert worker.calibrate()
    now[0] += 0.1
    worker.submit_pose(True, 0.6, 0.4)
    assert worker._latest_pose is not None
    assert 0.5 < worker._latest_pose[1] < 0.6
    assert 0.4 < worker._latest_pose[2] < 0.5
    worker.submit_pose(False, 0.0, 0.0)
    now[0] += 0.1
    worker.submit_pose(True, 0.8, 0.2)
    assert worker._latest_pose[1:3] == (0.8, 0.2)
    worker.set_position_mode(False)
    now[0] += 0.1
    worker.submit_pose(True, 0.2, 0.3)
    assert worker._latest_pose[1:3] == (0.2, 0.3)
    worker.set_position_mode(True)
    worker.set_position_filter("none")
    worker.submit_pose(True, 0.7, 0.6)
    assert worker._latest_pose[1:3] == (0.7, 0.6)
    with pytest.raises(ValueError, match="Unknown position filter"):
        worker.set_position_filter("unknown")


def test_position_filter_reduces_cursor_movement(monkeypatch):
    now = [1.0]
    monkeypatch.setattr("headmouse.input.time.monotonic", lambda: now[0])

    class FakeMouse:
        def __init__(self):
            self.positions = []

        def move_absolute(self, x, y):
            self.positions.append((x, y))

        def release_buttons(self):
            pass

    mice = [FakeMouse(), FakeMouse()]
    workers = [MouseControlWorker(mouse_input=mouse) for mouse in mice]
    for worker in workers:
        worker.set_position_mode(True)
        worker.set_screen_area(0, 0, 1001, 1001)
    workers[1].set_position_filter("one_euro")
    for worker in workers:
        worker.submit_pose(True, 0.5, 0.5)
        assert worker.calibrate()
        assert worker.enable()
        worker._output_latest()
    now[0] += 0.1
    for worker in workers:
        worker.submit_pose(True, 0.6, 0.5)
        worker._output_latest()
    assert 500 < mice[1].positions[-1][0] < mice[0].positions[-1][0]
