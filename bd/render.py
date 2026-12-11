"""What the window shows: a dark canvas with the people drawn as dots and bones.

The camera picture itself is never shown. Each person becomes a skeleton of
joints joined by bones, brighter where the model is sure of a joint and dimmer
where a joint is hidden behind something, so a body behind a sofa reads as
"there, but partly hidden" instead of a wrong guess.

All Arabic labels are drawn through bd/text.py, because OpenCV cannot draw
Arabic.
"""

from __future__ import annotations

import math

import cv2
from datetime import datetime

import numpy as np

from .assets import asset_path
from .config import DEFAULTS
from .pose import BIG_JOINTS, POSE_CONNECTIONS, SMALL_JOINTS
from .text import ArabicText

BACKGROUND = (13, 15, 19)
GRID = (24, 27, 33)
BONE = (120, 220, 140)
JOINT = (242, 248, 244)
AMBER = (60, 190, 255)
RED = (95, 95, 235)
TEXT = (238, 242, 246)
DIM = (135, 145, 158)
PANEL = (14, 16, 20)

FONT_NAME = "NotoNaskhArabic-Regular.ttf"

#: the Arabic the window shows
LABEL_PERSON_IN = "فيه شخص في الكادر"
LABEL_NOBODY = "مفيش حد في الكادر"
LABEL_COUNT = "الأشخاص: {count}"
LABEL_LAST_KNOWN = "آخر نقطة معروفة"
LABEL_WAITING = "استنى حد يقف قدام الكاميرا"
LABEL_HINT = "Esc للخروج   •   h لإخفاء الشاشة"
LABEL_PERSON = "شخص {number}"
LABEL_CAMERA_BLOCKED = "الكاميرا متغطية — افتح غطا اللابتوب"
LABEL_CAMERA_BLOCKED_HINT = "الكاميرا مش شايفة حاجة، فمفيش حاجة تتشاف"
LABEL_MEASURE_HINT = "m قياس   •   s من الجنب   •   c الطول   •   w الوزن"
LABEL_REPORT_HINT = "   •   o التقرير"


def shade(color: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    """Dim a colour towards the background."""
    factor = max(0.0, min(1.0, float(factor)))
    return tuple(int(max(0, min(255, channel * factor))) for channel in color)


def blend(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, float(t)))
    return tuple(int(round(a[index] * (1.0 - t) + b[index] * t)) for index in range(3))


# the bottom strip of the window that the two hint lines live in
HINT_BAND = 44


def _qr_image(text: str, size: int = 88):
    """A QR code as a BGR image, or None when the optional package is absent.

    Drawn from the matrix rather than through an image library, so it needs
    nothing but the QR encoder itself.
    """
    try:
        import qrcode
    except Exception:
        return None
    try:
        code = qrcode.QRCode(border=1, box_size=1)
        code.add_data(text)
        code.make(fit=True)
        matrix = code.get_matrix()
    except Exception:
        return None
    rows = len(matrix)
    if not rows:
        return None
    cell = max(2, size // rows)
    img = np.zeros((rows * cell, rows * cell, 3), np.uint8)
    img[:] = (255, 255, 255)
    for row, line in enumerate(matrix):
        for col, on in enumerate(line):
            if on:
                img[row * cell:(row + 1) * cell, col * cell:(col + 1) * cell] = (0, 0, 0)
    return img


class Renderer:
    def __init__(self, settings: dict | None = None, text: ArabicText | None = None) -> None:
        self.settings = settings or DEFAULTS
        self.text = text or ArabicText(asset_path(FONT_NAME), int(self.settings["font_size"]))
        self.title_size = int(self.settings.get("title_font_size", 30))
        self.body_size = int(self.settings.get("font_size", 26))
        #: the typing prompt, the short notice and the last measurement, set by the app loop
        self.prompt = ""
        #: what the user is typing, drawn on its own line so it never reads as
        #: part of the Arabic sentence above it
        self.prompt_value = ""
        self.notice = ""
        self.measurement = None
        self.small_size = max(12, int(self.settings.get("font_size", 26) * 0.72))
        self._backgrounds: dict[tuple[int, int], np.ndarray] = {}
        self.hud = bool(self.settings.get("hud", True))

    # -- background --------------------------------------------------------
    def _background(self, width: int, height: int) -> np.ndarray:
        key = (width, height)
        cached = self._backgrounds.get(key)
        if cached is not None:
            return cached

        canvas = np.zeros((height, width, 3), dtype=np.float32)
        for channel in range(3):
            canvas[:, :, channel] = BACKGROUND[channel]
        # a soft glow in the middle, so the skeleton has something to sit on
        ys = np.linspace(-1.0, 1.0, height, dtype=np.float32)[:, None]
        xs = np.linspace(-1.0, 1.0, width, dtype=np.float32)[None, :]
        glow = np.clip(1.0 - (xs ** 2 + (ys * 1.15) ** 2), 0.0, 1.0) ** 1.6
        for channel in range(3):
            canvas[:, :, channel] += glow * (10 + 4 * channel)
        # a faint grid, so distance and position are readable
        step = max(48, min(width, height) // 9)
        for x in range(step, width, step):
            canvas[:, x:x + 1, :] += 5.0
        for y in range(step, height, step):
            canvas[y:y + 1, :, :] += 5.0
        # corners fall away
        vignette = np.clip(1.25 - 0.45 * (xs ** 2 + ys ** 2), 0.0, 1.0)[:, :, None]
        canvas *= vignette

        background = np.clip(canvas, 0, 255).astype(np.uint8)
        if len(self._backgrounds) > 3:
            self._backgrounds.clear()
        self._backgrounds[key] = background
        return background

    # -- pieces ------------------------------------------------------------
    def _panel(self, frame, x: int, y: int, width: int, height: int,
               color=PANEL, alpha: float = 0.72) -> None:
        top, left = max(0, int(y)), max(0, int(x))
        bottom = min(frame.shape[0], int(y + height))
        right = min(frame.shape[1], int(x + width))
        if bottom <= top or right <= left:
            return
        region = frame[top:bottom, left:right]
        patch = np.empty_like(region)
        patch[:] = color
        cv2.addWeighted(region, 1.0 - alpha, patch, alpha, 0, region)

    def _dot(self, frame, x: int, y: int, radius: int, color, thickness: int = -1) -> None:
        cv2.circle(frame, (int(x), int(y)), int(radius), color, thickness, cv2.LINE_AA)

    def _latin(self, frame, text: str, xy: tuple[int, int], scale: float = 0.5,
               color=DIM, thickness: int = 1, anchor: str = "lt") -> None:
        font = cv2.FONT_HERSHEY_SIMPLEX
        (width, height), baseline = cv2.getTextSize(text, font, scale, thickness)
        x, y = xy
        if anchor[0] == "r":
            x -= width
        elif anchor[0] == "c":
            x -= width // 2
        if anchor[1] == "b":
            y -= height + baseline
        elif anchor[1] == "c":
            y += height // 2
        cv2.putText(frame, text, (int(x), int(y)), font, scale, color, thickness, cv2.LINE_AA)

    # -- skeleton ----------------------------------------------------------
    def draw_person(self, frame, track, width: int, height: int) -> None:
        visibility_min = float(self.settings["visibility_min"])
        visibility_strong = float(self.settings["visibility_strong"])
        base = AMBER if track.held else BONE
        joint_base = AMBER if track.held else JOINT

        def strength(visibility: float) -> float:
            span = max(1e-6, visibility_strong - visibility_min)
            fade = (visibility - visibility_min) / span
            return max(0.0, min(1.0, fade)) * float(track.alpha)

        points = [(point[0] * width, point[1] * height, point[2]) for point in track.landmarks]

        for start, end in POSE_CONNECTIONS:
            if start >= len(points) or end >= len(points):
                continue
            ax, ay, av = points[start]
            bx, by, bv = points[end]
            if av < visibility_min or bv < visibility_min:
                continue
            weight = min(strength(av), strength(bv))
            if weight <= 0.02:
                continue
            torso = start in (11, 12, 23, 24) and end in (11, 12, 23, 24)
            cv2.line(frame, (int(ax), int(ay)), (int(bx), int(by)),
                     shade(base, 0.25 + 0.75 * weight), 4 if torso else 2, cv2.LINE_AA)

        for index, (x, y, visibility) in enumerate(points):
            if visibility < visibility_min:
                continue
            weight = strength(visibility)
            if weight <= 0.02:
                continue
            radius = 5 if index in BIG_JOINTS else (2 if index in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10) else 3)
            self._dot(frame, x, y, radius + 1, shade(PANEL, 0.6), -1)
            self._dot(frame, x, y, radius, shade(joint_base, 0.3 + 0.7 * weight), -1)

        # a thin circle for the head, sized from the shoulders
        nose = points[0]
        left_shoulder, right_shoulder = points[11], points[12]
        if nose[2] >= visibility_min and left_shoulder[2] >= visibility_min and right_shoulder[2] >= visibility_min:
            radius = self.head_radius(track, width, height)
            weight = min(strength(nose[2]), strength(left_shoulder[2]))
            self._dot(frame, nose[0], nose[1], radius, shade(base, 0.2 + 0.5 * weight), 1)

    def head_radius(self, track, width: int, height: int) -> int:
        """The ring drawn round the head, from the shoulder width in pixels."""
        points = track.landmarks
        if len(points) < 13:
            return 0
        left, right = points[11], points[12]
        span = math.hypot((left[0] - right[0]) * width, (left[1] - right[1]) * height)
        return max(6, min(int(span * 0.62), int(height * 0.10)))

    def _picture_base(self, picture, width: int, height: int) -> np.ndarray:
        """The camera picture, dimmed, so the dots and bones read on top of it.

        Only used when the person asks for it: the app's own promise is that
        the camera picture is not shown unless it is wanted.
        """
        if picture.shape[1] != width or picture.shape[0] != height:
            picture = cv2.resize(picture, (width, height), interpolation=cv2.INTER_AREA)
        frame = (picture.astype(np.float32) * 0.42).astype(np.uint8)
        return frame

    # -- angles on the body ------------------------------------------------
    def _label(self, frame, text: str, x: float, y: float, colour) -> None:
        """A small dark pill behind a number, so it reads over a busy picture."""
        w, h = self.text.measure(text, self.small_size)
        x, y = int(x), int(y)
        cv2.rectangle(frame, (x - 5, y - 4), (x + w + 5, y + h + 4),
                      shade(PANEL, 0.9), -1, cv2.LINE_AA)
        self.text.draw(frame, text, (x, y), color=colour, anchor="lt", size=self.small_size)

    def draw_angles(self, frame, state, width: int, height: int) -> None:
        """Knee angles and the two posture lines, drawn on the body itself.

        The numbers are computed here, live, from the same landmarks the
        skeleton uses, so what is on screen matches what the report measures.
        """
        if not getattr(self, "show_angles", True):
            return
        tracks = getattr(state, "persons", None) or []
        if not tracks:
            return
        track = tracks[0]
        points = track.landmarks
        if len(points) < 29:
            return
        min_vis = float(self.settings.get("visibility_min", 0.35))

        def px(index):
            x, y, v = points[index]
            return (x * width, y * height), v

        def angle(a, b, c) -> float:
            (ax, ay), (bx, by), (cx, cy) = a, b, c
            v1 = (ax - bx, ay - by)
            v2 = (cx - bx, cy - by)
            n1 = math.hypot(*v1)
            n2 = math.hypot(*v2)
            if n1 < 1e-6 or n2 < 1e-6:
                return 0.0
            cos = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
            return math.degrees(math.acos(cos))

        (lhip, lv1), (rhip, rv1) = px(23), px(24)
        hip_mid = ((lhip[0] + rhip[0]) / 2.0, (lhip[1] + rhip[1]) / 2.0)
        (lxy, lv), (rxy, rv) = px(11), px(12)

        for hip, knee, ankle in ((23, 25, 27), (24, 26, 28)):
            (hxy, hv), (kxy, kv), (axy, av) = px(hip), px(knee), px(ankle)
            if min(hv, kv, av) < min_vis:
                continue
            value = angle(hxy, kxy, axy)
            self._angle_arc(frame, hxy, kxy, axy, shade(AMBER, 0.9))
            # put the number outside the leg, away from the body's centre line
            away = (kxy[0] - hip_mid[0], kxy[1] - hip_mid[1])
            norm = math.hypot(*away) or 1.0
            self._label(frame, f"{value:.0f}°",
                        kxy[0] + away[0] / norm * 42 - 12,
                        kxy[1] + away[1] / norm * 42 - 8,
                        shade(AMBER, 0.95))

        # the shoulder line, with a level reference, so a tilt is visible
        if min(lv, rv) >= min_vis:
            tilt = abs(math.degrees(math.atan2(rxy[1] - lxy[1], rxy[0] - lxy[0])))
            if tilt > 90:                      # the line's other direction
                tilt = 180 - tilt
            level_y = int((lxy[1] + rxy[1]) / 2)
            left_x, right_x = int(min(lxy[0], rxy[0])), int(max(lxy[0], rxy[0]))
            for x in range(left_x, right_x, 14):
                cv2.line(frame, (x, level_y), (min(x + 7, right_x), level_y),
                         shade(BONE, 0.5), 1, cv2.LINE_AA)
            self._label(frame, f"{tilt:.1f}°", right_x + 10, level_y - 12, shade(BONE, 0.85))

        # trunk lean: hip centre to shoulder centre, against vertical
        if min(lv1, rv1, lv, rv) >= min_vis:
            shoulder_mid = ((lxy[0] + rxy[0]) / 2.0, (lxy[1] + rxy[1]) / 2.0)
            lean = abs(math.degrees(math.atan2(shoulder_mid[0] - hip_mid[0],
                                               hip_mid[1] - shoulder_mid[1])))
            self._label(frame, f"{lean:.1f}°",
                        max(shoulder_mid[0], hip_mid[0]) + 16,
                        (shoulder_mid[1] + hip_mid[1]) / 2 - 8, shade(BONE, 0.7))

    def _angle_arc(self, frame, a, b, c, colour) -> None:
        """The smaller arc at the joint, from one limb to the other."""
        start = math.degrees(math.atan2(a[1] - b[1], a[0] - b[0]))
        end = math.degrees(math.atan2(c[1] - b[1], c[0] - b[0]))
        sweep = (end - start + 540.0) % 360.0 - 180.0
        radius = 26
        cv2.ellipse(frame, (int(b[0]), int(b[1])), (radius, radius), 0,
                    start, start + sweep, colour, 2, cv2.LINE_AA)

    # -- frame -------------------------------------------------------------
    def draw(self, state, size: tuple[int, int], fps: float = 0.0,
             resolution: tuple[int, int] | None = None, source: str = "",
             picture=None) -> np.ndarray:
        width, height = int(size[0]), int(size[1])
        if picture is not None:
            frame = self._picture_base(picture, width, height)
        else:
            frame = self._background(width, height).copy()

        for track in state.persons:
            self.draw_person(frame, track, width, height)

        # red is kept for a real problem (a covered camera); an empty room is
        # a normal state, so it gets a quiet border instead
        if getattr(state, "camera_blocked", False):
            border = RED
        elif state.held_count and not state.count:
            border = AMBER
        elif state.in_frame:
            border = BONE
        else:
            border = shade(DIM, 0.45)
        cv2.rectangle(frame, (0, 0), (width - 1, height - 1), border, 3)

        security = getattr(self, "security", None)
        if security is not None and getattr(security, "active", False):
            self.security_panel(frame, width, height, security)
        if state is not None:
            self.draw_angles(frame, state, width, height)
        if self.hud:
            self._draw_hud(frame, state, width, height, fps, resolution, source)
            self._draw_measurement(frame, width, height)
            self._draw_prompt(frame, width, height)
            self._draw_notice(frame, width, height)
        return frame

    def _thumb(self, frame, path, x: int, y: int, width: int, height: int) -> None:
        """One small picture from a saved snapshot, cropped to fill the box."""
        try:
            img = cv2.imread(str(path))
        except Exception:
            img = None
        if img is None:
            return
        h, w = img.shape[:2]
        scale = max(width / w, height / h)
        resized = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))))
        rh, rw = resized.shape[:2]
        left = max(0, (rw - width) // 2)
        top = max(0, (rh - height) // 2)
        frame[y:y + height, x:x + width] = resized[top:top + height, left:left + width]
        cv2.rectangle(frame, (x, y), (x + width, y + height), (90, 96, 104), 1)

    def security_panel(self, frame, width: int, height: int, mode) -> None:
        """The security mode panel: state, last event, disk, phone address, QR.

        Everything a person needs to trust the mode at a glance, on the frame
        itself, so it is visible without opening anything. The box grows with
        the lines it holds, so the sensor line can never sit on the QR.
        """
        sensor_line, sensor_ok = (mode.sensor_status() if hasattr(mode, "sensor_status")
                                  else ("", True))
        clips = len(mode.events)
        total = mode.bytes_used()
        # a couple of short clips are kilobytes, not "0 ميجا"
        size = (f"{total / (1024 * 1024):.0f} ميجا" if total >= 1024 * 1024
                else f"{total / 1024:.0f} كيلو")
        last = ("لسه مفيش" if not mode.last_event_at else
                datetime.fromtimestamp(mode.last_event_at).strftime("%H:%M:%S"))
        camera = "الكاميرا شغالة" if mode.camera_ok else "الكاميرا مش شغالة"
        if getattr(mode, "sleep_blocked", True) is False:
            camera += " · الجهاز ممكن ينام"
        lines = [
            f"آخر حدث: {last}",
            f"مقاطع محفوظة: {clips} · {size}",
            f"بيتحفظ {int(mode.settings['retention_days'])} يوم وبعدها بيتمسح",
            camera,
        ]
        if sensor_line:
            lines.append(sensor_line)
        telegram_line = ""
        if hasattr(mode, "telegram_line"):
            if getattr(mode.alert, "token", "") and hasattr(mode, "kick_telegram"):
                mode.kick_telegram()        # in the background: never block a frame
            telegram_line = mode.telegram_line
        if telegram_line:
            lines.append(telegram_line)
        colours = [(232, 236, 240)] * len(lines)
        if not mode.camera_ok:
            colours[3] = (120, 130, 245)
        if sensor_line and not sensor_ok:
            colours[4] = (120, 130, 245)
        if telegram_line:
            level = getattr(mode, "telegram_level", "off")
            if level == "ok":
                colours[len(lines) - 1] = (126, 224, 129)
            elif level == "waiting":
                colours[len(lines) - 1] = (120, 130, 245)
            else:
                colours[len(lines) - 1] = (150, 156, 164)

        box_w = 372
        top = 46
        line_h = self.small_size + 8
        server_ok = bool(getattr(mode, "server_ok", True))
        sensor_on = bool(getattr(mode, "sensor_enabled", False))
        # three bands: the text, the thumbnails, then either the QR or the
        # reason there is no QR, so nothing is ever drawn over anything else
        thumbs_top = top + (len(lines) - 1) * line_h + self.small_size + 12
        qr_top = thumbs_top + 42 + 14
        qr_h = 92 if server_ok else 0
        hint_h = 0 if not server_ok else (52 if sensor_on else 30)
        box_h = qr_top + max(qr_h, hint_h) + 14
        x = width - box_w - 16
        y = 16
        self._panel(frame, x, y, box_w, box_h, color=(18, 20, 24), alpha=0.84)
        self.text.draw(frame, "وضع الأمان", (x + box_w - 14, y + 10),
                       color=(126, 224, 129), anchor="rt", size=self.title_size)
        for index, line in enumerate(lines):
            self.text.draw(frame, line, (x + box_w - 14, y + top + index * line_h),
                           color=colours[index], anchor="rt", size=self.small_size)
        # thumbnails of the last visits, so the panel shows what was seen
        thumbs = [event.snapshot for event in mode.events if event.snapshot is not None][:3]
        for index, path in enumerate(thumbs):
            self._thumb(frame, path, x + 14 + index * 62, y + thumbs_top, 56, 42)
        if not server_ok:
            # the page and the sensor share one port; if it is taken, say so in
            # plain words instead of showing an address that answers nothing
            busy = (f"الصفحة مش شغالة: البورت {int(mode.settings['port'])} مشغول،",
                    "اقفل البرنامج اللي واخده وشغّل تاني")
            for index, line in enumerate(busy):
                self.text.draw(frame, line, (x + box_w - 14, y + qr_top + 10 + index * line_h),
                               color=(120, 130, 245), anchor="rt", size=self.small_size)
            return
        url = mode.url()
        qr = _qr_image(url, size=92)
        qr_left = x + 14
        if qr is not None:
            qh, qw = qr.shape[:2]
            frame[y + qr_top:y + qr_top + qh, qr_left:qr_left + qw] = qr
            text_x = qr_left + qw + 12
        else:
            text_x = qr_left
        self._latin(frame, url.replace("http://", ""), (text_x, y + qr_top + 26), 0.44,
                    color=(150, 182, 255))
        if sensor_on:
            # the exact address the firmware must post to, taken from the open
            # socket, so it can be copied rather than guessed
            self._latin(frame, mode.sensor_url().replace("http://", ""),
                        (text_x, y + qr_top + 46), 0.42, color=(126, 224, 129))
        self.text.draw(frame, "امسح الكود من تليفونك،", (x + box_w - 14, y + qr_top + 54 + (20 if sensor_on else 0)),
                       color=(160, 168, 176), anchor="rt", size=self.small_size)
        self.text.draw(frame, "على نفس الواي فاي", (x + box_w - 14, y + qr_top + 54 + (20 if sensor_on else 0) + self.small_size + 6),
                       color=(160, 168, 176), anchor="rt", size=self.small_size)

    def message_frame(self, text: str, width: int = 960, height: int = 420,
                      colour=TEXT) -> np.ndarray:
        """A whole frame of Arabic text, for when there is nothing else to show."""
        frame = self._background(width, height).copy()
        cv2.rectangle(frame, (0, 0), (width - 1, height - 1), shade(RED, 0.8), 3)
        max_width = width - 80
        size = self.title_size
        lines = self.wrap(text, size, max_width)
        while size > 16 and max(self.text.measure(line, size)[0] for line in lines) > max_width:
            size -= 2
            lines = self.wrap(text, size, max_width)
        top = height // 2 - (len(lines) * (size + 10)) // 2
        for index, line in enumerate(lines):
            self.text.draw(frame, line, (width // 2, top + index * (size + 10)),
                           colour, anchor="ct", size=size)
        return frame

    def wrap(self, text: str, size: int, max_width: int) -> list[str]:
        """Split Arabic into lines that fit, so nothing runs off the window."""
        words = text.split()
        lines, current = [], ""
        for word in words:
            trial = f"{current} {word}".strip()
            if self.text.measure(trial, size)[0] <= max_width:
                current = trial
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines or [""]

    def _draw_measurement(self, frame, width: int, height: int) -> None:
        """A short panel with the last measurement, and the knee angles on the body."""
        measurement = self.measurement
        if measurement is None:
            return
        rows = []
        height_row = measurement.get("height")
        if height_row is not None and height_row.value:
            rows.append(f"الطول: {height_row.value_text()}")
        if measurement.weight_kg:
            rows.append(f"الوزن: {measurement.weight_kg:.0f} كجم")
        if measurement.bmi:
            rows.append(f"كتلة الجسم: {measurement.bmi:.1f}")
        for metric in measurement.metrics:
            if metric.key == "cva" and metric.value is not None:
                rows.append(f"الراس والرقبة: {metric.value:.0f}°")
        for metric in measurement.metrics:
            if metric.key.startswith("knee_angle") and metric.value is not None:
                side = "شمال" if metric.key.endswith("left") else "يمين"
                rows.append(f"ركبة {side}: {metric.value:.0f}°")
        if not rows:
            return
        widest = max(self.text.measure(row, self.small_size)[0] for row in rows)
        panel_w = widest + 48
        panel_h = len(rows) * (self.small_size + 8) + 20
        notice_top = self.bottom_tops(height)[1]
        floor = notice_top if notice_top is not None else height - HINT_BAND
        top = floor - 12 - panel_h
        self._panel(frame, width - panel_w - 16, top, panel_w, panel_h, alpha=0.8)
        for index, row in enumerate(rows):
            self.text.draw(frame, row, (width - 24, top + 16 + index * (self.small_size + 8)),
                           TEXT, anchor="rt", size=self.small_size)

    def bottom_tops(self, height: int) -> tuple[int | None, int | None]:
        """Where the prompt and the notice go: stacked above the hint line.

        Both panels are measured, so a longer sentence or a bigger font pushes
        the stack up instead of covering the hints.
        """
        prompt_top = None
        notice_top = None
        if self.prompt:
            prompt_top = height - HINT_BAND - 12 - self._prompt_height()
        if self.notice:
            anchor = prompt_top if prompt_top is not None else height - HINT_BAND - 12
            notice_top = anchor - 10 - (self.text.measure(self.notice, self.small_size)[1] + 22)
        return prompt_top, notice_top

    def _prompt_height(self) -> int:
        """The prompt panel: the sentence, and the typed value under it if any."""
        text_h = self.text.measure(self.prompt, self.body_size)[1]
        if not self.prompt_value:
            return text_h + 28
        value_h = self.text.measure(self.prompt_value, self.title_size)[1]
        return text_h + value_h + 34

    def _draw_prompt(self, frame, width: int, height: int) -> None:
        if not self.prompt:
            return
        text_w, text_h = self.text.measure(self.prompt, self.body_size)
        value_w = self.text.measure(self.prompt_value, self.title_size)[0] if self.prompt_value else 0
        panel_w = min(width - 32, max(text_w, value_w) + 44)
        panel_h = self._prompt_height()
        top = self.bottom_tops(height)[0]
        self._panel(frame, (width - panel_w) // 2, top, panel_w, panel_h, alpha=0.9)
        if not self.prompt_value:
            self.text.draw(frame, self.prompt, (width // 2, top + (panel_h) // 2),
                           TEXT, anchor="cc", size=self.body_size)
            return
        self.text.draw(frame, self.prompt, (width // 2, top + 14), TEXT, anchor="ct",
                       size=self.body_size)
        self.text.draw(frame, self.prompt_value, (width // 2, top + 14 + text_h + 6),
                       BONE, anchor="ct", size=self.title_size)

    def _draw_notice(self, frame, width: int, height: int) -> None:
        """A short sentence near the bottom, clear of the body and the hints."""
        if not self.notice:
            return
        text_w, text_h = self.text.measure(self.notice, self.small_size)
        panel_w = min(width - 32, text_w + 36)
        top = self.bottom_tops(height)[1]
        self._panel(frame, (width - panel_w) // 2, top, panel_w, text_h + 22, alpha=0.88)
        self.text.draw(frame, self.notice, (width // 2, top + (text_h + 22) // 2),
                       AMBER, anchor="cc", size=self.small_size)

    def _draw_hud(self, frame, state, width: int, height: int, fps: float,
                  resolution, source: str) -> None:
        # status pill, top left
        if getattr(state, "camera_blocked", False):
            label = LABEL_CAMERA_BLOCKED
            colour = RED
        elif state.in_frame:
            label = LABEL_PERSON_IN
            colour = BONE
        elif state.held_count:
            label = LABEL_LAST_KNOWN
            colour = AMBER
        else:
            label = LABEL_NOBODY
            colour = DIM

        text_width, text_height = self.text.measure(label, self.title_size)
        panel_width = text_width + 54
        panel_height = text_height + 26
        self._panel(frame, 16, 16, panel_width, panel_height, alpha=0.78)
        self._dot(frame, 16 + 22, 16 + panel_height // 2, 7, colour, -1)
        self.text.draw(frame, label, (16 + 40, 16 + panel_height // 2), TEXT,
                       anchor="lc", size=self.title_size)

        # second line: how many people, or a nudge when the frame is empty
        if getattr(state, "camera_blocked", False):
            detail = LABEL_CAMERA_BLOCKED_HINT
        elif state.count > 1:
            detail = LABEL_COUNT.format(count=state.count)
        elif state.count == 1:
            detail = ""
        elif state.held_count:
            detail = LABEL_LAST_KNOWN
        else:
            detail = LABEL_WAITING
        if detail:
            detail_width, _ = self.text.measure(detail, self.small_size)
            detail_top = 16 + panel_height + 10
            self._panel(frame, 16, detail_top, detail_width + 24, 34, alpha=0.6)
            self.text.draw(frame, detail, (28, detail_top + 17), DIM,
                           anchor="lc", size=self.small_size)

        # fps and the camera size. The security panel owns the top right, so
        # while it is up these move to the bottom right instead of printing
        # over its title.
        security_up = bool(getattr(getattr(self, "security", None), "active", False))
        fps_xy = (width - 16, height - 62) if security_up else (width - 16, 16)
        if self.settings.get("show_fps", True):
            self.text.draw(frame, f"{fps:.0f} إطار/ث", fps_xy, DIM, anchor="rt",
                           size=self.small_size)
        if resolution and self.settings.get("show_debug", True) and not security_up:
            self._latin(frame, f"{resolution[0]}x{resolution[1]}", (width - 16, 40), 0.45,
                        shade(DIM, 0.8), 1, "rt")

        # name each person when there is more than one
        if state.count > 1:
            floor = 16 + panel_height + 46          # under the status panel
            for track in state.persons:
                if track.held:
                    continue
                nose = track.landmarks[0]
                cx, cy = int(nose[0] * width), int(nose[1] * height)
                radius = self.head_radius(track, width, height)
                label = LABEL_PERSON.format(number=track.person_id)
                if cy - radius - 10 >= floor:        # room above the head ring
                    self.text.draw(frame, label, (max(20, min(width - 20, cx)),
                                                  cy - radius - 10),
                                   shade(TEXT, 0.85), anchor="cb", size=self.small_size)
                else:                                # no room: beside the ring
                    side = -1 if cx > width // 2 else 1
                    x = cx + side * (radius + 10)
                    self.text.draw(frame, label, (max(24, min(width - 24, x)),
                                                  max(cy, floor)),
                                   shade(TEXT, 0.85),
                                   anchor="rc" if side < 0 else "lc", size=self.small_size)

        # bottom hint
        measure_hint = LABEL_MEASURE_HINT + (LABEL_REPORT_HINT if getattr(self, "report_ready", False) else "")
        self.text.draw(frame, measure_hint, (width - 16, height - 30), DIM, anchor="rc",
                       size=self.small_size)
        hint_width, _ = self.text.measure(LABEL_HINT, self.small_size)
        self._panel(frame, 16, height - 46, hint_width + 24, 32, alpha=0.55)
        self.text.draw(frame, LABEL_HINT, (28, height - 30), DIM, anchor="lc",
                       size=self.small_size)

        if source and self.settings.get("show_debug", True):
            self._latin(frame, source, (width - 16, height - 16), 0.42,
                        shade(DIM, 0.75), 1, "rb")
