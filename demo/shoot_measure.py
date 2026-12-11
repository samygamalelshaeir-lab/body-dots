#!/usr/bin/env python3
"""Take a picture of the measurement screen, using the app's own code.

    python demo/shoot_measure.py --photo /downloads/photos/walkway.jpg --out /downloads/vid/shot.png
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "demo"))

import body_dots  # noqa: E402
from bd import config as config_module  # noqa: E402
from bd import measure as measure_module  # noqa: E402
from bd.assets import asset_path  # noqa: E402
from bd.pose import PoseDetector  # noqa: E402
from bd.render import FONT_NAME, Renderer  # noqa: E402
from bd.text import ArabicText  # noqa: E402
from bd.tracking import PresenceTracker  # noqa: E402
from make_shots import frame_from_photo, load_photo  # noqa: E402

WIDTH, HEIGHT = 1280, 720


class StillCamera:
    def __init__(self, frame):
        self.frame = frame

    def read(self):
        return True, self.frame.copy()

    def release(self):
        pass


class Shooter:
    """Collects the drawn canvas and lets a key be pressed on a chosen frame."""

    COLOR_BGR2RGB = cv2.COLOR_BGR2RGB
    WND_PROP_VISIBLE = cv2.WND_PROP_VISIBLE
    error = cv2.error

    def __init__(self, keys: dict):
        self.keys = keys
        self.shown = 0
        self.canvases = {}

    def flip(self, frame, code):
        return cv2.flip(frame, code)

    def cvtColor(self, frame, code):
        return cv2.cvtColor(frame, code)

    def imshow(self, window, canvas):
        self.shown += 1
        self.canvases[self.shown] = canvas.copy()

    def waitKey(self, delay):
        return self.keys.get(self.shown, 255)

    def getWindowProperty(self, window, prop):
        return 1.0

    def destroyAllWindows(self):
        pass


class StopAfter:
    def __init__(self, limit):
        self.limit = limit
        self.calls = 0

    def is_set(self):
        self.calls += 1
        return self.calls > self.limit


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--photo", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--crop", default=None)
    parser.add_argument("--zoom", type=float, default=1.0)
    parser.add_argument("--height-cm", type=float, default=175.0)
    parser.add_argument("--weight-kg", type=float, default=78.0)
    parser.add_argument("--report", default=None)
    args = parser.parse_args(argv)

    settings, _, _ = config_module.load()
    crop = tuple(float(v) for v in args.crop.split(",")) if args.crop else None
    frame = frame_from_photo(load_photo(args.photo), WIDTH, HEIGHT, crop, args.zoom)

    detector = PoseDetector(asset_path(settings["model"]), settings)
    try:
        persons = detector.detect(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), 1)
        if not persons:
            raise SystemExit("no person found in that photo")
        cm_per_px = measure_module.calibrate(persons[0], HEIGHT, args.height_cm)
    finally:
        detector.close()

    profile = {"height_cm": args.height_cm, "weight_kg": args.weight_kg, "cm_per_px": cm_per_px}
    settings["report_dir"] = str(Path(args.report).parent) if args.report else "/tmp"
    renderer = Renderer(settings, ArabicText(asset_path(FONT_NAME), int(settings["font_size"])))
    tracker = PresenceTracker(settings)
    detector = PoseDetector(asset_path(settings["model"]), settings)
    camera = StillCamera(frame)
    shooter = Shooter({3: ord("m")})
    try:
        body_dots.run_camera(settings, detector, renderer, tracker, camera, shooter,
                             StopAfter(6), profile=profile,
                             profile_path="/tmp/body_dots_shot_profile.json")
    finally:
        detector.close()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), shooter.canvases[max(shooter.canvases)])
    print(f"{out}: {len(shooter.canvases)} frames drawn")
    return 0


if __name__ == "__main__":
    sys.exit(main())
