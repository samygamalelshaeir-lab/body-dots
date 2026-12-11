"""The measurements: geometry, calibration, and the ranges with their sources."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bd import config  # noqa: E402
from bd.measure import (SOURCES, angle_at, bmi, bmi_category, calibrate, can_measure,  # noqa: E402
                        height_cm_from, measure, tilt_from_horizontal)
from tests.fakes import person  # noqa: E402

SETTINGS = dict(config.DEFAULTS)
FRAME = (1280, 720)


def test_a_right_angle_reads_ninety():
    assert abs(angle_at((0, 0), (0, 1), (1, 1)) - 90.0) < 1e-6


def test_a_straight_line_reads_one_hundred_eighty():
    assert abs(angle_at((0, 0), (0, 1), (0, 2)) - 180.0) < 1e-6


def test_level_shoulders_read_as_no_tilt():
    level = [(0.4, 0.4, 0.9), (0.6, 0.4, 0.9)]
    assert tilt_from_horizontal(level[0], level[1]) < 1e-6


def test_a_body_with_hidden_ankles_is_not_measured_and_says_why():
    hidden = person(missing=(27, 28))
    ok, reason = can_measure(hidden)
    assert ok is False
    assert "الرجلين" in reason, reason


def test_a_full_body_can_be_measured():
    ok, reason = can_measure(person())
    assert ok is True and reason == ""


def test_calibration_round_trips_to_the_same_height():
    body = person()
    cm_per_px = calibrate(body, FRAME[1], 175.0)
    assert cm_per_px > 0
    assert abs(height_cm_from(body, FRAME[1], cm_per_px) - 175.0) < 0.01


def test_bmi_and_its_categories_follow_the_who_cut_offs():
    assert bmi(70, 175) is not None
    assert bmi_category(17.0) == "نقص في الوزن"
    assert bmi_category(22.0) == "وزن طبيعي"
    assert bmi_category(27.0) == "زيادة في الوزن"
    assert bmi_category(33.0) == "سمنة"


def test_without_calibration_no_centimetres_are_invented():
    result = measure(person(), FRAME, profile={"weight_kg": 78.0})
    assert result.height_cm is None
    height = result.get("height")
    assert height is not None and height.value is None
    assert "معايرة" in (height.note + height.normal_text)


def test_a_measurement_carries_its_range_and_its_source():
    result = measure(person(), FRAME, profile={"weight_kg": 78.0})
    shoulders = result.get("shoulder_tilt")
    assert shoulders is not None
    assert shoulders.normal_text and shoulders.source()[0] and shoulders.source()[1].startswith("http")
    assert shoulders.in_range() is not None
    for metric in result.metrics:
        if metric.source_key:
            assert metric.source_key in SOURCES


def test_bmi_is_computed_once_height_is_calibrated_and_weight_is_typed():
    body = person()
    cm_per_px = calibrate(body, FRAME[1], 175.0)
    result = measure(body, FRAME, profile={"weight_kg": 78.0, "cm_per_px": cm_per_px})
    assert result.bmi is not None and 24 < result.bmi < 27
    bmi_row = result.get("bmi")
    assert bmi_row is not None and bmi_row.source()[1].startswith("https://www.who.int")


def test_arm_span_is_only_reported_when_the_arms_are_out():
    body = person()                       # arms down, as fakes.body() builds them
    assert measure(body, FRAME, profile={}).get("arm_span_ratio").value is None
