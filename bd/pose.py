"""Finding people: MediaPipe's pose landmarker, run in widening passes.

The model gives 33 body points per person, with a visibility score for each
point, which is what tells a partly hidden body from a fully seen one.

Three things keep a distant, half-hidden or fast-walking person on screen:

* the confidence range is widened, not pinned to one tight threshold: the
  normal pass runs first, and lower-confidence passes only run when it finds
  nobody;
* when nobody is found, zoomed strips along the left edge, the right edge and
  the middle are scanned, so a person small in the frame, walking out of the
  picture, or standing behind furniture is still picked up;
* the scan passes reuse the same model, so this costs nothing on frames where
  someone is already visible.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .assets import asset_path
from .config import DEFAULTS


def ensure_matplotlib() -> None:
    """Let MediaPipe import when matplotlib is not in the build.

    ``import mediapipe`` pulls in ``mediapipe.python.solutions``, which imports
    matplotlib for its drawing helpers. This app draws its own skeleton and
    never touches those helpers, and the Windows build leaves matplotlib out to
    keep the exe small, so a stub stands in for it. Without this the frozen exe
    starts and then dies with ModuleNotFoundError before the model loads.
    """
    try:
        import matplotlib  # noqa: F401
        import matplotlib.pyplot  # noqa: F401
        return
    except Exception:
        pass
    import sys
    import types

    pyplot = types.ModuleType("matplotlib.pyplot")
    for name in ("plot", "show", "figure", "imshow", "axis", "savefig", "close", "title"):
        setattr(pyplot, name, lambda *args, **kwargs: None)
    package = types.ModuleType("matplotlib")
    package.__version__ = "0"
    package.pyplot = pyplot
    package.use = lambda *args, **kwargs: None
    package.rcParams = {}
    sys.modules["matplotlib"] = package
    sys.modules["matplotlib.pyplot"] = pyplot

NOSE, LEFT_SHOULDER, RIGHT_SHOULDER = 0, 11, 12
LEFT_HIP, RIGHT_HIP = 23, 24

#: the skeleton, as MediaPipe's 33-point body topology
POSE_CONNECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8),
    (9, 10), (11, 12),
    (11, 13), (13, 15), (15, 17), (15, 19), (15, 21), (17, 19),
    (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24),
    (23, 25), (24, 26), (25, 27), (26, 28),
    (27, 29), (28, 30), (29, 31), (30, 32), (27, 31), (28, 32),
)

#: joints drawn a little larger, so the body reads as a body at a glance
BIG_JOINTS = (0, 11, 12, 13, 14, 23, 24, 25, 26)
SMALL_JOINTS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 17, 18, 19, 20, 21, 22, 29, 30, 31, 32)


@dataclass
class Person:
    """One body, in frame coordinates (0..1 across the picture)."""

    landmarks: list = field(default_factory=list)   # [(x, y, visibility), ...]
    score: float = 0.0                              # mean visibility of the core points
    visible_core: int = 0                           # core points clearly seen
    origin: str = "full"                            # which pass found this body

    def hip_centre(self) -> tuple[float, float]:
        left = self.landmarks[LEFT_HIP]
        right = self.landmarks[RIGHT_HIP]
        return ((left[0] + right[0]) / 2.0, (left[1] + right[1]) / 2.0)

    def top_point(self) -> tuple[float, float]:
        """The highest visible joint, for placing a label."""
        visible = [point for point in self.landmarks if point[2] >= 0.3] or self.landmarks
        return min(visible, key=lambda point: point[1])[:2]


def body_box(landmarks) -> tuple[float, float, float, float]:
    """The box a body's visible joints occupy, in frame fractions."""
    xs = [point[0] for point in landmarks]
    ys = [point[1] for point in landmarks]
    return min(xs), min(ys), max(xs), max(ys)


def same_body(first: "Person", second: "Person") -> bool:
    """True when two detections are the same body reported twice.

    MediaPipe can report one person twice in a single frame, and the zoomed
    passes can report the same person again. Two detections of one body sit on
    top of each other, so their boxes overlap almost completely; two different
    people standing close still keep most of their own box.
    """
    ax0, ay0, ax1, ay1 = body_box(first.landmarks)
    bx0, by0, bx1, by1 = body_box(second.landmarks)
    overlap_w = max(0.0, min(ax1, bx1) - max(ax0, bx0))
    overlap_h = max(0.0, min(ay1, by1) - max(ay0, by0))
    overlap = overlap_w * overlap_h
    area_a = max(1e-9, (ax1 - ax0) * (ay1 - ay0))
    area_b = max(1e-9, (bx1 - bx0) * (by1 - by0))
    if overlap / min(area_a, area_b) > 0.55:
        return True

    # A body seen only partly gets a smaller box than the same body seen whole,
    # and the model reports both. Compare the hip centres against the larger
    # body, and treat a small box sitting inside a big one as the same person.
    ax, ay = first.hip_centre()
    bx, by = second.hip_centre()
    gap = ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5
    size = max(ay1 - ay0, by1 - by0)
    if size > 0 and gap < 0.35 * size:
        return True
    smaller, bigger = ((ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1)) \
        if area_a <= area_b else ((bx0, by0, bx1, by1), (ax0, ay0, ax1, ay1))
    cx, cy = (smaller[0] + smaller[2]) / 2.0, (smaller[1] + smaller[3]) / 2.0
    return bigger[0] <= cx <= bigger[2] and bigger[1] <= cy <= bigger[3]


def score_landmarks(landmarks, core_indices) -> tuple[float, int]:
    core = [landmarks[index] for index in core_indices]
    if not core:
        return 0.0, 0
    score = sum(point[2] for point in core) / len(core)
    visible = sum(1 for point in core if point[2] >= 0.5)
    return float(score), int(visible)


class PoseDetector:
    """Wraps the MediaPipe landmarker and the widening passes around it."""

    def __init__(self, model_path: str | Path | None = None, settings: dict | None = None) -> None:
        self.settings = settings or DEFAULTS
        self.model_path = Path(model_path) if model_path else asset_path(self.settings["model"])
        if not self.model_path.exists():
            raise FileNotFoundError(str(self.model_path))

        # Imported here so tests and the screenshot tool can run without MediaPipe.
        # The two settings quiet MediaPipe's own stderr chatter in a console window.
        os.environ.setdefault("GLOG_minloglevel", "2")
        os.environ.setdefault("GLOG_logtostderr", "0")
        ensure_matplotlib()
        from mediapipe.tasks.python import vision
        from mediapipe.tasks.python.core.base_options import BaseOptions

        self._vision = vision
        self._base_options = BaseOptions
        levels = [float(value) for value in self.settings["detection_confidences"]]
        self._levels = levels
        self._num_poses = int(self.settings["max_persons"])
        self._core = tuple(self.settings["core_landmarks"])
        self._strips = [tuple(box) for box in self.settings.get("edge_scan_strips", [])]
        # The far passes: tight crops of the lower middle of the frame, where a
        # person standing across the room appears. Cropping makes that body a
        # bigger share of the picture, which is what the model needs; enlarging
        # the pixels instead only blurs them, which was measured and dropped.
        self._far = bool(self.settings.get("far_scan", True))
        self._far_boxes = [tuple(box) for box in self.settings.get(
            "far_scan_boxes", [(0.33, 0.2, 0.67, 1.0), (0.0, 0.2, 0.5, 1.0),
                               (0.5, 0.2, 1.0, 1.0)])]
        # 0 means every widening pass may run in the frame that needs it; a
        # positive number caps how many run, and the passes then take turns.
        self._max_fallbacks = int(self.settings.get("max_fallbacks_per_frame", 0))
        self._probe_index = 0

        self._video = self._build(levels[0], vision.RunningMode.VIDEO)
        self._scans: dict[float, object] = {}
        self._timestamp = 0
        self._frame = 0
        self.last_pass = "full"

    def _build(self, confidence: float, mode, with_mask: bool = False):
        options = self._vision.PoseLandmarkerOptions(
            base_options=self._base_options(model_asset_path=str(self.model_path)),
            running_mode=mode,
            num_poses=self._num_poses,
            min_pose_detection_confidence=confidence,
            min_pose_presence_confidence=float(self.settings["presence_confidence"]),
            min_tracking_confidence=float(self.settings["tracking_confidence"]),
            output_segmentation_masks=with_mask,
        )
        return self._vision.PoseLandmarker.create_from_options(options)

    def _scan(self, confidence: float):
        if confidence not in self._scans:
            self._scans[confidence] = self._build(confidence, self._vision.RunningMode.IMAGE)
        return self._scans[confidence]

    @staticmethod
    def _image(rgb: np.ndarray):
        import mediapipe as mp

        return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))

    def measure_frame(self, rgb: np.ndarray):
        """The people in one frame plus the body outline, for measuring shape.

        Only runs when the user asks for a measurement, because the mask costs
        a little time on every frame it is asked for.
        """
        landmarker = getattr(self, "_mask_landmarker", None)
        if landmarker is None:
            landmarker = self._build(self._levels[0], self._vision.RunningMode.IMAGE, with_mask=True)
            self._mask_landmarker = landmarker
        result = landmarker.detect(self._image(rgb))
        persons = self._collect(result, "measure")
        mask = None
        masks = getattr(result, "segmentation_masks", None) or []
        if masks:
            try:
                mask = masks[0].numpy_view()
            except Exception:
                mask = None
        return persons, mask

    def close(self) -> None:
        extra = [getattr(self, "_mask_landmarker", None)]
        for landmarker in [self._video, *self._scans.values(), *extra]:
            if landmarker is None:
                continue
            try:
                landmarker.close()
            except Exception:
                pass
        self._scans.clear()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False

    def detect(self, rgb: np.ndarray, frame_index: int | None = None) -> list[Person]:
        """Every person in one RGB frame, best pass first."""
        self._frame = int(frame_index) if frame_index is not None else self._frame + 1
        self._timestamp = max(self._timestamp + 1, int(time.monotonic() * 1000))

        result = self._video.detect_for_video(self._image(rgb), self._timestamp)
        persons = self._collect(result, "full")
        if persons:
            self.last_pass = "full"
            return persons

        # Nobody in the normal pass. The widening passes take turns across
        # frames rather than all running in this one, so the frame rate stays
        # usable on a weak laptop and a distant body is still picked up within
        # a few frames, which the hold in bd/tracking.py covers.
        probes = self._probes(rgb)
        if not probes:
            self.last_pass = "nothing"
            return []

        limit = int(getattr(self, "_max_fallbacks", 0))
        count = len(probes) if limit <= 0 else min(len(probes), limit)
        index = getattr(self, "_probe_index", 0) % len(probes)
        for offset in range(count):
            name, run = probes[(index + offset) % len(probes)]
            persons = run()
            if persons:
                self._probe_index = (index + offset + 1) % len(probes)
                self.last_pass = name
                return persons

        self._probe_index = (index + count) % len(probes)
        self.last_pass = "nothing"
        return []

    def _probes(self, rgb: np.ndarray) -> list:
        """The widening passes for this frame, as (name, callable) pairs.

        Ordered by what pays off first: the tight far crops, then the lower
        confidence on the whole frame, then the edges, then the rest. The pass
        that runs this frame is the one most likely to find a distant body.
        """
        probes: list = []

        if getattr(self, "_far", False):
            scan = self._scan(self._levels[-1])
            for index, box in enumerate(getattr(self, "_far_boxes", [])):
                name = "far" if index == 0 else f"far {index + 1}"
                probes.append((name, lambda b=box, n=name, s=scan: self._strip(rgb, s, b, n)))

        for confidence in self._levels[1:]:
            name = f"confidence {confidence:g}"

            def run_confidence(c=confidence, n=name):
                return self._collect(self._scan(c).detect(self._image(rgb)), n)

            probes.append((name, run_confidence))

        if self.settings.get("edge_scan", True) and getattr(self, "_strips", None):
            scan = self._scan(self._levels[-1])
            for name, box in zip(("left edge", "right edge", "centre"), self._strips):
                probes.append((name, lambda b=box, n=name, s=scan: self._strip(rgb, s, b, n)))
        return probes

    def _strip(self, rgb: np.ndarray, scan, box, name: str, scale: float = 1.0) -> list[Person]:
        """Detect inside one cropped region, then map the body back to the frame."""
        height, width = rgb.shape[:2]
        x0 = int(box[0] * width)
        y0 = int(box[1] * height)
        x1 = max(x0 + 8, int(box[2] * width))
        y1 = max(y0 + 8, int(box[3] * height))
        crop = rgb[y0:y1, x0:x1]
        if crop.size == 0:
            return []
        if scale and abs(scale - 1.0) > 1e-6:
            crop = cv2.resize(crop, (max(8, int(crop.shape[1] * scale)),
                                     max(8, int(crop.shape[0] * scale))),
                              interpolation=cv2.INTER_CUBIC)
        result = scan.detect(self._image(crop))
        minimum = int(self.settings.get("edge_scan_min_visible", 2))
        return self._collect(result, name, crop_box=(x0, y0, x1 - x0, y1 - y0),
                             frame_size=(width, height), minimum=minimum)

    def _collect(self, result, origin: str, crop_box=None, frame_size=None,
                 minimum: int | None = None) -> list[Person]:
        minimum = int(self.settings["core_min_visible"]) if minimum is None else minimum
        persons: list[Person] = []
        for landmarks in getattr(result, "pose_landmarks", None) or []:
            points = []
            for landmark in landmarks:
                x, y = float(landmark.x), float(landmark.y)
                if crop_box is not None:
                    x, y = map_crop_point(x, y, crop_box, frame_size)
                points.append((x, y, float(getattr(landmark, "visibility", 1.0))))
            score, visible = score_landmarks(points, self._core)
            if visible >= minimum:
                persons.append(Person(points, score, visible, origin))
        persons.sort(key=lambda person: person.score, reverse=True)
        # one body, one entry: the best-scoring detection of the same body wins
        unique: list[Person] = []
        for person in persons:
            if any(same_body(person, kept) for kept in unique):
                continue
            unique.append(person)
        return unique[: self._num_poses]


def map_crop_point(x: float, y: float, crop_box, frame_size) -> tuple[float, float]:
    """Turn a point inside a cropped strip back into frame coordinates."""
    left, top, width, height = crop_box
    frame_width, frame_height = frame_size
    return ((left + x * width) / frame_width, (top + y * height) / frame_height)
