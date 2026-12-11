"""Stand-ins for the camera and the model.

The tests run the real app loop, the real tracker and the real drawing code;
only the camera and MediaPipe are replaced, so anything that works here works
in the app.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import cv2 as real_cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bd.pose import Person  # noqa: E402

WIDTH, HEIGHT = 1280, 720


def _stand_in_for_mediapipe():
    """Let the tests run on a machine that has no MediaPipe installed.

    The model itself is replaced by the stub landmarkers in the tests; all the
    app needs from MediaPipe here is the Image wrapper. When the real package is
    present it is used unchanged, so a local run still exercises it.
    """
    try:
        import mediapipe  # noqa: F401
        return
    except Exception:
        pass

    module = types.ModuleType("mediapipe")

    class Image:
        def __init__(self, image_format=None, data=None):
            self.image_format = image_format
            self.data = data

    class ImageFormat:
        SRGB = 1

    module.Image = Image
    module.ImageFormat = ImageFormat
    sys.modules["mediapipe"] = module


_stand_in_for_mediapipe()


def body(centre=(0.5, 0.5), height=0.6, visibility=0.9, missing=()):
    """A believable standing body: 33 points, laid out like MediaPipe's."""
    cx, cy = centre
    points = []
    for index in range(33):
        points.append([cx, cy, visibility])
    top = cy - height / 2
    # head and face
    points[0] = [cx, top + height * 0.06, visibility]
    for index in range(1, 11):
        points[index] = [cx + 0.01 * (index - 5), top + height * 0.07, visibility]
    # shoulders, elbows, wrists
    points[11] = [cx - 0.09, top + height * 0.20, visibility]
    points[12] = [cx + 0.09, top + height * 0.20, visibility]
    points[13] = [cx - 0.12, top + height * 0.38, visibility]
    points[14] = [cx + 0.12, top + height * 0.38, visibility]
    points[15] = [cx - 0.14, top + height * 0.55, visibility]
    points[16] = [cx + 0.14, top + height * 0.55, visibility]
    for index in (17, 18, 19, 20, 21, 22):
        points[index] = [points[index - 4][0], points[index - 4][1] + height * 0.05, visibility]
    # hips, knees, ankles
    points[23] = [cx - 0.06, top + height * 0.52, visibility]
    points[24] = [cx + 0.06, top + height * 0.52, visibility]
    points[25] = [cx - 0.07, top + height * 0.75, visibility]
    points[26] = [cx + 0.07, top + height * 0.75, visibility]
    points[27] = [cx - 0.07, top + height * 0.97, visibility]
    points[28] = [cx + 0.07, top + height * 0.97, visibility]
    for index in (29, 30, 31, 32):
        points[index] = [points[index - 2][0] + 0.01, points[index - 2][1], visibility]
    for index in missing:
        points[index][2] = 0.05
    return [tuple(point) for point in points]


def side_person(centre=(0.5, 0.5), height=0.6, visibility=0.9) -> Person:
    """The same body turned 90 degrees: narrow shoulders, head ahead of them."""
    points = body(centre, height, visibility)
    cx, cy = centre
    top = cy - height / 2
    # turned sideways the two shoulders sit almost on top of each other
    points[11] = (cx - 0.012, top + height * 0.20, visibility)
    points[12] = (cx + 0.012, top + height * 0.20, visibility)
    # and the ear is in front of the shoulder, which is the angle being read
    points[7] = (cx + 0.02, top + height * 0.07, visibility)
    points[8] = (cx + 0.021, top + height * 0.08, visibility)
    return Person(points, 0.9, 8)


def person(centre=(0.5, 0.5), height=0.6, visibility=0.9, missing=(), score=0.9,
           visible_core=8) -> Person:
    return Person(body(centre, height, visibility, missing), score, visible_core)


class FakeCapture:
    """A camera that hands out a fixed number of frames."""

    def __init__(self, frames: int = 6, width: int = WIDTH, height: int = HEIGHT,
                 opened: bool = True) -> None:
        self.remaining = frames
        self.width = width
        self.height = height
        self.opened = opened
        self.released = False
        self.settings: list[tuple] = []

    def isOpened(self) -> bool:
        return self.opened

    def set(self, prop, value) -> bool:
        self.settings.append((prop, value))
        return True

    def read(self):
        if self.remaining <= 0:
            return False, None
        self.remaining -= 1
        frame = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        frame[:, :] = (40, 42, 48)
        return True, frame

    def release(self) -> None:
        self.released = True


class FakeDetector:
    """A model that returns a scripted list of people per frame."""

    def __init__(self, script=None) -> None:
        self.script = script or []
        self.last_pass = "full"
        self.closed = False
        self.frames = 0

    def detect(self, rgb, frame_index=None):
        self.frames += 1
        if not self.script:
            return []
        index = min(max(1, int(frame_index or self.frames)) - 1, len(self.script) - 1)
        found = self.script[index]
        self.last_pass = "full" if found else "nothing"
        return list(found)

    def close(self) -> None:
        self.closed = True


class AppRun:
    """Everything one run of the app loop produced."""

    def __init__(self) -> None:
        self.frames: list[np.ndarray] = []
        self.exit_code: int | None = None
        self.detector = None
        self.capture = None
        self.cv2_calls: list[tuple] = []


def run_app(persons_per_frame=None, frames: int = 6, keys=None, window_visible=True,
            camera_opens=True, width: int = WIDTH, height: int = HEIGHT,
            argv=None) -> AppRun:
    """Run body_dots.main() with a scripted camera and a scripted model."""
    result = AppRun()
    capture = FakeCapture(frames, width, height, opened=camera_opens)
    detector = FakeDetector(persons_per_frame or [])
    result.capture, result.detector = capture, detector
    key_list = list(keys or [])

    real_capture = real_cv2.VideoCapture
    real_imshow = real_cv2.imshow
    real_wait_key = real_cv2.waitKey
    real_window_property = real_cv2.getWindowProperty
    real_destroy = real_cv2.destroyAllWindows

    def fake_imshow(name, frame):
        result.frames.append(frame.copy())
        result.cv2_calls.append(("imshow", name))

    def fake_wait_key(delay=0):
        if key_list:
            return key_list.pop(0)
        return 255

    real_cv2.VideoCapture = lambda *a, **k: capture
    real_cv2.imshow = fake_imshow
    real_cv2.waitKey = fake_wait_key
    real_cv2.getWindowProperty = lambda *a, **k: (1.0 if window_visible else 0.0)
    real_cv2.destroyAllWindows = lambda: result.cv2_calls.append(("destroy",))

    import body_dots

    real_build_detector = body_dots.build_detector
    real_hotkey = body_dots.install_quit_hotkey
    body_dots.build_detector = lambda settings: detector
    body_dots.install_quit_hotkey = lambda callback: False

    try:
        result.exit_code = body_dots.main(argv or [])
    finally:
        real_cv2.VideoCapture = real_capture
        real_cv2.imshow = real_imshow
        real_cv2.waitKey = real_wait_key
        real_cv2.getWindowProperty = real_window_property
        real_cv2.destroyAllWindows = real_destroy
        body_dots.build_detector = real_build_detector
        body_dots.install_quit_hotkey = real_hotkey
    return result
