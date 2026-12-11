"""Where the bundled font and model live.

From the source checkout they sit in ./assets. In the PyInstaller one-file exe
they are unpacked to sys._MEIPASS. Both are found the same way, so the app
never cares which one it is running from.
"""

from __future__ import annotations

import sys
from pathlib import Path

ASSET_DIR_NAME = "assets"


def base_dir() -> Path:
    """The folder the app reads its files from."""
    if getattr(sys, "frozen", False):  # PyInstaller one-file build
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def asset_path(name: str) -> Path:
    """Path of one bundled file, preferring the copy that actually exists."""
    source = Path(__file__).resolve().parent.parent / ASSET_DIR_NAME / name
    frozen = base_dir() / ASSET_DIR_NAME / name
    for candidate in (frozen, source):
        if candidate.exists():
            return candidate
    return frozen
