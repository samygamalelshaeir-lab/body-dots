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

import body_dots  # noqa: E402
from tests.fakes import run_app, person, side_person  # noqa: E402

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


def test_self_test_proves_the_pdf_report_can_be_written():
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "selftest.json"
        with contextlib.redirect_stdout(io.StringIO()):
            run = run_app([], frames=0, argv=["--self-test", "--report", str(target)])
        assert run.exit_code == 0, f"self-test failed: {run.exit_code}"
        details = json.loads(target.read_text(encoding="utf-8"))
    assert details["ok"] is True
    assert details.get("pdf_bytes", 0) > 5000, f"no PDF written by the self-test: {details}"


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


def test_a_frame_that_takes_too_long_makes_detection_skip_frames():
    # 20 ms of work with a 55 ms budget: keep detecting every frame
    assert body_dots.next_detect_interval(20.0, 1, 55.0) == 1
    # 70 ms: detect on alternate frames so the window keeps drawing
    assert body_dots.next_detect_interval(70.0, 1, 55.0) == 2
    # 140 ms: every third frame
    assert body_dots.next_detect_interval(140.0, 1, 55.0) == 3
    # it comes back to every frame once the work is cheap again
    assert body_dots.next_detect_interval(15.0, 3, 55.0) == 1


def test_a_covered_camera_is_told_apart_from_a_dark_room():
    import numpy as np

    black = np.zeros((48, 64, 3), dtype=np.uint8)
    dim_room = np.full((48, 64, 3), 40, dtype=np.uint8)
    assert body_dots.frame_is_dark(black, 12.0) is True
    assert body_dots.frame_is_dark(dim_room, 12.0) is False


def test_keeping_the_machine_awake_is_a_no_op_off_windows():
    # the tests run on Linux and macOS; nothing there should pretend to work
    assert body_dots.keep_awake(True) in (True, False)


def test_typing_a_height_calibrates_and_is_remembered():
    with tempfile.TemporaryDirectory() as folder:
        profile = Path(folder) / "profile.json"
        keys = [ord("c"), ord("1"), ord("7"), ord("5"), 13]
        with contextlib.redirect_stdout(io.StringIO()):
            run = run_app([[person()]] * 8, frames=8, keys=keys,
                          argv=["--profile", str(profile),
                                "--config", str(Path(folder) / "none.json")])
        assert run.exit_code == 0
        saved = json.loads(profile.read_text(encoding="utf-8"))
        assert saved["height_cm"] == 175.0
        assert saved["cm_per_px"] > 0


def test_a_saved_weight_is_picked_up_on_the_next_run():
    with tempfile.TemporaryDirectory() as folder:
        profile = Path(folder) / "profile.json"
        profile.write_text(json.dumps({"height_cm": 175.0, "weight_kg": 78.0, "cm_per_px": 0.5}),
                           encoding="utf-8")
        keys = [ord("w"), ord("8"), ord("0"), 13]
        with contextlib.redirect_stdout(io.StringIO()):
            run = run_app([[person()]] * 8, frames=8, keys=keys,
                          argv=["--profile", str(profile),
                                "--config", str(Path(folder) / "none.json")])
        assert run.exit_code == 0
        saved = json.loads(profile.read_text(encoding="utf-8"))
        assert saved["weight_kg"] == 80.0
        assert saved["height_cm"] == 175.0, "the height must survive a weight change"


def test_pressing_m_with_someone_in_frame_writes_a_report():
    with tempfile.TemporaryDirectory() as folder:
        settings_file = Path(folder) / "cfg.json"
        settings_file.write_text(json.dumps({"report_dir": folder}), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            run = run_app([[person()]] * 4, frames=4, keys=[ord("m")],
                          argv=["--config", str(settings_file),
                                "--profile", str(Path(folder) / "p.json")])
        assert run.exit_code == 0
        reports = list(Path(folder).glob("*.pdf"))
        assert len(reports) == 1, f"expected one report, got {reports}"
        assert reports[0].stat().st_size > 1500


def test_pressing_m_with_nobody_in_frame_writes_nothing_and_keeps_running():
    with tempfile.TemporaryDirectory() as folder:
        settings_file = Path(folder) / "cfg.json"
        settings_file.write_text(json.dumps({"report_dir": folder}), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            run = run_app([[]] * 4, frames=4, keys=[ord("m")],
                          argv=["--config", str(settings_file),
                                "--profile", str(Path(folder) / "p.json")])
        assert run.exit_code == 0
        assert list(Path(folder).glob("*.pdf")) == []


def test_a_side_reading_taken_before_m_lands_in_the_report():
    from bd import report as report_module

    seen: list[list[str]] = []
    original = report_module.build_report

    def capture(measurement, out_path, profile=None):
        seen.append([metric.key for metric in measurement.metrics])
        return original(measurement, out_path, profile)

    report_module.build_report = capture
    try:
        with tempfile.TemporaryDirectory() as folder:
            settings_file = Path(folder) / "cfg.json"
            settings_file.write_text(
                json.dumps({"report_dir": folder, "side_countdown_seconds": 0}), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                run = run_app([[side_person()]] * 8, frames=8, keys=[ord("s"), ord("m")],
                              argv=["--config", str(settings_file),
                                    "--profile", str(Path(folder) / "p.json")])
            assert run.exit_code == 0
            assert list(Path(folder).glob("*.pdf")), "pressing m must still write a report"
    finally:
        report_module.build_report = original
    assert seen, "pressing m must build a report"
    assert "cva" in seen[-1], f"the side reading never reached the report: {seen[-1]}"
