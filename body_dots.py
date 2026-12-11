#!/usr/bin/env python3
"""Body Dots 2.0 - the whole body, drawn as dots and bones.

Open it and it works: the camera starts, every person in front of the laptop
is found with MediaPipe's pose model, and each one is drawn on a dark canvas as
joints joined by bones. Nothing from the camera picture itself is shown.

It is built for the awkward cases:

* someone standing far from the laptop, small in the picture;
* someone walking past close to a wall, half out of the frame;
* someone partly hidden behind a sofa, a table or a wall edge;
* more than one person at a time, up to three.

The window says in Arabic whether a person is in frame, how many, and keeps a
skeleton on screen for a moment when the model loses it, so a walking person
does not flicker.

Keys: Esc quits (from any window, when the global shortcut is available), q
also quits, h hides the on-screen text. There is nothing to set up.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import threading
import time
import traceback
from pathlib import Path

from bd import __version__
from bd import config as config_module
from bd import i18n
from bd.assets import asset_path
from bd.pose import PoseDetector
from bd.render import FONT_NAME, Renderer
from bd.text import ArabicText
from bd.tracking import PresenceTracker

LOG_NAME = "body_dots.log"
ESC = 27


# -- logging that survives a windowed build --------------------------------
def log_path() -> Path:
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    return base / LOG_NAME


def log_line(text: str) -> None:
    """Append to body_dots.log, so a user can send it back when something fails."""
    try:
        with open(log_path(), "a", encoding="utf-8") as handle:
            handle.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
    except OSError:
        pass


def say(text: str) -> None:
    """Print when there is a console, always log. The exe is built without a console."""
    log_line(text)
    stream = sys.stdout
    if stream is not None:
        try:
            print(text, flush=True)
        except (OSError, ValueError):
            pass


# -- pieces the tests replace ---------------------------------------------
def build_detector(settings: dict) -> PoseDetector:
    return PoseDetector(asset_path(settings["model"]), settings)


def build_renderer(settings: dict) -> Renderer:
    font = asset_path(FONT_NAME)
    if not font.exists():
        raise FileNotFoundError(str(font))
    return Renderer(settings, ArabicText(font, int(settings["font_size"])))


# -- staying awake --------------------------------------------------------
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def keep_awake(enable: bool = True) -> bool:
    """Ask Windows not to sleep while the app is watching.

    Only the system is held awake, not the display, so the screen can still go
    dark or be locked and the camera keeps running. On anything but Windows
    this does nothing and returns False.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if enable else 0)
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(flags))
    except Exception:
        return False


def next_detect_interval(median_ms: float, current: int, budget_ms: float) -> int:
    """Frames to wait between detections, so the window keeps drawing smoothly."""
    current = max(1, int(current))
    if median_ms <= budget_ms * 0.7:
        return 1
    if median_ms > budget_ms * 2.0:
        return 3
    return max(2, current)


def search_width(median_ms: float, budget_ms: float) -> int:
    """How many widening scans a frame may run, given what the machine can afford.

    0 means all of them: the best chance of finding someone far away. When the
    machine is slow, the search narrows so the picture keeps moving instead of
    freezing on every frame.
    """
    if median_ms <= budget_ms * 0.8:
        return 0
    if median_ms <= budget_ms * 1.6:
        return 2
    return 1


def frame_is_dark(frame, mean_threshold: float = 12.0) -> bool:
    """A covered camera sends a black frame; a dim room still has some signal."""
    try:
        return float(frame.mean()) <= float(mean_threshold)
    except Exception:
        return False


def install_quit_hotkey(callback) -> bool:
    """Esc must stop the app even when another window has focus."""
    try:
        import keyboard  # optional: a global keyboard hook

        keyboard.add_hotkey("esc", callback)
        return True
    except Exception:
        return False


# -- camera ---------------------------------------------------------------
def open_camera(cv2, settings: dict):
    index = int(settings.get("camera_index", 0))
    capture = cv2.VideoCapture(index)
    if not capture.isOpened():
        return None, index
    try:
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, int(settings["camera_width"]))
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, int(settings["camera_height"]))
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    except Exception:
        pass
    return capture, index


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="See every person in front of the camera as dots and bones.")
    parser.add_argument("--config", help="path to an optional settings JSON file")
    parser.add_argument("--camera", type=int, help="camera index (overrides the settings)")
    parser.add_argument("--no-hud", action="store_true", help="start with the text hidden")
    parser.add_argument("--self-test", action="store_true",
                        help="check the model and the font load, then exit (used by the build)")
    parser.add_argument("--image", help="with --self-test: run the detector on a picture")
    parser.add_argument("--out", help="with --self-test: write the drawn frame to this PNG")
    parser.add_argument("--report", help="with --self-test: write a JSON report here")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    return parser.parse_args(argv)


def _blank_frame(width: int = 1280, height: int = 720):
    import numpy as np

    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:, :] = (28, 30, 36)
    return frame


def _read_image(path: str):
    """Load a picture the way a camera would deliver it: BGR, right way up."""
    import cv2
    from PIL import Image, ImageOps

    image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    array = cv2.cvtColor(__import__("numpy").array(image), cv2.COLOR_RGB2BGR)
    return array


def self_test(settings: dict, image: str | None = None, out: str | None = None,
              report: str | None = None) -> int:
    """Prove the frozen build can load the model, shape Arabic and draw a frame."""
    details: dict = {"version": __version__}
    try:
        renderer = build_renderer(settings)
        details["font"] = str(asset_path(FONT_NAME))
        details["arabic"] = renderer.text.shaping

        frame = _read_image(image) if image else _blank_frame()
        height, width = frame.shape[:2]
        details["frame"] = [int(width), int(height)]

        detector = build_detector(settings)
        try:
            import cv2

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            persons = detector.detect(rgb, 1)
            tracker = PresenceTracker(settings)
            state = tracker.update(persons, 1)
            canvas = renderer.draw(state, (width, height), 0.0, (width, height), detector.last_pass)
            details["persons"] = len(persons)
            details["pass"] = detector.last_pass
            if out:
                cv2.imwrite(out, canvas)
                details["out"] = str(out)
        finally:
            detector.close()

        details["ok"] = True
        code = 0
    except Exception as exc:  # a broken build must say why, not crash silently
        details["ok"] = False
        details["error"] = f"{type(exc).__name__}: {exc}"
        details["traceback"] = traceback.format_exc()
        code = 1

    text = json.dumps(details, ensure_ascii=False, indent=2)
    say(text)
    if report:
        try:
            Path(report).write_text(text + "\n", encoding="utf-8")
        except OSError as exc:
            say(f"could not write the report: {exc}")
    return code


def run_camera(settings: dict, detector, renderer, tracker, capture, cv2,
               stop_event: threading.Event | None = None) -> int:
    """The frame loop. Everything it needs is passed in, so tests can drive it."""
    window = str(settings.get("window_name", "Body Dots"))
    hotkeys = settings.get("hotkeys", {})
    hud_visible = bool(settings.get("hud", True))
    renderer.hud = hud_visible

    budget_ms = float(settings.get("detect_budget_ms", 55.0))
    blocked_mean = float(settings.get("camera_blocked_mean", 12.0))
    blocked_frames = int(settings.get("camera_blocked_frames", 15))

    frame_index = 0
    fps = 0.0
    last_time = time.time()
    running = True
    detect_interval = 1
    detect_times: list[float] = []
    dark_streak = 0
    blocked = False
    state = None

    while running:
        ok, frame = capture.read()
        if not ok:
            say(i18n.bilingual("camera_busy"))
            break

        if settings.get("mirror", True):
            frame = cv2.flip(frame, 1)
        height, width = frame.shape[:2]
        frame_index += 1

        # A lid closed over the built-in camera sends black frames. Say so
        # rather than showing an empty room as if the camera were watching.
        if frame_is_dark(frame, blocked_mean):
            dark_streak += 1
        else:
            dark_streak = 0
            if blocked:
                blocked = False
                say(i18n.bilingual("camera_back"))
        if not blocked and dark_streak >= blocked_frames:
            blocked = True
            say(i18n.bilingual("camera_blocked"))

        if blocked:
            state = tracker.update([], frame_index)
        elif state is None or frame_index % detect_interval == 0:
            started = time.perf_counter()
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            persons = detector.detect(rgb, frame_index)
            state = tracker.update(persons, frame_index)
            took_ms = (time.perf_counter() - started) * 1000.0
            detect_times.append(took_ms)
            if len(detect_times) > 12:
                detect_times.pop(0)
            median_ms = statistics.median(detect_times)
            detect_interval = next_detect_interval(median_ms, detect_interval, budget_ms)
            if hasattr(detector, "_max_fallbacks"):
                detector._max_fallbacks = search_width(median_ms, budget_ms)
        if state is None:                      # first frame, before any detection
            state = tracker.update([], frame_index)
        state.camera_blocked = blocked

        now = time.time()
        elapsed = max(1e-6, now - last_time)
        last_time = now
        fps = (1.0 / elapsed) if fps == 0.0 else (fps * 0.9 + (1.0 / elapsed) * 0.1)

        canvas = renderer.draw(state, (width, height), fps, (width, height), detector.last_pass)
        cv2.imshow(window, canvas)

        key = cv2.waitKey(1) & 0xFF
        if key == ESC or key == ord(str(hotkeys.get("quit_alt", "q"))):
            running = False
        elif key == ord(str(hotkeys.get("hud", "h"))):
            hud_visible = not hud_visible
            renderer.hud = hud_visible

        if stop_event is not None and stop_event.is_set():
            running = False

        try:
            if cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                running = False
        except cv2.error:
            running = False

    return 0


def main(argv=None) -> int:
    args = parse_args(argv)

    if args.version:
        say(f"Body Dots {__version__}")
        return 0

    settings, config_path, notes = config_module.load(args.config)
    if args.camera is not None:
        settings["camera_index"] = args.camera
    if args.no_hud:
        settings["hud"] = False
    for note in notes:
        say(note)

    if args.self_test:
        return self_test(settings, args.image, args.out, args.report)

    try:
        import cv2
    except ImportError as exc:
        say(i18n.bilingual("missing_dependency", module=exc.name))
        return 2

    try:
        renderer = build_renderer(settings)
    except (ImportError, FileNotFoundError) as exc:
        say(i18n.bilingual("missing_font", path=getattr(exc, "filename", exc)))
        return 2

    try:
        detector = build_detector(settings)
    except ImportError as exc:
        say(i18n.bilingual("missing_dependency", module=exc.name))
        return 2
    except FileNotFoundError as exc:
        say(i18n.bilingual("missing_model", path=exc))
        return 2

    tracker = PresenceTracker(settings)
    capture, index = open_camera(cv2, settings)
    if capture is None:
        message = i18n.bilingual("camera_error", index=index)
        say(message)
        return 1

    stop_event = threading.Event()
    global_hotkey = install_quit_hotkey(stop_event.set)
    if not global_hotkey:
        say(i18n.bilingual("hotkey_fallback"))

    say(i18n.bilingual("started"))
    if keep_awake(True):
        say(i18n.bilingual("keep_awake"))
    if config_path:
        say(f"settings: {config_path}")
    code = 0
    try:
        code = run_camera(settings, detector, renderer, tracker, capture, cv2, stop_event)
    except KeyboardInterrupt:
        code = 0
    except Exception:
        details = traceback.format_exc()
        say(details)
        code = 1
    finally:
        keep_awake(False)
        try:
            capture.release()
        except Exception:
            pass
        detector.close()
        try:
            cv2.destroyAllWindows()
        except Exception:
            pass
        say(i18n.bilingual("quit"))
    return code


if __name__ == "__main__":
    sys.exit(main())
