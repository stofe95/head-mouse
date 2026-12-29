import pytest

from headmouse.filters import OneEuroFilter


def test_one_euro_smooths_jitter_and_adapts_to_motion():
    adaptive = OneEuroFilter()
    fixed = OneEuroFilter(beta=0.0)
    for filter_ in (adaptive, fixed):
        assert filter_.update(0.5, 0.5, 1.0) == (0.5, 0.5)
        x, y = filter_.update(0.51, 0.49, 1.1)
        assert 0.5 < x < 0.51
        assert 0.49 < y < 0.5
    fast, _ = adaptive.update(1.0, 0.49, 1.2)
    slow, _ = fixed.update(1.0, 0.49, 1.2)
    assert slow < fast < 1.0
    assert adaptive.update(0.0, 0.0, 1.2)[0] == fast
    adaptive.reset()
    assert adaptive.update(0.2, 0.3, 5.0) == pytest.approx((0.2, 0.3))
