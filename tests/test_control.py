from headmouse.control import CursorController, CursorSettings


def test_cursor_controller_calibrates_and_maps_distance():
    controller = CursorController(CursorSettings(dead_zone=0.1, sensitivity=1000.0, smoothing=0.0))
    controller.calibrate(0.5, 0.5)

    vx, vy = controller.update(0.5, 0.5, 0.008)
    assert (vx, vy) == (0.0, 0.0)

    vx, vy = controller.update(0.7, 0.3, 0.008)
    assert vx > 0
    assert vy < 0


def test_cursor_controller_limits_and_resets_velocity():
    controller = CursorController(
        CursorSettings(dead_zone=0.0, sensitivity=10000.0, max_velocity=500.0, smoothing=0.0)
    )
    controller.calibrate(0.5, 0.5)

    vx, _ = controller.update(1.0, 0.5, 0.008)
    assert vx == 500.0
    assert controller.stop() == (0.0, 0.0)
