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
from tests.fakes import person, side_person  # noqa: E402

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


def _body_mask():
    """A stand-in silhouette: wide shoulders, narrower waist, then hips."""
    import numpy as np

    mask = np.zeros((720, 1280), dtype="float32")
    mask[40:160, 600:680] = 1.0        # head
    mask[160:320, 490:790] = 1.0       # shoulders, 300 px wide
    mask[320:420, 540:740] = 1.0       # waist, 200 px
    mask[420:560, 510:770] = 1.0       # hips, 260 px
    mask[560:700, 520:620] = 1.0       # legs
    mask[560:700, 660:760] = 1.0
    return mask


def _body_with_landmarks_on_the_mask():
    from bd.pose import Person

    points = [(0.5, 0.5, 0.9)] * 33
    points[7] = points[8] = (0.5, 0.08, 0.9)      # ears
    points[11] = (0.44, 0.25, 0.9)                # shoulders
    points[12] = (0.56, 0.25, 0.9)
    points[23] = (0.46, 0.62, 0.9)                # hips
    points[24] = (0.54, 0.62, 0.9)
    points[27] = (0.47, 0.93, 0.9)                # ankles
    points[28] = (0.53, 0.93, 0.9)
    points[25] = (0.47, 0.78, 0.9)                # knees
    points[26] = (0.53, 0.78, 0.9)
    points[13] = (0.42, 0.42, 0.9)                # elbows
    points[14] = (0.58, 0.42, 0.9)
    points[15] = (0.42, 0.58, 0.9)                # wrists
    points[16] = (0.58, 0.58, 0.9)
    return Person(points, 0.9, 11, "measure")


def test_the_silhouette_measures_widths_at_the_right_levels():
    from bd.measure import silhouette_shape

    shape = silhouette_shape(_body_mask(), _body_with_landmarks_on_the_mask(), FRAME)
    assert abs(shape["shoulder_px"] - 300) <= 2, shape
    assert abs(shape["hip_px"] - 260) <= 2, shape
    assert abs(shape["waist_px"] - 200) <= 2, shape
    assert shape["body_height_px"] > 600


def test_the_shape_sentence_describes_without_judging():
    from bd.measure import shape_sentence

    assert shape_sentence(300, 260) == "الكتفين أعرض من الحوض"
    assert shape_sentence(250, 300) == "الحوض أعرض من الكتفين"
    assert shape_sentence(280, 275) == "عرض الكتفين والحوض متقارب"


def test_a_measurement_with_a_mask_carries_the_silhouette_and_a_sentence():
    result = measure(_body_with_landmarks_on_the_mask(), FRAME, profile={}, mask=_body_mask())
    shoulder = result.get("silhouette_shoulder")
    assert shoulder is not None and shoulder.value and 0.3 < shoulder.value < 0.5
    assert result.shape_note == "الكتفين أعرض من الحوض"


def test_without_a_mask_the_silhouette_row_says_what_is_missing():
    result = measure(person(), FRAME, profile={})
    row = result.get("silhouette_shoulder")
    assert row is not None and row.value is None
    assert "الجسم كله" in row.note


def _side_body(angle_deg: float):
    """A body turned sideways, with the ear at a known angle above the shoulder.

    Built in pixels and then normalised, because the frame is wider than it is
    tall and an angle in fractions is not the angle on screen.
    """
    import math

    from bd.pose import Person

    width_px, height_px = FRAME
    points = [(0.5, 0.5, 0.9)] * 33

    def frac(x_px: float, y_px: float) -> tuple[float, float, float]:
        return (x_px / width_px, y_px / height_px, 0.9)

    shoulder = (0.50 * width_px, 0.30 * height_px)
    reach = 0.20 * height_px
    ear = (shoulder[0] - reach * math.cos(math.radians(angle_deg)),
           shoulder[1] - reach * math.sin(math.radians(angle_deg)))
    points[11] = frac(*shoulder)
    points[12] = frac(shoulder[0] + 0.02 * width_px, shoulder[1])   # narrow: sideways
    points[7] = frac(*ear)
    points[8] = frac(ear[0] - 0.01 * width_px, ear[1])
    points[23] = frac(0.50 * width_px, 0.62 * height_px)
    points[24] = frac(0.52 * width_px, 0.62 * height_px)
    points[27] = frac(0.50 * width_px, 0.93 * height_px)
    points[28] = frac(0.52 * width_px, 0.93 * height_px)
    return Person(points, 0.9, 11, "measure")


def test_the_side_view_angle_matches_the_geometry():
    from bd.measure import head_forward_angle

    for expected in (40.0, 55.0, 70.0):
        got = head_forward_angle(_side_body(expected), FRAME)
        assert got is not None and abs(got - expected) < 2.0, (expected, got)


def test_a_body_facing_the_camera_has_no_side_reading():
    from bd.measure import head_forward_angle

    facing = person()                 # ears above the shoulders, no sideways reach
    assert head_forward_angle(facing, FRAME) is None


def test_the_side_reading_carries_its_published_cut_off_and_says_what_to_do():
    from bd.measure import measure_side

    result = measure_side(_side_body(42.0), FRAME)
    row = result.get("cva")
    assert row is not None and row.value is not None
    assert row.normal_low == 50.0
    assert "CVA" in row.source()[0] or "الرقبة" in row.source()[0]
    assert row.in_range() is False
    missing = measure_side(person(), FRAME)
    assert missing.get("cva").value is None
    assert "بجنبك" in missing.notes[0] or "لف جسمك" in missing.notes[0]


def test_a_side_reading_is_merged_into_a_front_report_only_once():
    from bd.measure import merge_side, measure_side

    front = measure(person(), FRAME, profile={"weight_kg": 70.0, "cm_per_px": 0.4})
    side = measure_side(side_person(), FRAME)
    keys_before = [metric.key for metric in front.metrics]
    merge_side(front, side.metrics)
    merge_side(front, side.metrics)
    keys_after = [metric.key for metric in front.metrics]
    assert keys_after.count("cva") == 1, f"the side reading must appear once: {keys_after}"
    assert keys_after[:len(keys_before)] == keys_before, "the front rows must keep their order"


def test_a_line_reads_the_same_whichever_way_it_was_drawn():
    """A shoulder line from right to left is not a 167 degree tilt."""
    from bd.measure import tilt_from_horizontal, tilt_from_vertical
    left_to_right = tilt_from_horizontal((0, 0), (100, 23))       # ~13 degrees
    right_to_left = tilt_from_horizontal((100, 23), (0, 0))       # same line
    assert abs(left_to_right - 12.95) < 0.1, left_to_right
    assert abs(right_to_left - left_to_right) < 1e-6, (left_to_right, right_to_left)
    assert tilt_from_horizontal((0, 0), (100, 0)) == 0.0
    assert abs(tilt_from_vertical((0, 100), (0, 0))) < 1e-6
    assert abs(tilt_from_vertical((0, 100), (20, 0)) - 11.31) < 0.1


def test_a_number_inside_the_error_of_the_edge_is_not_called_out_of_range():
    """A knee at 174 degrees with 2 degrees of camera error is at the limit, not outside."""
    from bd.measure import Metric
    knee = Metric("knee", "زاوية الركبة", 174.0, "درجة", normal_low=175.0, normal_high=180.0,
                  normal_text="من 175 لـ 180", decimals=0, error=2.0)
    assert knee.verdict() == "border"
    assert knee.status_ar() == "على الحد"
    knee.value = 171.0                       # further out than the error
    assert knee.verdict() == "out"
    assert knee.status_ar() == "برا المدى"
    knee.value = 177.0
    assert knee.verdict() == "in"
    assert knee.status_ar() == "داخل المدى"
    no_error = Metric("knee", "زاوية الركبة", 174.0, "درجة", normal_low=175.0,
                      normal_high=180.0, normal_text="من 175 لـ 180", decimals=0)
    assert no_error.verdict() == "out"       # no stated error, so the range decides
    assert Metric("x", "بلا مدى", 3.0, "×").verdict() is None
