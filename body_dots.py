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
import os
import statistics
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from bd import __version__
from bd import config as config_module
from bd import i18n
from bd import measure as measure_module
from bd import profile as profile_module
from bd.assets import asset_path
from bd.pose import PoseDetector
from bd.render import FONT_NAME, Renderer
from bd.security import SecurityMode
from bd.text import ArabicText
from bd.tracking import PresenceTracker

LOG_NAME = "body_dots.log"
ESC = 27
ENTER = (13, 10)

#: digits typed on an Arabic keyboard arrive as Arabic-Indic or Persian numerals
DIGITS = {}
DIGITS.update({0x0660 + i: str(i) for i in range(10)})
DIGITS.update({0x06F0 + i: str(i) for i in range(10)})


def typed_char(key: int) -> str:
    """One typed character, in ASCII, whatever keyboard layout sent it."""
    if key in DIGITS:
        return DIGITS[key]
    if 48 <= key <= 57:
        return chr(key)
    if key in (ord("."), ord(",")):
        return "."
    return ""


def app_dir() -> Path:
    """Where the app lives: the exe's folder when frozen, else the repo."""
    return (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent)


def open_file(path: Path) -> bool:
    """Open the report the way the user's system opens files."""
    try:
        if sys.platform == "win32":
            os.startfile(str(path))          # noqa: S606  (the user asked for it)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return True
    except Exception:
        return False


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


def show_message(cv2, text: str, settings: dict, wait_ms: int = 0) -> None:
    """Put an Arabic message on a real window.

    The exe is built without a console, so a printed error would be invisible:
    the user would see nothing at all and think the app is broken. From source
    there is a console and a log, so this only opens a window in the built app.
    """
    if not getattr(sys, "frozen", False):
        return
    try:
        renderer = build_renderer(settings)
        canvas = renderer.message_frame(text)
        cv2.imshow(str(settings.get("window_name", "Body Dots")), canvas)
        cv2.waitKey(wait_ms)
    except Exception:
        log_line(f"could not show a message window: {text}")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="See every person in front of the camera as dots and bones.")
    parser.add_argument("--config", help="path to an optional settings JSON file")
    parser.add_argument("--profile", help="where height, weight and calibration are kept")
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

        # the PDF report is the newest thing in the build and it pulls
        # ReportLab inside the exe, so the frozen self-test proves it can write
        # one instead of waiting for a user to press m on Windows
        import tempfile

        from bd import measure as measure_module
        from bd import report as report_module

        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "selftest.pdf"
            report_module.build_report(measure_module.Measurement(), target, {})
            details["pdf_bytes"] = target.stat().st_size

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
               stop_event: threading.Event | None = None,
               profile: dict | None = None,
               profile_path: str | os.PathLike | None = None,
               security: SecurityMode | None = None) -> int:
    """The frame loop. Everything it needs is passed in, so tests can drive it."""
    window = str(settings.get("window_name", "Body Dots"))
    hotkeys = settings.get("hotkeys", {})
    hud_visible = bool(settings.get("hud", True))
    renderer.hud = hud_visible

    budget_ms = float(settings.get("detect_budget_ms", 55.0))
    blocked_mean = float(settings.get("camera_blocked_mean", 12.0))
    blocked_frames = int(settings.get("camera_blocked_frames", 15))

    profile = dict(profile or {})
    profile_path = Path(profile_path) if profile_path else profile_module.default_path()

    frame_index = 0
    fps = 0.0
    last_time = time.time()
    running = True
    detect_interval = 1
    detect_times: list[float] = []
    dark_streak = 0
    blocked = False
    state = None
    persons_now: list = []
    last_frame_at = 0.0
    input_mode = ""
    typed = ""
    picture_mode = False        # the camera picture under the skeleton, on demand
    renderer.show_angles = True
    notice_text = ""
    notice_until = 0.0
    measurement = None
    report_path: Path | None = None
    side_metrics: list = []
    side_countdown = 0.0

    if not profile.get("height_cm"):
        pass  # the first-run sentence is put on screen just below

    def tell(text: str, seconds: float = 5.0) -> None:
        nonlocal notice_text, notice_until
        notice_text, notice_until = text, time.time() + seconds
        renderer.notice = text
        say(text)

    def remember() -> None:
        try:
            profile_module.save(profile, profile_path)
        except OSError as exc:
            tell(f"مقدرتش أحفظ الإعدادات: {exc}", 8)

    # a report from an earlier run can still be opened with o
    try:
        from bd import report as _report
        folder = Path(settings.get("report_dir") or app_dir())
        earlier = sorted(folder.glob("body_dots_report_*.pdf"))
        if earlier:
            report_path = earlier[-1]
            renderer.report_ready = True
    except OSError:
        pass

    if not profile.get("height_cm"):
        tell(i18n.msg("ar", "first_run"), 14)

    def do_measure(frame, width: int, height: int) -> None:
        nonlocal measurement, report_path, side_metrics
        if not persons_now:
            tell("مفيش حد في الكادر. قف قدام الكاميرا وخلي جسمك كله باين.", 6)
            return
        ok, reason = measure_module.can_measure(persons_now[0])
        if not ok:
            tell(reason, 7)
            return
        try:
            from bd import report as report_module
        except ImportError:
            tell("ناقص مكتبة reportlab. شغّل: pip install -r requirements.txt", 8)
            return
        person_for_measure = persons_now[0]
        mask = None
        if hasattr(detector, "measure_frame"):
            try:
                found, mask = detector.measure_frame(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                if found:
                    person_for_measure = found[0]
            except Exception:
                log_line(traceback.format_exc())
                mask = None
        result = measure_module.measure(person_for_measure, (width, height), profile, mask=mask)
        # a side reading taken before this press belongs in this report
        measure_module.merge_side(result, side_metrics)
        folder = settings.get("report_dir") or app_dir()
        path = report_module.report_name(folder)
        try:
            report_module.build_report(result, path, profile)
        except Exception as exc:                      # a report must never crash the app
            tell(f"مقدرتش أكتب التقرير: {exc}", 8)
            log_line(traceback.format_exc())
            return
        measurement = result
        report_path = path
        renderer.report_ready = True
        tell(f"التقرير اتحفظ: {path.name} — دوس o تفتحه", 9)

    def do_side(frame, width: int, height: int) -> None:
        """The side-view reading: head-forward posture, one number."""
        nonlocal measurement, side_countdown, side_metrics
        if not persons_now:
            tell("مفيش حد في الكادر. قف بجنبك للكاميرا وجرب تاني.", 6)
            return
        # a side shot is often framed to the chest, so the full-body check the
        # front measurement needs would refuse a perfectly good side reading.
        # What the reading needs is the ear and the shoulder, and the angle
        # comes back empty when either is missing.
        person_for_measure = persons_now[0]
        if hasattr(detector, "measure_frame"):
            try:
                found, _mask = detector.measure_frame(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                if found:
                    person_for_measure = found[0]
            except Exception:
                log_line(traceback.format_exc())
        result = measure_module.measure_side(person_for_measure, (width, height))
        angle = result.get("cva")
        if angle is None or angle.value is None:
            tell(result.notes[0] if result.notes else "مقدرتش أقيس من الجنب. جرب تاني.", 7)
            return
        side_metrics = [metric for metric in result.metrics if metric.key == "cva"]
        measurement = result
        tell(f"زاوية الراس والرقبة: {angle.value:.0f} درجة — {angle.status_ar()}", 8)

    def finish_typing() -> None:
        nonlocal input_mode, typed
        mode, value = input_mode, typed
        input_mode, typed = "", ""
        try:
            number = float(value)
        except ValueError:
            tell("مقدرتش أقرا الرقم. اكتب أرقام بس، وبعدين Enter.", 6)
            return
        if mode == "height":
            if not (90 <= number <= 250):
                tell("الطول لازم يكون بين 90 و 250 سم.", 6)
                return
            if not persons_now:
                tell("قف قدام الكاميرا وخلي جسمك كله باين، وبعدين اكتب طولك.", 7)
                return
            ok, reason = measure_module.can_measure(persons_now[0])
            if not ok:
                tell(reason, 7)
                return
            profile["height_cm"] = number
            profile["cm_per_px"] = measure_module.calibrate(persons_now[0], HEIGHT_FALLBACK[0], number)
            profile["calibrated_at"] = time.strftime("%Y-%m-%d %H:%M")
            remember()
            tell(f"تمت المعايرة على طول {number:.0f} سم. أي حد تاني هيتقاس بالنسبة لك.", 7)
        elif mode == "weight":
            if not (25 <= number <= 300):
                tell("الوزن لازم يكون بين 25 و 300 كجم.", 6)
                return
            profile["weight_kg"] = number
            profile["updated_at"] = time.strftime("%Y-%m-%d %H:%M")
            remember()
            tell(f"تم حفظ الوزن: {number:.0f} كجم.", 5)

    HEIGHT_FALLBACK = [720]          # the frame height, refreshed below

    while running:
        ok, frame = capture.read()
        if not ok:
            if security is not None and security.active:
                # In security mode a camera that drops is not the end: say so,
                # try to get it back, and keep the window (and the page) alive.
                security.note_camera(False)
                say("security: camera lost, trying to reopen")
                recovered = None
                for _ in range(5):
                    time.sleep(1.0)
                    candidate, _index = open_camera(cv2, settings)
                    if candidate is not None:
                        recovered = candidate
                        break
                if recovered is None:
                    say("security: camera did not come back")
                    show_message(cv2, "الكاميرا فصلت ومقدرتش أرجعها. اقفل البرنامج وشغّله تاني.",
                                 settings, 4000)
                    break
                try:
                    capture.release()
                except Exception:
                    pass
                capture = recovered
                security.note_camera(True)
                say("security: camera back")
                continue
            say(i18n.bilingual("camera_busy"))
            show_message(cv2, i18n.msg("ar", "camera_busy"), settings, 3000)
            break

        if settings.get("mirror", True):
            frame = cv2.flip(frame, 1)
        height, width = frame.shape[:2]
        HEIGHT_FALLBACK[0] = height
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
            persons_now = []
        elif state is None or frame_index % detect_interval == 0:
            started = time.perf_counter()
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            persons_now = detector.detect(rgb, frame_index)
            state = tracker.update(persons_now, frame_index)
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
        if security is not None and security.active:
            if last_frame_at and now - last_frame_at > 20.0:
                gap = int(now - last_frame_at)
                tell(f"المراقبة اتوقفت {gap} ثانية (الجهاز نام أو الكاميرا فصلت).", 10)
            last_frame_at = now
            # Security mode watches every frame, not only the frames the pose
            # model ran on, so a clip never drops the seconds in between.
            security.note_camera(not blocked)
            security.on_frame(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB),
                              bool(persons_now) and not blocked, now)
        elapsed = max(1e-6, now - last_time)
        last_time = now
        fps = (1.0 / elapsed) if fps == 0.0 else (fps * 0.9 + (1.0 / elapsed) * 0.1)

        if side_countdown and now >= side_countdown:
            side_countdown = 0.0
            do_side(frame, width, height)
        if notice_text and now > notice_until:
            notice_text = ""
            renderer.notice = ""
        if side_countdown:
            renderer.prompt = f"استنى {max(0, int(side_countdown - time.time()) + 1)}..."
        elif input_mode == "height":
            renderer.prompt = "اكتب طولك بالسنتيمتر وبعدين Enter"
            renderer.prompt_value = typed
        elif input_mode == "weight":
            renderer.prompt = "اكتب وزنك بالكيلوجرام وبعدين Enter"
            renderer.prompt_value = typed
        else:
            renderer.prompt = ""
            renderer.prompt_value = ""
        renderer.measurement = measurement

        canvas = renderer.draw(state, (width, height), fps, (width, height),
                               detector.last_pass,
                               picture=frame if picture_mode else None)
        cv2.imshow(window, canvas)

        key = cv2.waitKey(1) & 0xFF
        if input_mode:
            if key in ENTER:
                finish_typing()
            elif key == ESC:
                input_mode, typed = "", ""
                tell("اتلغى.", 3)
            elif key in (8, 127):
                typed = typed[:-1]
            else:
                character = typed_char(key)
                if character:
                    typed = (typed + character)[:6]
        elif key == ESC or key == ord(str(hotkeys.get("quit_alt", "q"))):
            running = False
        elif key == ord(str(hotkeys.get("hud", "h"))):
            hud_visible = not hud_visible
            renderer.hud = hud_visible
        elif key == ord("c"):
            input_mode, typed = "height", ""
            tell("قف مستقيم في نص الكادر، واكتب طولك بالسنتيمتر وبعدين Enter.", 8)
        elif key == ord("w"):
            input_mode, typed = "weight", ""
            tell("اكتب وزنك بالكيلوجرام وبعدين Enter. الوزن مبيتقاسش بالكاميرا.", 8)
        elif key == ord("m"):
            do_measure(frame, width, height)
        elif key == ord("s"):
            side_countdown = time.time() + float(settings.get("side_countdown_seconds", 3.0))
            tell("قف بجنبك للكاميرا، جسمك ناحية الشمال، واستنى 3 ثواني.", 4)
        elif key == ord("t"):
            if security is None:
                tell("وضع الأمان مش متاح.", 4)
            elif security.toggle():
                tell(f"وضع الأمان شغال. افتح من تليفونك على نفس الواي فاي: {security.url()}", 12)
            else:
                tell("وضع الأمان اتوقف.", 4)
        elif key == ord("b"):
            picture_mode = not picture_mode
            tell("صورة الكاميرا تحت النقط. دوس b تاني ترجع للخلفية الغامقة." if picture_mode
                 else "رجعت للخلفية الغامقة.", 5)
        elif key == ord("a"):
            renderer.show_angles = not renderer.show_angles
            tell("الزوايا على الجسم ظاهرة." if renderer.show_angles else "الزوايا اتخفت.", 4)
        elif key == ord("o"):
            if report_path and report_path.exists():
                if not open_file(report_path):
                    tell(f"مقدرتش أفتح التقرير. مكانه: {report_path}", 8)
            else:
                tell("مفيش تقرير لسه. دوس m وانت قدام الكاميرا.", 5)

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
        show_message(cv2, i18n.msg("ar", "missing_model", path=exc), settings)
        return 2

    profile, profile_file = profile_module.load(args.profile)
    tracker = PresenceTracker(settings)
    capture, index = open_camera(cv2, settings)
    if capture is None:
        message = i18n.bilingual("camera_error", index=index)
        say(message)
        show_message(cv2, i18n.msg("ar", "camera_error", index=index), settings)
        return 1

    stop_event = threading.Event()
    global_hotkey = install_quit_hotkey(stop_event.set)
    if not global_hotkey:
        say(i18n.bilingual("hotkey_fallback"))

    say(i18n.bilingual("started"))
    kept_awake = keep_awake(True)
    if kept_awake:
        say(i18n.bilingual("keep_awake"))
    if config_path:
        say(f"settings: {config_path}")
    code = 0
    security = SecurityMode(settings.get("security") or {}, base_dir=app_dir(), log=say)
    renderer.security = security
    security.sleep_blocked = bool(kept_awake)
    try:
        code = run_camera(settings, detector, renderer, tracker, capture, cv2, stop_event,
                          profile=profile, profile_path=profile_file, security=security)
    except KeyboardInterrupt:
        code = 0
    except Exception:
        details = traceback.format_exc()
        say(details)
        code = 1
    finally:
        try:
            security.stop()
        except Exception:
            pass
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
