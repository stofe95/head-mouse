import pytest

from headmouse.input import MouseControlWorker


@pytest.mark.parametrize("gain", [0.0, -1.0, float("inf"), float("nan"), 1e308])
def test_cursor_gain_rejects_invalid_values(gain):
    worker = MouseControlWorker()
    with pytest.raises(ValueError, match="positive and produce a finite sensitivity"):
        worker.set_gain(gain)
