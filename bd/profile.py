"""What the app remembers about the user from one run to the next.

Only what the user typed, and the calibration worked out from it: height,
weight, and centimetres per pixel. Nothing from the camera picture, no names, no
history of who walked past.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROFILE_NAME = "body_dots_profile.json"

#: the only keys this file holds
KEYS = ("height_cm", "weight_kg", "cm_per_px", "calibrated_at", "updated_at")


def default_path() -> Path:
    """Next to the exe when frozen, next to the script when run from source."""
    base = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent.parent)
    return base / PROFILE_NAME


def _clean(raw: dict) -> dict:
    out: dict = {}
    for key in KEYS:
        value = raw.get(key)
        if key in ("height_cm", "weight_kg", "cm_per_px"):
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if number <= 0 or number > 10000:
                continue
            out[key] = number
        elif isinstance(value, str) and value:
            out[key] = value[:40]
    return out


def load(path: str | os.PathLike | None = None) -> tuple[dict, Path]:
    """The saved profile, or an empty one. Never raises."""
    target = Path(path) if path else default_path()
    try:
        with open(target, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        if not isinstance(raw, dict):
            return {}, target
        return _clean(raw), target
    except (OSError, json.JSONDecodeError):
        return {}, target


def save(profile: dict, path: str | os.PathLike | None = None) -> Path:
    """Write the profile in one go, so a crash never leaves half a file."""
    target = Path(path) if path else default_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = _clean(profile)
    tmp = target.with_suffix(target.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, target)
    return target
