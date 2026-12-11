"""Keeping a walking person on screen.

The detector is not perfectly steady: on some frames it drops a body for a
moment, especially when that body is half behind furniture or leaving the
frame. Drawing exactly what each frame gives would make the skeleton flicker,
so this module adds the two things that stop it:

* a short hold: a body that disappears keeps its last skeleton for a few
  frames, drawn dimmer, and picks up again as the same person when it returns;
* a slow release: the "person in frame" answer only turns off after several
  frames with nobody, so the status does not blink.

Matching is by hip centre, which is stable while a person walks across the
frame even when the arms or legs move a lot.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .config import DEFAULTS
from .pose import Person, same_body


@dataclass
class Tracked:
    """One person, kept between frames."""

    person_id: int
    landmarks: list
    score: float
    visible_core: int
    held: bool = False
    alpha: float = 1.0
    missing: int = 0

    def hip_centre(self) -> tuple[float, float]:
        left = self.landmarks[23]
        right = self.landmarks[24]
        return ((left[0] + right[0]) / 2.0, (left[1] + right[1]) / 2.0)

    def top_point(self) -> tuple[float, float]:
        visible = [point for point in self.landmarks if point[2] >= 0.3] or self.landmarks
        return min(visible, key=lambda point: point[1])[:2]


@dataclass
class PresenceState:
    """What the renderer draws for one frame."""

    persons: list = field(default_factory=list)
    in_frame: bool = False
    count: int = 0            # people actually seen this frame
    held_count: int = 0       # people kept on screen from the last few frames
    best_score: float = 0.0
    missing_streak: int = 0
    camera_blocked: bool = False   # the camera is sending black frames

    def anyone(self) -> bool:
        return bool(self.persons)


def distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


class PresenceTracker:
    def __init__(self, settings: dict | None = None) -> None:
        self.settings = settings or DEFAULTS
        self.hold_frames = int(self.settings["hold_frames"])
        self.hold_alpha = float(self.settings["hold_alpha"])
        self.exit_frames = int(self.settings["exit_frames"])
        self.match_distance = float(self.settings["match_distance"])
        self.core_min = int(self.settings["core_min_visible"])
        self.tracks: list[Tracked] = []
        self._next_id = 1
        self._missing_streak = 0
        self.in_frame = False

    def reset(self) -> None:
        self.tracks.clear()
        self._next_id = 1
        self._missing_streak = 0
        self.in_frame = False

    def update(self, persons: list[Person], frame_index: int | None = None) -> PresenceState:
        matched: list[Tracked] = []
        taken: set[int] = set()

        for person in persons:
            centre = person.hip_centre()
            best_index, best_distance = None, self.match_distance
            for index, track in enumerate(self.tracks):
                if index in taken:
                    continue
                gap = distance(centre, track.hip_centre())
                if gap < best_distance:
                    best_index, best_distance = index, gap
            if best_index is None:
                # a body the tracker was holding is still that person: when the
                # camera moves, the hip jumps further than match_distance, so
                # check the whole box before treating it as someone new
                for index, track in enumerate(self.tracks):
                    if index in taken or not track.held:
                        continue
                    if same_body(Person(track.landmarks, track.score, track.visible_core),
                                 person):
                        best_index = index
                        break
            if best_index is None:
                # a body already matched this frame cannot be a second person:
                # that would draw the same body twice and count it twice
                if any(track.person_id in [kept.person_id for kept in matched]
                       and distance(centre, track.hip_centre()) < self.match_distance
                       for track in matched):
                    continue
                track = Tracked(self._next_id, person.landmarks, person.score,
                                person.visible_core)
                self._next_id += 1
            else:
                taken.add(best_index)
                track = self.tracks[best_index]
                track.landmarks = person.landmarks
                track.score = person.score
                track.visible_core = person.visible_core
                track.held = False
                track.alpha = 1.0
                track.missing = 0
            matched.append(track)

        for index, track in enumerate(self.tracks):
            if index in taken or any(track is kept for kept in matched):
                continue
            track.missing += 1
            if track.missing <= self.hold_frames:
                track.held = True
                # fades out over the hold, so the last known pose reads as "just now"
                track.alpha = self.hold_alpha * (1.0 - (track.missing - 1) / max(1, self.hold_frames))
                matched.append(track)

        # A hold is for a gap where nobody is seen at all. While someone is
        # actually being seen, an old skeleton kept from before would put a
        # second body on screen, so it goes: one person must never look like two.
        if any(not track.held for track in matched):
            matched = [track for track in matched if not track.held]

        self.tracks = sorted(matched, key=lambda item: item.hip_centre()[0])
        for position, track in enumerate(self.tracks, start=1):
            track.person_id = position

        seen = [track for track in self.tracks if not track.held
                and track.visible_core >= self.core_min]
        held = [track for track in self.tracks if track.held]

        if seen:
            self._missing_streak = 0
            self.in_frame = True
        else:
            self._missing_streak += 1
            if self._missing_streak >= self.exit_frames:
                self.in_frame = False

        return PresenceState(
            persons=self.tracks,
            in_frame=self.in_frame,
            count=len(seen),
            held_count=len(held),
            best_score=max([track.score for track in self.tracks], default=0.0),
            missing_streak=self._missing_streak,
        )
