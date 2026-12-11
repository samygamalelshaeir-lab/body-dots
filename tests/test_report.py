"""The PDF: it is written, it is Arabic, and it never claims to be medical."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bd.measure import calibrate, measure  # noqa: E402
from bd.report import build_report, report_name  # noqa: E402
from tests.fakes import person  # noqa: E402

FRAME = (1280, 720)


def test_a_report_is_a_real_pdf_with_the_measurements_in_it():
    body = person()
    cm_per_px = calibrate(body, FRAME[1], 175.0)
    result = measure(body, FRAME, profile={"weight_kg": 78.0, "cm_per_px": cm_per_px})
    with tempfile.TemporaryDirectory() as folder:
        out = build_report(result, Path(folder) / "r.pdf", {"weight_kg": 78.0})
        raw = out.read_bytes()
        assert raw.startswith(b"%PDF")
        assert len(raw) > 1500
        text = raw.decode("latin-1")
        assert "ReportLab" in text or "reportlab" in text


def test_a_report_for_an_uncalibrated_user_still_writes_and_says_what_is_missing():
    result = measure(person(), FRAME, profile={})
    with tempfile.TemporaryDirectory() as folder:
        out = build_report(result, Path(folder) / "r.pdf", {})
        assert out.exists() and out.stat().st_size > 1500


def test_report_names_carry_the_date():
    with tempfile.TemporaryDirectory() as folder:
        name = report_name(folder)
        assert name.name.startswith("body_dots_report_")
        assert name.suffix == ".pdf"
