"""Settings for Body Dots.

There is nothing the user has to edit. Every value below is a sensible default
chosen for a normal laptop camera in a normal room.

An advanced user can still drop a file called ``body_dots_config.json`` next to
the app and override any single key; the app only reads it when it is already
there and never creates it, so a fresh download has no settings file at all.
Unknown keys in that file are kept, so a hand-edited file never loses anything.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

CONFIG_NAME = "body_dots_config.json"

DEFAULTS: dict = {
    # --- camera -----------------------------------------------------------
    "camera_index": 0,
    # 1280x720 keeps a person who stands far from the laptop or half out of
    # frame large enough for the detector. Cameras that cannot do it fall back
    # to whatever they support; the app logs the size it really got.
    "camera_width": 1280,
    "camera_height": 720,
    "mirror": True,

    # --- model ------------------------------------------------------------
    # "full" reads small, distant and partly hidden bodies better than "lite".
    "model": "pose_landmarker_full.task",
    "max_persons": 3,

    # --- detection confidence (a range, not one tight threshold) -----------
    # Tried in order on the same frame. The first pass is the normal one; the
    # lower passes only run when the normal pass finds nobody, so a person far
    # away or half hidden behind furniture still gets picked up.
    "detection_confidences": [0.5, 0.3, 0.2],
    "presence_confidence": 0.5,
    "tracking_confidence": 0.5,

    # --- edge and distance scan -------------------------------------------
    # When nobody is found, look again at zoomed strips: the left and right
    # edges (someone walking past the wall, half out of the picture) and the
    # centre (someone standing far from the camera).
    "edge_scan": True,
    "edge_scan_min_visible": 2,  # a cropped body needs fewer points to count
    "edge_scan_strips": [[0.0, 0.0, 0.55, 1.0], [0.45, 0.0, 1.0, 1.0],
                         [0.25, 0.0, 0.75, 1.0]],
    # The far passes: tight crops of the lower middle of the frame, where a
    # person standing across the room appears. Cropping raises that body's
    # share of the picture, which is what the model needs. Enlarging the pixels
    # instead only blurred them, so that was measured and dropped.
    "far_scan": True,
    "far_scan_boxes": [[0.33, 0.2, 0.67, 1.0], [0.0, 0.2, 0.5, 1.0], [0.5, 0.2, 1.0, 1.0]],

    # --- measurements -----------------------------------------------------
    # How long the side-view countdown runs before the reading is taken. Three
    # seconds is enough to turn sideways; the tests set it to 0.
    "side_countdown_seconds": 3.0,

    # --- speed on a weak machine -----------------------------------------
    # How many widening scans may run in one frame when nobody was found.
    # 0 means all of them: finding the person matters more than the frame that
    # pays for it, and detect_budget_ms below keeps the picture smooth by
    # skipping whole detection frames instead.
    "max_fallbacks_per_frame": 0,
    # If a frame takes longer than this, detection runs on every Nth frame and
    # the window keeps drawing in between, so the picture stays smooth.
    "detect_budget_ms": 55.0,

    # --- a camera that cannot see ----------------------------------------
    # A closed lid covers the built-in camera: the frames go black, and the
    # window says so instead of pretending to watch an empty room.
    "camera_blocked_mean": 12.0,
    "camera_blocked_frames": 15,

    # --- keeping a walking person on screen ------------------------------
    # A body that drops out for a frame or two keeps its last skeleton, drawn
    # dimmer, so a person walking past does not flicker.
    "hold_frames": 5,
    "hold_alpha": 0.45,
    "exit_frames": 6,            # frames without anyone before "nobody" shows
    "match_distance": 0.28,      # hip-centre distance that counts as the same person

    # --- what counts as a person -----------------------------------------
    # Shoulders, hips, knees, ankles and the nose: enough of a body to be sure.
    "core_landmarks": [0, 5, 6, 11, 12, 23, 24, 25, 26, 27, 28],
    "core_min_visible": 4,       # visible core points to call it a person
    "visibility_min": 0.30,      # below this a joint is not drawn
    "visibility_strong": 0.65,   # at or above this it is drawn at full strength

    # --- interface --------------------------------------------------------
    "hud": True,
    "show_fps": True,
    "show_debug": False,         # camera size and which pass found the body (English, for me)
    "font_size": 26,
    "title_font_size": 30,
    "window_name": "Body Dots",
    "hotkeys": {"quit": "esc", "quit_alt": "q", "hud": "h"},

    # --- security mode (t key) -------------------------------------------
    # Off until the mode is switched on. The token can also come from
    # BODYDOTS_TELEGRAM_TOKEN and the chat id from BODYDOTS_TELEGRAM_CHAT, so
    # it never has to be written into this file.
    "security": {
        "clips_dir": "clips",
        "prebuffer_seconds": 5.0,
        "post_seconds": 3.0,
        "max_clip_seconds": 180.0,
        "retention_days": 7,
        "port": 8765,
        "camera_name": "كاميرا اللابتوب",
        "telegram_token": "",
        "telegram_chat_id": "",
        "alert_repeat_seconds": 600.0,
        # The presence sensor posts JSON to the same port as the phone page,
        # on this path. Off until a sensor actually exists.
        "sensor_enabled": False,
        "sensor_path": "/sensor",
        "sensor_stale_seconds": 180.0,
    },
}

#: values a hand-edited file must never break
_MINIMUMS = {"hold_frames": 0, "exit_frames": 1, "max_persons": 1,
             "font_size": 10, "title_font_size": 10, "edge_scan_min_visible": 1,
             "camera_blocked_frames": 1,
             "core_min_visible": 1}


def merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _sanitise(settings: dict) -> list[str]:
    notes: list[str] = []
    for key, low in _MINIMUMS.items():
        value = settings.get(key)
        if not isinstance(value, int) or value < low:
            notes.append(f"{key} must be a whole number >= {low}; using the default.")
            settings[key] = DEFAULTS[key]
    levels = settings.get("detection_confidences")
    if (not isinstance(levels, list) or not levels
            or not all(isinstance(v, (int, float)) and 0.0 < v < 1.0 for v in levels)):
        notes.append("detection_confidences must be a list of numbers between 0 and 1; "
                     "using the default.")
        settings["detection_confidences"] = list(DEFAULTS["detection_confidences"])
    return notes


def default_path() -> Path:
    """Only a place to look, never a file the app writes."""
    return Path(__file__).resolve().parent.parent / CONFIG_NAME


def load(path: str | os.PathLike | None = None) -> tuple[dict, Path | None, list[str]]:
    """Return (settings, path used or None, notes).

    With no file present the defaults are returned untouched, and no file is
    created: this app is meant to run the moment it is unzipped.
    """
    notes: list[str] = []
    target = Path(path) if path else default_path()
    if not target.exists():
        if path:  # the user asked for this exact file, so say it is missing
            notes.append(f"No settings file at {target}; using the built-in defaults.")
        return copy.deepcopy(DEFAULTS), None, notes

    try:
        with open(target, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        if not isinstance(raw, dict):
            notes.append(f"{target} does not contain a JSON object; using defaults.")
            raw = {}
    except (OSError, json.JSONDecodeError) as exc:
        notes.append(f"Could not read {target} ({exc}); using defaults.")
        raw = {}

    settings = merge(DEFAULTS, raw)
    notes.extend(_sanitise(settings))
    return settings, target, notes


def save(settings: dict, path: str | os.PathLike) -> Path:
    """Write a settings file. Only used by tools and tests, never by the app."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(settings, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, target)
    return target
