"""Arabic on screen.

OpenCV's text renderer cannot draw Arabic: the letters come out disconnected
and in the wrong order. So every Arabic label is drawn with Pillow instead,
from a font shipped inside the app.

Two shaping paths, both correct, in order of quality:

1. Pillow built with Raqm (libraqm) shapes the raw Arabic itself through
   HarfBuzz. This is the path used whenever it is available, and it is the one
   the Windows build gets, because Pillow's Windows wheels ship libraqm.
2. Otherwise arabic_reshaper joins the letters into their presentation forms
   and python-bidi puts them in visual order, and Pillow draws that string
   left to right with its basic layout engine.

The bundled font is Noto Naskh Arabic, which contains the presentation forms
that path 2 needs, so the fallback never draws empty boxes.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFont, features

try:  # the fallback path
    import arabic_reshaper
    from bidi.algorithm import get_display
except ImportError:  # pragma: no cover - only when the dependency is missing
    arabic_reshaper = None
    get_display = None

HAVE_RAQM = bool(features.check("raqm"))
HAVE_RESHAPER = arabic_reshaper is not None and get_display is not None

#: how many rendered strings to keep; the HUD only has a handful
CACHE_LIMIT = 128


class ArabicText:
    """Draws Arabic (and mixed Arabic/Latin) text onto an OpenCV BGR frame."""

    def __init__(self, font_path, size: int = 26) -> None:
        self.font_path = str(font_path)
        self.size = int(size)
        self._fonts: dict[int, ImageFont.FreeTypeFont] = {}
        self._cache: dict[tuple, np.ndarray] = {}

    # -- shaping -----------------------------------------------------------
    @property
    def shaping(self) -> str:
        if HAVE_RAQM:
            return "raqm"
        if HAVE_RESHAPER_OK():
            return "reshaper"
        return "none"

    def _font(self, size: int):
        if size not in self._fonts:
            if HAVE_RAQM:
                self._fonts[size] = ImageFont.truetype(self.font_path, size)
            else:
                self._fonts[size] = ImageFont.truetype(
                    self.font_path, size, layout_engine=ImageFont.Layout.BASIC)
        return self._fonts[size]

    def _prepare(self, text: str) -> tuple[str, dict]:
        if HAVE_RAQM:
            return text, {"direction": "rtl", "language": "ar"}
        if HAVE_RESHAPER_OK():
            # base_dir "R" keeps the sentence right to left even when it starts
            # with a Latin word such as "Esc"
            try:
                return get_display(arabic_reshaper.reshape(text), base_dir="R"), {}
            except TypeError:  # older python-bidi
                return get_display(arabic_reshaper.reshape(text)), {}
        return text, {}

    # -- drawing -----------------------------------------------------------
    def render(self, text: str, color: tuple[int, int, int], size: int | None = None):
        """A cached RGBA patch for one string, in OpenCV BGR colour order."""
        size = int(size or self.size)
        key = (text, size, tuple(color))
        patch = self._cache.get(key)
        if patch is not None:
            return patch

        font = self._font(size)
        prepared, kwargs = self._prepare(text)
        left, top, right, bottom = font.getbbox(prepared, **kwargs)
        width = max(1, right - left)
        height = max(1, bottom - top)
        image = Image.new("RGBA", (width + 4, height + 4), (0, 0, 0, 0))
        drawer = ImageDraw.Draw(image)
        rgb = (color[2], color[1], color[0], 255)
        drawer.text((2 - left, 2 - top), prepared, font=font, fill=rgb, **kwargs)
        patch = np.array(image)

        if len(self._cache) >= CACHE_LIMIT:
            self._cache.clear()
        self._cache[key] = patch
        return patch

    def measure(self, text: str, size: int | None = None) -> tuple[int, int]:
        patch = self.render(text, (255, 255, 255), size)
        return int(patch.shape[1]), int(patch.shape[0])

    def draw(self, frame, text: str, xy: tuple[int, int], color=(238, 242, 246),
             anchor: str = "lt", size: int | None = None) -> tuple[int, int, int, int]:
        """Blend one string onto a BGR frame.

        anchor is two letters: horizontal l/c/r then vertical t/c/b, so "ct"
        centres on x and starts at the top, "rc" ends at x on the middle line.
        """
        if len(anchor) != 2 or anchor[0] not in "lcr" or anchor[1] not in "tcb":
            raise ValueError(f"bad anchor {anchor!r}: use l/c/r then t/c/b")
        patch = self.render(text, tuple(color), size)
        height, width = patch.shape[:2]
        x, y = int(xy[0]), int(xy[1])
        if anchor[0] == "c":
            x -= width // 2
        elif anchor[0] == "r":
            x -= width
        if anchor[1] == "c":
            y -= height // 2
        elif anchor[1] == "b":
            y -= height

        frame_h, frame_w = frame.shape[:2]
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(frame_w, x + width), min(frame_h, y + height)
        if x1 <= x0 or y1 <= y0:
            return (x0, y0, x1, y1)

        piece = patch[y0 - y:y1 - y, x0 - x:x1 - x]
        alpha = piece[:, :, 3:4].astype(np.float32) / 255.0
        source = piece[:, :, :3][:, :, ::-1].astype(np.float32)
        region = frame[y0:y1, x0:x1].astype(np.float32)
        frame[y0:y1, x0:x1] = np.clip(region * (1.0 - alpha) + source * alpha,
                                      0, 255).astype(np.uint8)
        return (x0, y0, x1, y1)


def HAVE_RESHAPER_OK() -> bool:
    return HAVE_RESHAPER
