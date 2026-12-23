import math

import pytest

from screentutor.geometry import MAX_EDGE, MAX_TOKENS, fit_size, to_screen


def test_small_screens_are_not_resized():
    assert fit_size(1920, 1080) == (1920, 1080)


@pytest.mark.parametrize("size", [(3840, 2160), (2560, 1600), (3440, 1440), (2160, 3840)])
def test_large_screens_fit_the_limits_and_keep_their_shape(size):
    w, h = fit_size(*size)
    assert max(w, h) <= MAX_EDGE
    assert math.ceil(w / 28) * math.ceil(h / 28) <= MAX_TOKENS
    assert w / h == pytest.approx(size[0] / size[1], rel=0.01)


def test_box_scales_back_to_the_screen():
    assert to_screen((100, 50, 200, 100), (1000, 500), (2000, 1000)) == (200, 100, 400, 200)


def test_box_is_clamped_to_the_screen():
    assert to_screen((-20, 10, 5000, 60), (1000, 500), (1000, 500)) == (0, 10, 1000, 60)


@pytest.mark.parametrize("box", [(50, 50, 50, 80), (90, 10, 20, 30), (2000, 0, 2100, 40)])
def test_unusable_boxes_are_dropped(box):
    assert to_screen(box, (1000, 500), (1000, 500)) is None
