#!/usr/bin/env python3
"""Every screen the app can show, drawn by the app itself, into one sheet."""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "demo"))

import body_dots  # noqa: E402
from bd import config as config_module  # noqa: E402
from bd.assets import asset_path  # noqa: E402
from bd.i18n import msg  # noqa: E402
from bd.pose import PoseDetector  # noqa: E402
from bd.render import FONT_NAME, Renderer  # noqa: E402
from bd.text import ArabicText  # noqa: E402
from bd.tracking import PresenceTracker  # noqa: E402
from make_shots import frame_from_photo, load_photo  # noqa: E402
from shoot_measure import Shooter, StillCamera, StopAfter  # noqa: E402

WIDTH, HEIGHT = 1280, 720


class FramesCamera:
    """A camera that plays a short list of frames, then holds on the last one."""

    def __init__(self, frames) -> None:
        self.frames = frames
        self.index = 0

    def read(self):
        frame = self.frames[min(self.index, len(self.frames) - 1)]
        self.index += 1
        return True, frame.copy()

    def release(self) -> None:
        pass


def run(settings, frame, keys, frames, profile=None, profile_path="/tmp/shot_profile.json"):
    """keys: {frame_number: key}, because the shooter presses on a chosen frame."""
    renderer = Renderer(settings, ArabicText(asset_path(FONT_NAME), int(settings["font_size"])))
    tracker = PresenceTracker(settings)
    detector = PoseDetector(asset_path(settings["model"]), settings)
    shooter = Shooter(keys if isinstance(keys, dict) else
                      {index + 1: key for index, key in enumerate(keys)})
    try:
        camera = FramesCamera(frame) if isinstance(frame, (list, tuple)) else StillCamera(frame)
        body_dots.run_camera(settings, detector, renderer, tracker, camera, shooter,
                             StopAfter(frames), profile=profile or {}, profile_path=profile_path)
    finally:
        detector.close()
    return shooter.canvases[max(shooter.canvases)]


def main() -> int:
    settings, _, _ = config_module.load()
    settings["show_fps"] = False
    photo = frame_from_photo(load_photo("/downloads/photos/walkway.jpg"), WIDTH, HEIGHT)
    empty = np.full((HEIGHT, WIDTH, 3), (26, 28, 33), dtype=np.uint8)
    black = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)

    screens = {}
    screens["empty"] = run(settings, empty, {}, 4)
    screens["person"] = run(settings, photo, {}, 4)
    screens["first_run"] = run(settings, empty, {}, 3)
    screens["typing_height"] = run(settings, photo, {1: ord("c"), 2: ord("1"), 3: ord("7")}, 4)
    screens["typing_weight"] = run(settings, photo, {1: ord("w"), 2: ord("8")}, 3)
    screens["side_countdown"] = run(settings, photo, {1: ord("s")}, 2)
    reported = dict(settings)
    reported["report_dir"] = "/tmp/shot_reports"
    # calibrate for real, then measure, so the panel shows honest numbers
    screens["after_report"] = run(reported, photo,
                                  {1: ord("c"), 2: ord("1"), 3: ord("7"), 4: ord("8"),
                                   5: 13, 6: ord("w"), 7: ord("7"), 8: ord("4"), 9: 13,
                                   10: ord("m")}, 12)
    quick = dict(settings)
    quick["side_countdown_seconds"] = 0
    screens["side_refused"] = run(quick, photo, {1: ord("s")}, 3,
                                  profile={"height_cm": 178.0, "cm_per_px": 0.35})
    screens["report_missing"] = run(settings, photo, {1: ord("o")}, 2)
    # a real photo of someone turned sideways gives a real head-forward reading
    sideways = frame_from_photo(load_photo("/downloads/photos/walk_street.jpg"), WIDTH, HEIGHT)
    screens["side_result"] = run(quick, sideways, {1: ord("s")}, 4,
                                 profile={"height_cm": 178.0, "cm_per_px": 0.35})
    # a body that just left the frame, two people at once, and the hidden hud
    # the person walks out of the frame: the last shape stays, in amber
    screens["last_known"] = run(settings, [photo, photo, empty, empty, empty, empty], {}, 7)
    both = frame_from_photo(load_photo("/downloads/photos/table_event.jpg"), WIDTH, HEIGHT)
    screens["two_people"] = run(settings, both, {}, 4)
    screens["hud_hidden"] = run(settings, photo, {1: ord("h")}, 3)
    blocked = dict(settings)
    blocked["camera_blocked_frames"] = 3
    screens["camera_blocked"] = run(blocked, black, {}, 6)
    renderer = Renderer(settings, ArabicText(asset_path(FONT_NAME), int(settings["font_size"])))
    screens["error_window"] = renderer.message_frame(msg("ar", "camera_error", index=0))

    tiles = []
    for name, canvas in screens.items():
        small = cv2.resize(canvas, (640, 360), interpolation=cv2.INTER_AREA)
        cv2.putText(small, name, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (80, 200, 255), 2)
        tiles.append(small)
    if len(tiles) % 2:                      # keep the last row the same width
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)]
    sheet = np.vstack(rows)
    out = Path("/downloads/vid/screens.png")
    cv2.imwrite(str(out), sheet)
    print(f"{out}: {len(screens)} screens")
    return 0


if __name__ == "__main__":
    sys.exit(main())
