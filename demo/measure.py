#!/usr/bin/env python3
"""Measure what the app can actually do, so the release notes can state it.

Two numbers come out of this:

* range - how far away a body is still found. A real photograph of a person is
  cut out, shrunk to a chosen height in pixels, and placed in the middle of a
  real 1280x720 camera frame, with camera-like noise on every frame. Pixels
  become metres with the pinhole rule d = f * H / h, for a 1.7 m adult and a
  webcam that sees about 40 degrees top to bottom. The person is alone on a
  plain dark background, which is easier than a real room, so treat the figure
  as the best case for that camera.
* speed - milliseconds per frame for the whole pipeline (detect, track, draw)
  on the machine running this script.

    python demo/measure.py --photo /downloads/photos/walkway.jpg --label v2
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bd import config as config_module  # noqa: E402
from bd.assets import asset_path  # noqa: E402
from bd.pose import PoseDetector  # noqa: E402
from bd.render import FONT_NAME, Renderer  # noqa: E402
from bd.text import ArabicText  # noqa: E402
from bd.tracking import PresenceTracker  # noqa: E402

WIDTH, HEIGHT = 1280, 720
VERTICAL_FOV_DEG = 40.0
PERSON_HEIGHT_M = 1.70
HEIGHTS_PX = [520, 420, 340, 240, 190, 160, 130, 110, 95, 80, 65, 55, 45]
BACKGROUND = (26, 28, 33)
NOISE = 6          # camera noise, so frames are never identical
FRAMES = 6         # frames per case; the widening passes take turns
RELIABLE = 0.7     # a height counts as reliable if this share of frames finds it


def load_photo(path: str) -> np.ndarray:
    from PIL import Image, ImageOps

    image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def person_cutout(photo: np.ndarray, detector: PoseDetector) -> np.ndarray:
    rgb = cv2.cvtColor(photo, cv2.COLOR_BGR2RGB)
    persons = detector.detect(rgb, 1)
    if not persons:
        raise SystemExit("no person found in the photo")
    person = persons[0]
    xs = [point[0] for point in person.landmarks]
    ys = [point[1] for point in person.landmarks]
    height, width = photo.shape[:2]
    x0 = max(0, int((min(xs) - 0.06) * width))
    x1 = min(width, int((max(xs) + 0.06) * width))
    y0 = max(0, int((min(ys) - 0.05) * height))
    y1 = min(height, int((max(ys) + 0.06) * height))
    return photo[y0:y1, x0:x1]


def frame_with_person(cutout: np.ndarray, height_px: int) -> np.ndarray:
    ratio = height_px / cutout.shape[0]
    width_px = max(1, int(cutout.shape[1] * ratio))
    scaled = cv2.resize(cutout, (width_px, height_px),
                        interpolation=cv2.INTER_AREA if ratio < 1 else cv2.INTER_CUBIC)
    frame = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    frame[:, :] = BACKGROUND
    frame[(HEIGHT - height_px) // 2:(HEIGHT - height_px) // 2 + height_px,
          (WIDTH - width_px) // 2:(WIDTH - width_px) // 2 + width_px] = scaled
    return frame


def noisy(frame: np.ndarray, rng) -> np.ndarray:
    return np.clip(frame.astype(np.int16) + rng.integers(-NOISE, NOISE + 1, frame.shape),
                   0, 255).astype(np.uint8)


def focal_px(frame_height: int = HEIGHT, fov_deg: float = VERTICAL_FOV_DEG) -> float:
    return (frame_height / 2.0) / math.tan(math.radians(fov_deg) / 2.0)


def metres(height_px: int) -> float:
    return focal_px() * PERSON_HEIGHT_M / float(height_px)


def run_case(settings: dict, frame: np.ndarray, frames: int, rng) -> dict:
    """Feed one case to a fresh detector and report how often it was found."""
    detector = PoseDetector(asset_path(settings["model"]), settings)
    times, hits, passes = [], 0, set()
    try:
        for index in range(frames):
            rgb = cv2.cvtColor(noisy(frame, rng), cv2.COLOR_BGR2RGB)
            started = time.perf_counter()
            persons = detector.detect(rgb, index + 1)
            times.append((time.perf_counter() - started) * 1000.0)
            hits += 1 if persons else 0
            passes.add(detector.last_pass)
    finally:
        detector.close()
    return {"median_ms": round(statistics.median(times), 1), "hits": hits, "frames": frames,
            "passes": sorted(passes)}


def measure_range(settings: dict, cutout: np.ndarray, rng, frames: int = FRAMES) -> dict:
    rows = []
    for height_px in HEIGHTS_PX:
        case = run_case(settings, frame_with_person(cutout, height_px), frames, rng)
        row = {"height_px": height_px, "metres": round(metres(height_px), 1),
               "found_frames": f"{case['hits']}/{case['frames']}",
               "median_ms": case["median_ms"]}
        rows.append(row)
        print(f"  {height_px:>4} px  {row['metres']:>5.1f} m  {row['found_frames']:>4}"
              f"  {case['median_ms']:>6.1f} ms  {','.join(case['passes'])}")
    reliable = [r for r in rows if r["found_frames"].split("/")[0] and
                int(r["found_frames"].split("/")[0]) >= RELIABLE * frames]
    any_hit = [r for r in rows if int(r["found_frames"].split("/")[0]) > 0]
    return {
        "rows": rows,
        "reliable_m": reliable[-1]["metres"] if reliable else 0.0,
        "any_m": any_hit[-1]["metres"] if any_hit else 0.0,
    }


def measure_speed(settings: dict, cutout: np.ndarray, rng) -> dict:
    renderer = Renderer(settings, ArabicText(asset_path(FONT_NAME), int(settings["font_size"])))
    tracker = PresenceTracker(settings)
    cases = {
        "near_520px": frame_with_person(cutout, 520),
        "mid_240px": frame_with_person(cutout, 240),
        "far_95px": frame_with_person(cutout, 95),
        "empty_room": np.full((HEIGHT, WIDTH, 3), BACKGROUND, dtype=np.uint8),
    }
    out = {}
    for name, frame in cases.items():
        detector = PoseDetector(asset_path(settings["model"]), settings)
        times, hits = [], 0
        try:
            detector.detect(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), 0)  # warm up
            for index in range(10):
                rgb = cv2.cvtColor(noisy(frame, rng), cv2.COLOR_BGR2RGB)
                started = time.perf_counter()
                persons = detector.detect(rgb, index + 2)
                state = tracker.update(persons, index + 2)
                renderer.draw(state, (WIDTH, HEIGHT), 0.0, (WIDTH, HEIGHT), detector.last_pass)
                times.append((time.perf_counter() - started) * 1000.0)
                hits += 1 if persons else 0
        finally:
            detector.close()
        median = statistics.median(times)
        out[name] = {"median_ms": round(median, 1), "fps": round(1000.0 / median, 1),
                     "found_frames": f"{hits}/10"}
        print(f"  {name:>11}: {median:>6.1f} ms  {1000.0 / median:>5.1f} fps"
              f"  found {hits}/10")
    return out


def measure_loop(settings: dict, frame: np.ndarray, frames: int = 60) -> dict:
    """Drive the real app loop and count the frames the window actually shows."""
    import body_dots
    from bd import config as config_module

    class FakeCapture:
        def __init__(self, picture):
            self.picture = picture
            self.reads = 0

        def read(self):
            self.reads += 1
            return True, self.picture.copy()

        def release(self):
            pass

    class FakeCv2:
        """Only what the loop touches: colour conversion, showing, keys."""

        COLOR_BGR2RGB = cv2.COLOR_BGR2RGB
        WND_PROP_VISIBLE = cv2.WND_PROP_VISIBLE
        error = cv2.error

        def __init__(self):
            self.shown = 0

        def flip(self, picture, code):
            return cv2.flip(picture, code)

        def cvtColor(self, picture, code):
            return cv2.cvtColor(picture, code)

        def imshow(self, window, canvas):
            self.shown += 1

        def waitKey(self, delay):
            return 255

        def getWindowProperty(self, window, prop):
            return 1.0

        def destroyAllWindows(self):
            pass

    detector = PoseDetector(asset_path(settings["model"]), settings)
    renderer = Renderer(settings, ArabicText(asset_path(FONT_NAME), int(settings["font_size"])))
    tracker = PresenceTracker(settings)
    class StopAfter:
        """Tells the loop to stop once it has drawn the frames we asked for."""

        def __init__(self, limit):
            self.limit = limit
            self.calls = 0

        def is_set(self):
            self.calls += 1
            return self.calls > self.limit

    fake_cv2 = FakeCv2()
    capture = FakeCapture(frame)
    stop = StopAfter(frames)
    started = time.perf_counter()
    try:
        body_dots.run_camera(settings, detector, renderer, tracker, capture, fake_cv2, stop)
    finally:
        detector.close()
    elapsed = time.perf_counter() - started
    return {"frames": fake_cv2.shown, "seconds": round(elapsed, 2),
            "window_fps": round(fake_cv2.shown / elapsed, 1)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Measure detection range and frame speed.")
    parser.add_argument("--photo", action="append", required=True)
    parser.add_argument("--label", default="run")
    parser.add_argument("--model", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--frames", type=int, default=FRAMES)
    args = parser.parse_args(argv)

    settings, _, _ = config_module.load()
    if args.model:
        settings["model"] = args.model
    rng = np.random.default_rng(7)
    result = {"label": args.label, "model": settings["model"],
              "python": sys.version.split()[0], "photos": {}}
    warm = PoseDetector(asset_path(settings["model"]), settings)
    try:
        cutouts = {path: person_cutout(load_photo(path), warm) for path in args.photo}
    finally:
        warm.close()

    for path, cutout in cutouts.items():
        print(f"photo {path}")
        entry = {"range": measure_range(settings, cutout, rng, args.frames)}
        result["photos"][Path(path).name] = entry
        result.setdefault("reliable_m", []).append(entry["range"]["reliable_m"])
        result.setdefault("any_m", []).append(entry["range"]["any_m"])
    print("speed")
    result["speed"] = measure_speed(settings, next(iter(cutouts.values())), rng)
    print("loop")
    first = next(iter(cutouts.values()))
    result["loop_near"] = measure_loop(settings, frame_with_person(first, 520))
    result["loop_empty"] = measure_loop(settings, np.full((HEIGHT, WIDTH, 3), BACKGROUND, np.uint8))
    print(f"  near : {result['loop_near']}")
    print(f"  empty: {result['loop_empty']}")
    result["reliable_m_worst"] = min(result["reliable_m"]) if result.get("reliable_m") else 0.0
    result["any_m_worst"] = min(result["any_m"]) if result.get("any_m") else 0.0
    print(json.dumps({k: v for k, v in result.items() if k != "photos"}, ensure_ascii=False))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
