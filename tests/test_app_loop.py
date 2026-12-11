"""End-to-end: the real app loop, from camera frames to the window.

Only the camera and MediaPipe are faked, so a frame has to survive the whole
path - read, flip, detect, track, draw, show - before it counts as working.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.fakes import run_app, person  # noqa: E402

ESC = 27


def _quiet(run):
    return run


def test_the_app_runs_draws_frames_and_quits_cleanly():
    with tempfile.TemporaryDirectory() as folder:
        with contextlib.redirect_stdout(io.StringIO()):
            run = run_app([[person()]] * 4, frames=4, argv=["--config", str(Path(folder) / "none.json")])
    assert run.exit_code == 0, f"exit code {run.exit_code}"
    assert len(run.frames) == 4, f"drew {len(run.frames)} frames"
    assert run.capture.released, "the camera must be released"
    assert run.detector.closed, "the model must be closed"


def test_escape_quits_immediately():
    with contextlib.redirect_stdout(io.StringIO()):
        run = run_app([[person()]] * 10, frames=10, keys=[ESC])
    assert run.exit_code == 0
    assert len(run.frames) == 1, "Esc should stop after the frame it was pressed on"


def test_closing_the_window_quits():
    with contextlib.redirect_stdout(io.StringIO()):
        run = run_app([[person()]] * 10, frames=10, window_visible=False)
    assert run.exit_code == 0
    assert len(run.frames) == 1, "a closed window should end the loop at once"


def test_no_camera_is_reported_not_crashed():
    with contextlib.redirect_stdout(io.StringIO()) as output:
        run = run_app([], frames=2, camera_opens=False)
    assert run.exit_code == 1
    assert "camera" in output.getvalue().lower()


def test_an_empty_room_still_draws():
    with contextlib.redirect_stdout(io.StringIO()):
        run = run_app([[]] * 3, frames=3)
    assert run.exit_code == 0
    assert len(run.frames) == 3


def test_a_walker_crossing_the_frame_is_never_dropped():
    script = [[person(centre=(0.15 + 0.05 * step, 0.5))] for step in range(14)]
    script[6] = []  # the model blinks for one frame
    with contextlib.redirect_stdout(io.StringIO()):
        run = run_app(script, frames=14)
    assert run.exit_code == 0
    assert len(run.frames) == 14


def test_self_test_writes_a_report():
    with tempfile.TemporaryDirectory() as folder:
        report = Path(folder) / "report.json"
        with contextlib.redirect_stdout(io.StringIO()):
            run = run_app([], frames=0, argv=["--self-test", "--report", str(report)])
        assert run.exit_code == 0, "the self test must pass"
        data = json.loads(report.read_text(encoding="utf-8"))
        assert data["ok"] is True
        assert data["arabic"] in ("raqm", "reshaper"), data["arabic"]
        assert "font" in data and "frame" in data
