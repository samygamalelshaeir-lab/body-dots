"""The widening passes: confidence ladder, edge strips, and the maths back to frame coordinates."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bd import config  # noqa: E402
from bd.pose import Person, PoseDetector, map_crop_point, score_landmarks  # noqa: E402
from tests.fakes import body  # noqa: E402

SETTINGS = dict(config.DEFAULTS)


def _landmarks(points, visibility=0.9):
    return [SimpleNamespace(x=p[0], y=p[1], z=0.0, visibility=p[2]) for p in points]


def _result(points_list):
    return SimpleNamespace(pose_landmarks=[_landmarks(points) for points in points_list])


class StubLandmarker:
    """Returns a scripted result and records how it was called."""

    def __init__(self, results, mode="video"):
        self.results = list(results)
        self.mode = mode
        self.calls = 0
        self.sizes = []

    def _record(self, image):
        data = getattr(image, "data", None)
        self.sizes.append(tuple(getattr(data, "shape", ())))

    def detect_for_video(self, image, timestamp):
        self.calls += 1
        self._record(image)
        return self.results.pop(0) if self.results else _result([])

    def detect(self, image):
        self.calls += 1
        self._record(image)
        return self.results.pop(0) if self.results else _result([])

    def close(self):
        pass


def make_detector(settings=None, video=None, scans=None):
    detector = PoseDetector.__new__(PoseDetector)   # no MediaPipe needed
    detector.settings = settings or dict(SETTINGS)
    detector._num_poses = int(detector.settings["max_persons"])
    detector._core = tuple(detector.settings["core_landmarks"])
    detector._levels = [float(v) for v in detector.settings["detection_confidences"]]
    detector._strips = [tuple(box) for box in detector.settings["edge_scan_strips"]]
    detector._far = bool(detector.settings.get("far_scan", True))
    detector._far_boxes = [tuple(box) for box in detector.settings.get(
        "far_scan_boxes", [(0.33, 0.2, 0.67, 1.0)])]
    detector._max_fallbacks = int(detector.settings.get("max_fallbacks_per_frame", 0))
    detector._probe_index = 0
    detector._video = video or StubLandmarker([])
    detector._scans = scans or {}
    detector._timestamp = 0
    detector._frame = 0
    detector.last_pass = "full"
    detector._scan = lambda confidence: detector._scans.setdefault(
        confidence, StubLandmarker([], mode="image"))
    return detector


def test_crop_point_maps_back_into_the_frame():
    # a point in the middle of a strip that starts at x=100, width 200, in an 800 wide frame
    x, y = map_crop_point(0.5, 0.5, (100, 0, 200, 400), (800, 400))
    assert abs(x - 0.25) < 1e-9, x
    assert abs(y - 0.5) < 1e-9, y


def test_score_counts_only_clearly_seen_core_points():
    points = [(0.5, 0.5, 0.9)] * 33
    points[23] = (0.5, 0.5, 0.2)   # a hip hidden behind a table
    score, visible = score_landmarks(points, SETTINGS["core_landmarks"])
    assert visible == len(SETTINGS["core_landmarks"]) - 1
    assert 0.5 < score < 0.9


def test_person_helpers_survive_a_body_with_no_visible_points():
    hidden = [(0.5, 0.5, 0.0)] * 33
    person = Person(hidden, 0.0, 0)
    assert person.hip_centre() == (0.5, 0.5)
    assert person.top_point() == (0.5, 0.5)


def test_normal_pass_found_someone_so_no_extra_work_is_done():
    video = StubLandmarker([_result([body()])])
    detector = make_detector(video=video)
    persons = detector.detect(np.zeros((480, 640, 3), np.uint8), 1)
    assert len(persons) == 1
    assert detector.last_pass == "full"
    assert video.calls == 1


def test_lower_confidence_pass_rescues_a_person_the_normal_pass_missed():
    video = StubLandmarker([_result([])])
    low = StubLandmarker([_result([body(visibility=0.55)])], mode="image")
    detector = make_detector(video=video, scans={0.3: low})
    detector._far = False            # this test is about the confidence ladder
    persons = detector.detect(np.zeros((480, 640, 3), np.uint8), 1)
    assert len(persons) == 1, "the low pass should have found the body"
    assert "confidence" in detector.last_pass


def test_edge_strip_scan_maps_the_body_back_into_the_frame():
    # every pass on the whole frame finds nothing, the left strip finds a body
    video = StubLandmarker([_result([])] * 4)
    low = StubLandmarker([_result([]), _result([]), _result([]),
                          _result([body(centre=(0.5, 0.5))])], mode="image")
    detector = make_detector(video=video, scans={0.3: StubLandmarker([_result([])] * 4, "image"),
                                                 0.2: low})
    detector._strips = [(0.0, 0.0, 0.5, 1.0)]
    detector._far = False

    persons = []
    for index in range(1, 7):
        persons = detector.detect(np.zeros((480, 640, 3), np.uint8), index)
        if persons:
            break
    assert len(persons) == 1, "the left strip should have found the body within a few frames"
    assert detector.last_pass == "left edge"
    # a body in the middle of the left half lands around x = 0.25 of the frame
    assert 0.15 < persons[0].hip_centre()[0] < 0.35


def test_the_widening_passes_take_turns_instead_of_all_running_in_one_frame():
    # one extra scan per frame keeps a weak machine's frame rate usable
    video = StubLandmarker([_result([])] * 8)
    empty = StubLandmarker([_result([])] * 8, mode="image")
    detector = make_detector(video=video, scans={0.3: empty, 0.2: empty})
    detector._strips = [(0.0, 0.0, 0.5, 1.0), (0.5, 0.0, 1.0, 1.0)]
    detector._max_fallbacks = 1
    detector._far = False

    for index in range(1, 6):
        before = empty.calls
        detector.detect(np.zeros((480, 640, 3), np.uint8), index)
        assert empty.calls - before <= 1, "at most one extra scan in a single frame"
        assert detector.last_pass == "nothing"


def test_the_far_pass_crops_the_lower_middle_and_maps_the_body_back():
    # a person small in the picture is found in a tight crop of the lower middle
    video = StubLandmarker([_result([])] * 3)
    scan = StubLandmarker([_result([]), _result([]), _result([body(centre=(0.5, 0.6))])],
                          mode="image")
    detector = make_detector(video=video, scans={0.3: StubLandmarker([_result([])] * 3, "image"),
                                                 0.2: scan})
    detector.settings = dict(SETTINGS)
    detector.settings["edge_scan"] = False
    detector._strips = []
    detector._far = True
    detector._far_boxes = [(0.33, 0.2, 0.67, 1.0)]
    detector._levels = [0.5, 0.3, 0.2]

    persons = []
    for index in range(1, 6):
        persons = detector.detect(np.zeros((480, 640, 3), np.uint8), index)
        if persons:
            break
    assert len(persons) == 1, "the far crop should have found the body"
    assert detector.last_pass == "far"
    # the crop starts at x = 0.33 of the frame and is 0.34 wide, so a body in
    # the middle of the crop lands near the middle of the frame
    assert 0.4 < persons[0].hip_centre()[0] < 0.6


def test_nobody_anywhere_is_reported_as_nothing():
    detector = make_detector(video=StubLandmarker([_result([])]))
    detector._scans = {0.3: StubLandmarker([], "image"), 0.2: StubLandmarker([], "image")}
    persons = detector.detect(np.zeros((480, 640, 3), np.uint8), 2)
    assert persons == []
    assert detector.last_pass == "nothing"


def test_a_body_with_too_few_visible_points_is_not_a_person():
    hidden = [(0.5, 0.5, 0.1)] * 33
    detector = make_detector(video=StubLandmarker([_result([hidden])]))
    persons = detector.detect(np.zeros((480, 640, 3), np.uint8), 1)
    assert persons == [], "one faint joint is not a person"


def test_one_body_reported_twice_is_counted_once():
    # MediaPipe sometimes reports the same person twice in one frame
    twice = StubLandmarker([_result([body(centre=(0.5, 0.5)), body(centre=(0.505, 0.503))])])
    detector = make_detector(video=twice)
    persons = detector.detect(np.zeros((480, 640, 3), np.uint8), 1)
    assert len(persons) == 1, f"one body must not become {len(persons)} people"


def test_two_people_standing_next_to_each_other_stay_two():
    together = StubLandmarker([_result([body(centre=(0.35, 0.5)), body(centre=(0.65, 0.5))])])
    detector = make_detector(video=together)
    persons = detector.detect(np.zeros((480, 640, 3), np.uint8), 1)
    assert len(persons) == 2


def test_the_pose_landmarker_imports_without_matplotlib():
    """The Windows build leaves matplotlib out, so the import must survive it.

    The test job installs no MediaPipe (the tests fake it), so the proof only
    runs where the real package is present; the frozen exe's own self-test
    covers it on Windows either way.
    """
    import importlib.util
    import subprocess
    import sys
    from pathlib import Path

    try:
        spec = importlib.util.find_spec("mediapipe")
    except (ImportError, ValueError):
        spec = None          # the tests' stand-in module has no spec
    if spec is None:
        return

    root = Path(__file__).resolve().parents[1]
    script = (
        "import sys\n"
        "class Blocker:\n"
        "    def find_module(self, name, path=None):\n"
        "        if name == 'matplotlib' or name.startswith('matplotlib.'):\n"
        "            return self\n"
        "    def load_module(self, name):\n"
        "        raise ImportError('blocked')\n"
        "sys.meta_path.insert(0, Blocker())\n"
        f"sys.path.insert(0, {str(root)!r})\n"
        "from bd.pose import ensure_matplotlib\n"
        "ensure_matplotlib()\n"
        "from mediapipe.tasks.python import vision\n"
        "print(vision.PoseLandmarker.__name__)\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, result.stderr[-800:]
    assert "PoseLandmarker" in result.stdout
