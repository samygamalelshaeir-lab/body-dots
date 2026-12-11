"""The anti-flicker rules: hold a lost body for a few frames, and only say
"nobody" after the frame has really been empty."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bd import config  # noqa: E402
from bd.tracking import PresenceTracker  # noqa: E402
from tests.fakes import person  # noqa: E402

SETTINGS = dict(config.DEFAULTS)


def test_one_person_is_reported_as_one():
    tracker = PresenceTracker(SETTINGS)
    state = tracker.update([person()], 1)
    assert state.in_frame and state.count == 1 and state.held_count == 0


def test_a_lost_body_is_held_for_a_few_frames_then_dropped():
    tracker = PresenceTracker(SETTINGS)
    tracker.update([person()], 1)
    held_frames = 0
    for index in range(SETTINGS["hold_frames"]):
        state = tracker.update([], index + 2)
        assert state.held_count == 1, "the body must stay on screen while it is held"
        assert state.persons[0].held
        held_frames += 1
    state = tracker.update([], 99)
    assert held_frames == SETTINGS["hold_frames"]
    assert state.held_count == 0 and state.persons == []


def test_held_skeleton_fades_but_stays_visible():
    tracker = PresenceTracker(SETTINGS)
    tracker.update([person()], 1)
    first = tracker.update([], 2).persons[0].alpha
    second = tracker.update([], 3).persons[0].alpha
    assert 0 < second < first <= SETTINGS["hold_alpha"]


def test_nobody_shows_only_after_the_release_delay():
    tracker = PresenceTracker(SETTINGS)
    tracker.update([person()], 1)
    for index in range(SETTINGS["exit_frames"] - 1):
        state = tracker.update([], index + 2)
        assert state.in_frame, "the status must not blink off after one empty frame"
    for index in range(SETTINGS["hold_frames"] + SETTINGS["exit_frames"]):
        state = tracker.update([], 50 + index)
    assert not state.in_frame, "after a long empty stretch it must say nobody"
    assert state.count == 0


def test_a_person_walking_keeps_the_same_id():
    tracker = PresenceTracker(SETTINGS)
    ids = []
    for step in range(12):
        centre = (0.2 + 0.05 * step, 0.5)
        state = tracker.update([person(centre=centre)], step + 1)
        ids.append(state.persons[0].person_id)
    assert len(set(ids)) == 1, f"the walker kept changing identity: {ids}"


def test_a_jump_too_far_away_is_a_new_person():
    tracker = PresenceTracker(SETTINGS)
    tracker.update([person(centre=(0.2, 0.5))], 1)
    state = tracker.update([person(centre=(0.8, 0.5))], 2)
    assert len(state.persons) == 2, "a body across the frame is not the same person"


def test_two_people_are_numbered_left_to_right():
    tracker = PresenceTracker(SETTINGS)
    state = tracker.update([person(centre=(0.7, 0.5)), person(centre=(0.3, 0.5))], 1)
    assert [track.person_id for track in state.persons] == [1, 2]
    assert state.count == 2
    assert state.persons[0].hip_centre()[0] < state.persons[1].hip_centre()[0]


def test_a_body_seen_again_stops_being_held():
    tracker = PresenceTracker(SETTINGS)
    tracker.update([person()], 1)
    tracker.update([], 2)
    state = tracker.update([person()], 3)
    assert state.held_count == 0 and state.count == 1
    assert state.persons[0].missing == 0


def test_the_same_body_arriving_twice_is_counted_once():
    from tests.fakes import person

    settings = dict(SETTINGS)
    tracker = PresenceTracker(settings)
    one = person(centre=(0.5, 0.5))
    duplicate = person(centre=(0.502, 0.501))
    state = tracker.update([one, duplicate], 1)
    assert state.count == 1, f"counted {state.count} people"
    assert len(state.persons) == 1
