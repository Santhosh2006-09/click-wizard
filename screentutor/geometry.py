"""Converts between screen pixels and the smaller image the model sees."""

import math

MAX_EDGE = 2576
MAX_TOKENS = 4784
PATCH = 28


def fit_size(width: int, height: int) -> tuple[int, int]:
    """Largest size with the same shape that the model accepts without resizing.

    Sending exactly this size keeps the model's coordinates aligned with ours.
    """

    def fits(w: int, h: int) -> bool:
        cols, rows = math.ceil(w / PATCH), math.ceil(h / PATCH)
        return max(cols, rows) * PATCH <= MAX_EDGE and cols * rows <= MAX_TOKENS

    if fits(width, height):
        return width, height
    if height > width:
        h, w = fit_size(height, width)
        return w, h
    aspect = width / height
    low, high = 1, width
    while low + 1 < high:
        middle = (low + high) // 2
        if fits(middle, max(round(middle / aspect), 1)):
            low = middle
        else:
            high = middle
    return low, max(round(low / aspect), 1)


def to_screen(box, image_size, screen_size):
    """Map a box from image pixels to screen pixels, or None if it is unusable."""
    image_w, image_h = image_size
    screen_w, screen_h = screen_size
    x1, x2 = (min(max(v, 0), image_w) for v in (box[0], box[2]))
    y1, y2 = (min(max(v, 0), image_h) for v in (box[1], box[3]))
    if x2 <= x1 or y2 <= y1:
        return None
    return (
        round(x1 * screen_w / image_w),
        round(y1 * screen_h / image_h),
        round(x2 * screen_w / image_w),
        round(y2 * screen_h / image_h),
    )
