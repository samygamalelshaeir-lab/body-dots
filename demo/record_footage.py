#!/usr/bin/env python3
"""Record the real app window, driven by real video input.

The camera is replaced by frames read from a video file, and the window is
replaced by a video writer, so what comes out is the app's own drawing from
its own detector, tracker and renderer, frame for frame. Nothing is redrawn
for the video.

    python demo/record_footage.py --source clip.mp4 --out footage/clip.mp4
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import body_dots  # noqa: E402
from bd import config as config_module  # noqa: E402
from bd.assets import asset_path  # noqa: E402
from bd.pose import PoseDetector  # noqa: E402
from bd.render import FONT_NAME, Renderer  # noqa: E402
from bd.text import ArabicText  # noqa: E402
from bd.tracking import PresenceTracker  # noqa: E402

WIDTH, HEIGHT = 1280, 720


class VideoCamera:
    """A camera whose frames come from a file, at the app's frame size."""

    def __init__(self, path: str | None, black_after: int | None = None,
                 black_frames: int = 0, start_frame: int = 0):
        self.capture = cv2.VideoCapture(path) if path else None
        if self.capture is not None and start_frame:
            self.capture.set(cv2.CAP_PROP_POS_FRAMES, int(start_frame))
        self.black_after = black_after
        self.black_frames = black_frames
        self.reads = 0
        self.loop = True

    def read(self):
        self.reads += 1
        if self.black_after is not None and self.reads > self.black_after:
            if self.reads > self.black_after + self.black_frames:
                return False, None
            return True, np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        if self.capture is None:
            return False, None
        ok, frame = self.capture.read()
        if not ok:
            return False, None
        if frame.shape[1] != WIDTH or frame.shape[0] != HEIGHT:
            frame = cv2.resize(frame, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)
        return True, frame

    def release(self):
        if self.capture is not None:
            self.capture.release()


class RecordingCv2:
    """The bits of OpenCV the loop touches, with the window writing to a file."""

    COLOR_BGR2RGB = cv2.COLOR_BGR2RGB
    WND_PROP_VISIBLE = cv2.WND_PROP_VISIBLE
    error = cv2.error

    def __init__(self, out_path: Path, fps: float = 30.0):
        self.writer = cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*"mp4v"),
                                      fps, (WIDTH, HEIGHT))
        self.shown = 0

    def flip(self, frame, code):
        return cv2.flip(frame, code)

    def cvtColor(self, frame, code):
        return cv2.cvtColor(frame, code)

    def imshow(self, window, canvas):
        self.writer.write(canvas)
        self.shown += 1

    def waitKey(self, delay):
        return 255


class ScriptedCv2(RecordingCv2):
    """The recorder, with keys pressed on chosen frames, like a person would."""

    def __init__(self, out_path: Path, fps: float, keys: dict[int, int]):
        super().__init__(out_path, fps)
        self.keys = dict(keys)
        self.frame = 0

    def imshow(self, window, canvas):
        self.frame += 1
        super().imshow(window, canvas)

    def waitKey(self, delay):
        return self.keys.get(self.frame, 255)

    def getWindowProperty(self, window, prop):
        return 1.0

    def destroyAllWindows(self):
        self.writer.release()


class StopAfter:
    def __init__(self, limit: int):
        self.limit = limit
        self.calls = 0

    def is_set(self):
        self.calls += 1
        return self.calls > self.limit


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Record the app drawing a video.")
    parser.add_argument("--source", help="video file to use as the camera")
    parser.add_argument("--out", required=True)
    parser.add_argument("--frames", type=int, default=300)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--black-tail", type=int, default=0,
                        help="cover the camera after this many real frames")
    parser.add_argument("--black-frames", type=int, default=150)
    parser.add_argument("--start-frame", type=int, default=0,
                        help="skip to this frame in the source")
    parser.add_argument("--keys", default="",
                        help="keys pressed on chosen frames, e.g. 12:c,20:1,21:ENTER")
    parser.add_argument("--profile", help="profile file holding height, weight and calibration")
    parser.add_argument("--report-dir", help="where the PDF report is written")
    args = parser.parse_args(argv)

    settings, _, _ = config_module.load()
    # footage: the Arabic labels stay, the frame rate and the debug labels go
    settings["show_fps"] = False
    settings["show_debug"] = False
    if args.report_dir:
        settings["report_dir"] = args.report_dir
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    detector = PoseDetector(asset_path(settings["model"]), settings)
    renderer = Renderer(settings, ArabicText(asset_path(FONT_NAME), int(settings["font_size"])))
    tracker = PresenceTracker(settings)
    from bd import profile as profile_module

    profile = {}
    if args.profile:
        profile, _ = profile_module.load(args.profile)
    camera = VideoCamera(args.source, args.black_tail or None, args.black_frames,
                         args.start_frame)
    keys = {}
    for item in filter(None, args.keys.split(",")):
        frame_text, name = item.split(":", 1)
        keys[int(frame_text)] = 13 if name.upper() == "ENTER" else ord(name)
    recorder = ScriptedCv2(out, args.fps, keys)
    total = args.frames + (args.black_frames if args.black_tail else 0)
    try:
        body_dots.run_camera(settings, detector, renderer, tracker, camera, recorder,
                             StopAfter(total), profile=profile,
                             profile_path=args.profile or "/tmp/footage_profile.json")
    finally:
        detector.close()
    print(f"{out}: {recorder.shown} frames")
    return 0


if __name__ == "__main__":
    sys.exit(main())
