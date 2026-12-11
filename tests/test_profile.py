"""What the app remembers between runs."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bd import profile as profile_module  # noqa: E402


def test_a_saved_profile_comes_back_the_same():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "p.json"
        saved = profile_module.save({"height_cm": 175.0, "weight_kg": 78.0, "cm_per_px": 0.57}, path)
        assert saved.exists()
        loaded, _ = profile_module.load(path)
        assert loaded["height_cm"] == 175.0
        assert loaded["weight_kg"] == 78.0
        assert abs(loaded["cm_per_px"] - 0.57) < 1e-9


def test_a_missing_file_is_an_empty_profile_not_an_error():
    with tempfile.TemporaryDirectory() as folder:
        loaded, path = profile_module.load(Path(folder) / "nothing.json")
        assert loaded == {}
        assert not path.exists()


def test_junk_values_are_dropped_rather_than_breaking_the_app():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "p.json"
        path.write_text(json.dumps({"height_cm": "tall", "weight_kg": -3,
                                    "cm_per_px": 0.5, "other": "x"}), encoding="utf-8")
        loaded, _ = profile_module.load(path)
        assert loaded == {"cm_per_px": 0.5}
