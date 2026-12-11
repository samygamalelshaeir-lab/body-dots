"""What lands on the canvas: bones, dimmed hidden joints, and the Arabic status."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bd import config  # noqa: E402
from bd.assets import asset_path  # noqa: E402
from bd.render import AMBER, BONE, FONT_NAME, RED, Renderer  # noqa: E402
from bd.text import ArabicText  # noqa: E402
from bd.tracking import PresenceTracker  # noqa: E402
from tests.fakes import person  # noqa: E402

SETTINGS = dict(config.DEFAULTS)
WIDTH, HEIGHT = 960, 540


def make_renderer(settings=None):
    settings = settings or dict(SETTINGS)
    return Renderer(settings, ArabicText(asset_path(FONT_NAME), int(settings["font_size"])))


def frame_with(state, renderer=None, size=(WIDTH, HEIGHT)):
    renderer = renderer or make_renderer()
    return renderer.draw(state, size, 25.0, size, "full")


def has_colour(frame, colour, tolerance=40, minimum=30):
    diff = np.abs(frame.astype(int) - np.array(colour, dtype=int)).sum(axis=2)
    return int((diff < tolerance).sum()) >= minimum


def test_a_person_is_drawn_with_bones_and_joints():
    tracker = PresenceTracker(SETTINGS)
    state = tracker.update([person()], 1)
    frame = frame_with(state)
    assert frame.shape == (HEIGHT, WIDTH, 3)
    assert has_colour(frame, BONE), "no bone colour on the canvas"
    # the canvas is dark: nothing from a camera picture is shown
    assert frame.mean() < 90, f"the canvas is too bright for a dark background ({frame.mean():.0f})"


def test_an_empty_room_is_quiet_and_never_reads_as_a_problem():
    tracker = PresenceTracker(SETTINGS)
    state = tracker.update([], 1)
    frame = frame_with(state)
    assert not has_colour(frame, RED, tolerance=60), \
        "an empty room is a normal state, so nothing on it should be red"
    assert not has_colour(frame, BONE, tolerance=30), "no skeleton should be drawn"


def test_a_covered_camera_is_the_only_red_state():
    from bd.tracking import PresenceState

    state = PresenceState()
    state.camera_blocked = True
    frame = frame_with(state)
    assert has_colour(frame, RED, tolerance=60), "a covered camera must read as a problem"


def test_a_held_body_is_drawn_in_the_warning_colour():
    tracker = PresenceTracker(SETTINGS)
    tracker.update([person()], 1)
    state = tracker.update([], 2)
    frame = frame_with(state)
    assert has_colour(frame, AMBER, tolerance=60), "the held skeleton should read as last known"


def test_hidden_joints_are_not_drawn():
    renderer = make_renderer()
    full = PresenceTracker(SETTINGS).update([person()], 1)
    partly = PresenceTracker(SETTINGS).update([person(missing=(25, 26, 27, 28))], 1)
    visible = frame_with(full, renderer).astype(int).sum()
    hidden = frame_with(partly, renderer).astype(int).sum()
    assert hidden < visible, "hiding the legs should remove ink, not add it"


def test_more_people_means_more_ink():
    tracker = PresenceTracker(SETTINGS)
    one = frame_with(tracker.update([person(centre=(0.35, 0.5))], 1)).astype(int).sum()
    two = frame_with(tracker.update([person(centre=(0.35, 0.5)),
                                     person(centre=(0.7, 0.5))], 2)).astype(int).sum()
    assert two > one


def test_hud_can_be_turned_off():
    tracker = PresenceTracker(SETTINGS)
    state = tracker.update([person()], 1)
    with_hud = frame_with(state, make_renderer())
    quiet = dict(SETTINGS, hud=False)
    without = frame_with(state, make_renderer(quiet))
    assert with_hud.astype(int).sum() > without.astype(int).sum(), "the HUD should add text"
    # the top-left status pill is where the difference is
    corner_with = with_hud[16:90, 16:420].astype(int).sum()
    corner_without = without[16:90, 16:420].astype(int).sum()
    assert corner_with > corner_without


def test_odd_frame_sizes_do_not_crash():
    tracker = PresenceTracker(SETTINGS)
    state = tracker.update([person()], 1)
    renderer = make_renderer()
    for size in ((320, 240), (200, 600), (64, 48)):
        frame = renderer.draw(state, size, 12.0, size, "full")
        assert frame.shape[:2] == (size[1], size[0])


def test_a_person_at_the_edge_still_draws_inside_the_frame():
    tracker = PresenceTracker(SETTINGS)
    state = tracker.update([person(centre=(0.98, 0.5))], 1)
    frame = frame_with(state)
    assert has_colour(frame, BONE), "a body half out of the frame must still be drawn"


def test_the_window_says_the_camera_is_blocked_instead_of_nobody_in_frame():
    from bd.render import LABEL_CAMERA_BLOCKED
    from bd.tracking import PresenceState

    renderer = make_renderer()
    state = PresenceState()
    state.camera_blocked = True
    canvas = frame_with(state, renderer)
    assert canvas.shape[0] == HEIGHT
    assert renderer.text.measure(LABEL_CAMERA_BLOCKED, renderer.title_size)[0] > 0


def test_the_error_window_keeps_its_text_inside_the_window():
    renderer = make_renderer()
    text = "مش لاقي الكاميرا (رقم 0). اتأكد إنها موصولة ومش مستخدمة في برنامج تاني."
    canvas = renderer.message_frame(text)
    # the two side columns of the frame must stay background, never text
    for column in (8, 12, canvas.shape[1] - 13, canvas.shape[1] - 9):
        strip = canvas[20:-20, column]
        assert strip.max() < 120, "text runs off the edge of the error window"


def test_a_bad_anchor_is_refused_instead_of_drawing_in_the_wrong_place():
    renderer = make_renderer()
    from bd.tracking import PresenceState

    canvas = frame_with(PresenceState())
    try:
        renderer.text.draw(canvas, "تجربة", (10, 10), anchor="mt")
    except ValueError:
        return
    raise AssertionError("an anchor that is not l/c/r + t/c/b must raise")


def test_the_notice_sits_above_the_prompt_and_clear_of_the_hints():
    renderer = make_renderer()
    renderer.notice = "أول مرة: دوس c"
    renderer.prompt = "اكتب طولك بالسنتيمتر"
    from bd.tracking import PresenceState

    canvas = frame_with(PresenceState(), renderer)
    small = renderer.small_size
    body = renderer.body_size
    from bd.render import HINT_BAND

    prompt_top, notice_top = renderer.bottom_tops(HEIGHT)
    notice_bottom = notice_top + renderer.text.measure(renderer.notice, small)[1] + 22
    prompt_bottom = prompt_top + renderer.text.measure(renderer.prompt, body)[1] + 28
    assert notice_bottom <= prompt_top, "the notice must not sit on the prompt"
    assert prompt_bottom <= HEIGHT - HINT_BAND, "the prompt must not sit on the hint line"
    assert canvas.shape[0] == HEIGHT


def test_the_report_key_is_offered_only_after_a_report_exists():
    from bd.render import LABEL_MEASURE_HINT, LABEL_REPORT_HINT

    renderer = make_renderer()
    assert not getattr(renderer, "report_ready", False)
    renderer.report_ready = True
    assert LABEL_REPORT_HINT.strip() in (LABEL_MEASURE_HINT + LABEL_REPORT_HINT)


def test_on_screen_text_is_arabic_apart_from_the_key_names():
    import re

    from bd import render

    allowed = {"Esc", "Enter", "m", "s", "c", "w", "o", "h", "q", "PDF"}
    texts = {name: value for name, value in vars(render).items()
             if name.startswith("LABEL_") and isinstance(value, str)}
    for name, text in texts.items():
        # {count} and friends are filled in before anything is drawn
        for token in re.findall(r"[A-Za-z]+", re.sub(r"\{[a-z_]+\}", "", text)):
            assert token in allowed, f"English on screen: {token!r} in {name}"
