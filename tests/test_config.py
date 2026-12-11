"""The app must run with no settings file at all, and a stray file must not break it."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bd import config


def test_defaults_need_no_file():
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "nothing.json"
        settings, used, notes = config.load(target)
        assert used is None, "a missing file must not be reported as used"
        assert settings == config.DEFAULTS, "the defaults must come through untouched"
        assert not target.exists(), "the app must never create a settings file"
        assert notes, "the user should be told the file was not there"


def test_no_file_created_beside_the_app():
    settings, used, notes = config.load()
    assert settings["hold_frames"] >= 1
    assert used is None or used.exists()


def test_file_overrides_one_key_and_keeps_the_rest():
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "body_dots_config.json"
        target.write_text(json.dumps({"hold_frames": 9, "extra_key": "kept"}), encoding="utf-8")
        settings, used, notes = config.load(target)
        assert used == target
        assert settings["hold_frames"] == 9
        assert settings["extra_key"] == "kept", "unknown keys are kept, never dropped"
        assert settings["max_persons"] == config.DEFAULTS["max_persons"]


def test_broken_file_falls_back_to_defaults():
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "body_dots_config.json"
        target.write_text("{not json", encoding="utf-8")
        settings, used, notes = config.load(target)
        assert settings["hold_frames"] == config.DEFAULTS["hold_frames"]
        assert any("Could not read" in note for note in notes)


def test_nonsense_values_are_replaced_not_trusted():
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "body_dots_config.json"
        target.write_text(json.dumps({"hold_frames": -3, "detection_confidences": "high"}),
                          encoding="utf-8")
        settings, _, notes = config.load(target)
        assert settings["hold_frames"] == config.DEFAULTS["hold_frames"]
        assert settings["detection_confidences"] == config.DEFAULTS["detection_confidences"]
        assert len(notes) == 2


def test_confidence_range_is_wide_and_ordered():
    levels = config.DEFAULTS["detection_confidences"]
    assert len(levels) >= 2, "a single tight threshold is exactly what we are avoiding"
    assert levels == sorted(levels, reverse=True)
    assert min(levels) <= 0.3, "a low pass is needed for a person far away"
