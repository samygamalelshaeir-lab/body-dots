"""Arabic has to come out right: letters joined, and words in the right order.

Both shaping paths are checked - Pillow's own Raqm layout, and the
arabic_reshaper + python-bidi fallback - because the fallback is what runs on a
Pillow built without Raqm.
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bd import text as text_module  # noqa: E402
from bd.assets import asset_path  # noqa: E402

FONT = asset_path("NotoNaskhArabic-Regular.ttf")


def _where_is_the_latin_run(line: np.ndarray, marker: str, text) -> float:
    """0 = marker on the left of the line, 1 = on the right."""
    reference = text.render(marker, (255, 255, 255))[:, :, 3]
    line_ink = line[:, :, 3]
    result = cv2.matchTemplate(line_ink, reference, cv2.TM_CCOEFF_NORMED)
    _, best, _, location = cv2.minMaxLoc(result)
    assert best > 0.9, f"could not find {marker!r} in the line (score {best:.2f})"
    return (location[0] + reference.shape[1] / 2) / line.shape[1]


def _check_rtl(text):
    # a Latin word first in the string must land on the right, because the
    # sentence reads right to left
    line = text.render("AB واحد", (255, 255, 255))
    position = _where_is_the_latin_run(line, "AB", text)
    assert position > 0.5, f"the first word ended up on the left (x={position:.2f})"

    # a number after Arabic text belongs to its left
    line = text.render("الأشخاص: 3", (255, 255, 255))
    position = _where_is_the_latin_run(line, "3", text)
    assert position < 0.5, f"the number ended up on the right (x={position:.2f})"


def test_arabic_reads_right_to_left_with_pillow_layout():
    _check_rtl(text_module.ArabicText(FONT, 30))


def test_arabic_reads_right_to_left_with_the_reshaper_fallback():
    if not text_module.HAVE_RESHAPER:
        return
    had_raqm = text_module.HAVE_RAQM
    text_module.HAVE_RAQM = False
    try:
        text = text_module.ArabicText(FONT, 30)
        assert text.shaping == "reshaper"
        _check_rtl(text)
    finally:
        text_module.HAVE_RAQM = had_raqm


def test_letters_are_joined_not_boxes():
    text = text_module.ArabicText(FONT, 34)
    patch = text.render("شخص", (255, 255, 255))
    ink = (patch[:, :, 3] > 40).sum()
    assert ink > 60, "the Arabic word drew almost nothing, so the font is not shaping it"
    height, width = patch.shape[:2]
    assert width > height, f"the word came out taller than wide ({width}x{height}), likely boxes"


def test_cache_returns_the_same_patch():
    text = text_module.ArabicText(FONT, 26)
    first = text.render("مرحبا", (200, 210, 220))
    second = text.render("مرحبا", (200, 210, 220))
    assert first is second, "the same string should be shaped once, then reused"


def test_draw_puts_ink_on_the_frame_and_never_leaves_it():
    text = text_module.ArabicText(FONT, 26)
    frame = np.zeros((120, 300, 3), dtype=np.uint8)
    box = text.draw(frame, "فيه شخص في الكادر", (5, 40), (255, 255, 255))
    assert frame.sum() > 0, "nothing was drawn"
    assert box[0] >= 0 and box[1] >= 0 and box[2] <= 300 and box[3] <= 120
    text.draw(frame, "فيه شخص في الكادر", (-50, -30), (255, 255, 255))
    text.draw(frame, "فيه شخص في الكادر", (290, 110), (255, 255, 255))
