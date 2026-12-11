#!/usr/bin/env python3
"""Draw the app's real output over a real photograph.

This runs the same detector, the same tracker and the same renderer the app
uses; only the camera is replaced by a still picture, so the pictures it writes
show exactly what the window shows when that person stands in front of the
laptop.

Framing is what the camera would have seen: the photo is placed in a
1280x720 frame at a chosen zoom and offset, which is how a person far from the
laptop, or walking out of the frame edge, looks through a webcam.

    python demo/make_shots.py --photo p.jpg --zoom 0.5 --out shot.png
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bd import config as config_module  # noqa: E402
from bd.assets import asset_path  # noqa: E402
from bd.pose import PoseDetector  # noqa: E402
from bd.render import FONT_NAME, Renderer  # noqa: E402
from bd.text import ArabicText  # noqa: E402
from bd.tracking import PresenceTracker  # noqa: E402


def load_photo(path: str) -> np.ndarray:
    image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def frame_from_photo(photo: np.ndarray, width: int, height: int, crop=None,
                     zoom: float = 1.0, offset: tuple[int, int] = (0, 0)) -> np.ndarray:
    """Place a photo inside a camera-sized frame: crop, scale, then shift."""
    source = photo
    if crop:
        left, top, right, bottom = crop
        h, w = photo.shape[:2]
        source = photo[int(top * h):int(bottom * h), int(left * w):int(right * w)]
    if source.size == 0:
        raise ValueError("the crop is empty")

    source_h, source_w = source.shape[:2]
    # cover the frame, then let zoom shrink the picture inside it: a smaller
    # zoom is a person further from the camera, not a smaller window
    scale = max(width / source_w, height / source_h) * float(zoom)
    resized = cv2.resize(source, (max(1, int(source_w * scale)), max(1, int(source_h * scale))),
                         interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:, :] = (26, 28, 33)  # a dark room, like a webcam sees when nothing is lit

    dx = (width - resized.shape[1]) // 2 + int(offset[0])
    dy = (height - resized.shape[0]) // 2 + int(offset[1])
    x0, y0 = max(0, dx), max(0, dy)
    x1 = min(width, dx + resized.shape[1])
    y1 = min(height, dy + resized.shape[0])
    if x1 <= x0 or y1 <= y0:
        return frame
    frame[y0:y1, x0:x1] = resized[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    return frame


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Draw one photograph through the app's own code.")
    parser.add_argument("--photo", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--crop", help="left,top,right,bottom as fractions of the photo")
    parser.add_argument("--zoom", type=float, default=1.0)
    parser.add_argument("--offset", default="0,0", help="dx,dy in frame pixels")
    parser.add_argument("--frames", type=int, default=1,
                        help="feed the same frame this many times (lets the tracker settle)")
    parser.add_argument("--model", default=None, help="pose_landmarker_lite.task to compare models")
    parser.add_argument("--hold-demo", action="store_true",
                        help="after detecting, feed one empty frame to show the hold")
    args = parser.parse_args(argv)

    crop = tuple(float(value) for value in args.crop.split(",")) if args.crop else None
    offset = tuple(int(value) for value in args.offset.split(","))

    settings, _, _ = config_module.load()
    if args.model:
        settings["model"] = args.model
    photo = load_photo(args.photo)
    frame = frame_from_photo(photo, args.width, args.height, crop, args.zoom, offset)

    renderer = Renderer(settings, ArabicText(asset_path(FONT_NAME), int(settings["font_size"])))
    tracker = PresenceTracker(settings)
    detector = PoseDetector(asset_path(settings["model"]), settings)
    try:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        persons = []
        for index in range(max(1, args.frames)):
            persons = detector.detect(rgb, index + 1)
            state = tracker.update(persons, index + 1)
        if args.hold_demo:
            state = tracker.update([], args.frames + 1)

        canvas = renderer.draw(state, (args.width, args.height), 25.0,
                               (args.width, args.height), detector.last_pass)
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(args.out, canvas)
        print(f"{args.out}: {len(persons)} person(s), pass={detector.last_pass}, "
              f"in_frame={state.in_frame}, held={state.held_count}")
    finally:
        detector.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
