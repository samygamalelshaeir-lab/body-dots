"""Measuring a standing body, honestly.

Everything here is geometry on the 33 pose points the app already has. Nothing
is guessed about health: each measurement is a number, the published range it is
compared with, and the source of that range, so a reader can see what is being
claimed and where it comes from.

Two things a camera cannot do, and this module does not pretend otherwise:

* weight - a typed input, never measured from a picture;
* height - needs one calibration by the user, because a webcam has no scale.
  Without calibration the app says so instead of inventing centimetres.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# MediaPipe's 33 points, the ones used here
NOSE = 0
LEFT_EAR, RIGHT_EAR = 7, 8
LEFT_SHOULDER, RIGHT_SHOULDER = 11, 12
LEFT_ELBOW, RIGHT_ELBOW = 13, 14
LEFT_WRIST, RIGHT_WRIST = 15, 16
LEFT_HIP, RIGHT_HIP = 23, 24
LEFT_KNEE, RIGHT_KNEE = 25, 26
LEFT_ANKLE, RIGHT_ANKLE = 27, 28

#: in adults the eyes sit at about this share of standing height; it is the one
#: proportion the calibration leans on, and the report says so
EYE_HEIGHT_OF_STATURE = 0.93

#: below this the app does not measure at all: a body has to be fully in frame
VISIBLE_ENOUGH = 0.55

#: published ranges, each with where it comes from
SOURCES = {
    "who_bmi": ("منظمة الصحة العالمية، تصنيف الوزن حسب مؤشر كتلة الجسم",
                "https://www.who.int/news-room/fact-sheets/detail/obesity-and-overweight"),
    "posture_standard": ("قيم مرجعية لقياسات وضع الجسم العلوي في بالغين أصحاء، Scientific Reports 2023",
                         "https://www.nature.com/articles/s41598-023-27976-8"),
    "leg_length": ("مراجعة طول الساقين عند البالغين، Chiropractic & Osteopathy 2005",
                   "https://pmc.ncbi.nlm.nih.gov/articles/PMC1232860/"),
    "cva": ("زاوية الرأس والرقبة (CVA) عند البالغين، دراسة 2025",
            "https://pmc.ncbi.nlm.nih.gov/articles/PMC11697479/"),
}


@dataclass
class Metric:
    """One number, the range it is compared with, and where the range is from."""

    key: str
    name: str                 # Arabic name, as it appears on screen and in the report
    value: float | None
    unit: str
    normal_low: float | None = None
    normal_high: float | None = None
    normal_text: str = ""     # the range as a reader would say it
    source_key: str = ""
    method: str = ""
    note: str = ""
    decimals: int = 1
    confidence: str = ""      # how much to trust the number, in one short word
    error: float = 0.0        # this measurement's own uncertainty, in its own unit

    def __post_init__(self) -> None:
        if not self.confidence:
            self.confidence = default_confidence(self)

    def in_range(self) -> bool | None:
        if self.value is None or self.normal_low is None and self.normal_high is None:
            return None
        if self.normal_low is not None and self.value < self.normal_low:
            return False
        if self.normal_high is not None and self.value > self.normal_high:
            return False
        return True

    def verdict(self) -> str | None:
        """"in", "border", "out", or None when there is nothing to compare.

        "border" is a value just outside the range but inside the measurement's
        own error: the camera cannot tell it apart from the edge of the range,
        so saying it is out of range would claim more than the number supports.
        """
        inside = self.in_range()
        if inside is None:
            return None
        if inside:
            return "in"
        if not self.error or self.value is None:
            return "out"
        gaps = []
        if self.normal_low is not None and self.value < self.normal_low:
            gaps.append(self.normal_low - self.value)
        if self.normal_high is not None and self.value > self.normal_high:
            gaps.append(self.value - self.normal_high)
        return "border" if gaps and min(gaps) <= self.error else "out"

    def status_ar(self) -> str:
        """One word in the status column, or a dash when there is nothing to compare."""
        verdict = self.verdict()
        if verdict is None:
            return "—"
        return {"in": "داخل المدى", "border": "على الحد", "out": "برا المدى"}[verdict]

    def value_text(self) -> str:
        if self.value is None:
            return "-"
        return f"{self.value:.{self.decimals}f} {self.unit}".strip()

    def source(self) -> tuple[str, str]:
        return SOURCES.get(self.source_key, ("", ""))


#: the three honest levels a number can have, short enough for a column
CONF_TYPED = "مكتوب"
CONF_ESTIMATED = "تقديري"
CONF_POSE = "من الوقفة"
CONF_PICTURE = "من الصورة"

CONFIDENCE_LEGEND = ("الثقة: مكتوب = انت كتبته بإيدك. تقديري = محسوب من الصورة، "
                     "بزيادة أو نقص حوالي 3 سم. من الوقفة = بيتغير مع وضع جسمك ولازم "
                     "تقف مستقيم. من الصورة = من حدود جسمك في الصورة، مش قياس جهاز.")


#: what to keep in mind for every angle read from a webcam
ANGLE_NOTE = ("الكاميرا فيها خطأ حوالي درجتين في الزوايا، فلو الرقم قريب من حد المدى "
              "متعتمدش عليه لوحده.")


def default_confidence(metric) -> str:
    """Which of the three levels this number belongs to, from what it is."""
    if metric.unit == "درجة":
        return CONF_POSE
    if metric.key in ("height", "leg_length_diff"):
        return CONF_ESTIMATED
    return CONF_PICTURE


SHAPE_NO_RANGE = "مفيش مدى منشور"


@dataclass
class Measurement:
    """Everything measured from one standing body."""

    metrics: list = field(default_factory=list)
    height_cm: float | None = None
    weight_kg: float | None = None
    bmi: float | None = None
    notes: list = field(default_factory=list)
    calibrated: bool = False
    shape_note: str = ""      # the outline read as a sentence, never a judgement

    def get(self, key: str) -> Metric | None:
        for metric in self.metrics:
            if metric.key == key:
                return metric
        return None


# -- geometry -------------------------------------------------------------
def angle_at(a, b, c) -> float:
    """The angle at point b, in degrees, between b->a and b->c."""
    ax, ay = a[0] - b[0], a[1] - b[1]
    cx, cy = c[0] - b[0], c[1] - b[1]
    na = math.hypot(ax, ay)
    nc = math.hypot(cx, cy)
    if na < 1e-9 or nc < 1e-9:
        return 0.0
    cosine = max(-1.0, min(1.0, (ax * cx + ay * cy) / (na * nc)))
    return math.degrees(math.acos(cosine))


def tilt_from_horizontal(a, b) -> float:
    """How far the line a-b leans away from horizontal, in degrees.

    A line has no direction, so the answer is always the acute angle: without
    this, a shoulder line drawn right-to-left reads as 167 degrees instead of
    13, and a level pair of shoulders gets flagged as badly tilted.
    """
    dx, dy = b[0] - a[0], b[1] - a[1]
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return 0.0
    angle = abs(math.degrees(math.atan2(dy, dx)))
    return 180.0 - angle if angle > 90.0 else angle


def tilt_from_vertical(a, b) -> float:
    """How far the line a-b leans away from vertical, in degrees.

    The acute angle again: 0 is upright, 90 is flat, and it never reads past 90.
    """
    dx, dy = b[0] - a[0], b[1] - a[1]
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return 0.0
    angle = abs(math.degrees(math.atan2(dy, dx)))
    from_vertical = abs(90.0 - angle)
    return 180.0 - from_vertical if from_vertical > 90.0 else from_vertical


def visible(person, index: int) -> bool:
    return person.landmarks[index][2] >= VISIBLE_ENOUGH


def merge_side(result, side_metrics) -> "Measurement":
    """Add a side-view reading to a front-view result, never twice.

    A side reading is a separate capture, so it is kept out of the front
    measurement until the report is built, and then it goes in once even if the
    user presses m twice.
    """
    if not side_metrics:
        return result
    have = {metric.key for metric in result.metrics}
    for metric in side_metrics:
        if metric.key not in have:
            result.metrics.append(metric)
            have.add(metric.key)
    return result


def can_measure(person) -> tuple[bool, str]:
    """A full standing body, or a plain reason why not."""
    needed = {
        "الراس": (LEFT_EAR, RIGHT_EAR),
        "الكتفين": (LEFT_SHOULDER, RIGHT_SHOULDER),
        "الحوض": (LEFT_HIP, RIGHT_HIP),
        "الرجلين": (LEFT_ANKLE, RIGHT_ANKLE),
    }
    missing = [name for name, points in needed.items() if not all(visible(person, i) for i in points)]
    if missing:
        return False, "مش شايف " + " و".join(missing) + ". ابعد شوية عن الكاميرا وخلي جسمك كله في الكادر."
    return True, ""


def body_span_px(person, frame_height: int) -> float:
    """Ankle to eye in pixels: the span every measurement is scaled from."""
    ankle_y = (person.landmarks[LEFT_ANKLE][1] + person.landmarks[RIGHT_ANKLE][1]) / 2.0
    eye_y = (person.landmarks[LEFT_EAR][1] + person.landmarks[RIGHT_EAR][1]) / 2.0
    return abs(ankle_y - eye_y) * float(frame_height)


def calibrate(person, frame_height: int, height_cm: float) -> float:
    """Centimetres per pixel, from the user's own height, entered once."""
    span = body_span_px(person, frame_height)
    if span < 10 or height_cm <= 0:
        return 0.0
    return (height_cm * EYE_HEIGHT_OF_STATURE) / span


def height_cm_from(person, frame_height: int, cm_per_px: float) -> float | None:
    if cm_per_px <= 0:
        return None
    span = body_span_px(person, frame_height)
    if span < 10:
        return None
    return (span * cm_per_px) / EYE_HEIGHT_OF_STATURE


def bmi(weight_kg: float, height_cm: float) -> float | None:
    if not weight_kg or not height_cm or height_cm <= 0:
        return None
    metres = height_cm / 100.0
    return weight_kg / (metres * metres)


def bmi_category(value: float | None) -> str:
    if value is None:
        return ""
    if value < 18.5:
        return "نقص في الوزن"
    if value < 25.0:
        return "وزن طبيعي"
    if value < 30.0:
        return "زيادة في الوزن"
    return "سمنة"


# -- the measurements -----------------------------------------------------
def silhouette_rows(mask, threshold: float = 0.5) -> list[tuple[int, int, int]]:
    """Every row the body covers, as (y, left x, right x) in pixels."""
    import numpy as np

    array = np.asarray(mask, dtype="float32")
    if array.ndim == 3:
        array = array[:, :, 0]
    rows = array > float(threshold)
    out: list[tuple[int, int, int]] = []
    for y in range(rows.shape[0]):
        xs = np.flatnonzero(rows[y])
        if xs.size:
            out.append((y, int(xs[0]), int(xs[-1])))
    return out


def silhouette_shape(mask, person, frame_size: tuple[int, int]) -> dict:
    """Widths of the body outline at the shoulders, the waist and the hips.

    Everything is returned in pixels; the caller turns it into proportions. The
    outline includes clothes and hair, so it is a shape, never a weight.
    """
    height_px, width_px = int(frame_size[1]), int(frame_size[0])
    rows = silhouette_rows(mask)
    if len(rows) < 20:
        return {}

    by_y = {y: (left, right) for y, left, right in rows}
    top, bottom = rows[0][0], rows[-1][0]
    body_height = float(bottom - top)
    if body_height < 20:
        return {}

    def width_at(y: float) -> float:
        nearest = min(by_y, key=lambda row_y: abs(row_y - y))
        left, right = by_y[nearest]
        return float(right - left)

    def y_of(index: int) -> float:
        return person.landmarks[index][1] * height_px

    shoulder_y = (y_of(LEFT_SHOULDER) + y_of(RIGHT_SHOULDER)) / 2.0
    hip_y = (y_of(LEFT_HIP) + y_of(RIGHT_HIP)) / 2.0
    if not (top < shoulder_y < hip_y < bottom):
        return {}

    # the waist is the narrowest row between the shoulders and the hips
    waist = min((abs(right - left), y) for y, left, right in rows
                if shoulder_y < y < hip_y) if any(shoulder_y < y < hip_y for y, _, _ in rows) else None
    widest = max((right - left, y) for y, left, right in rows)

    return {
        "body_height_px": body_height,
        "shoulder_px": width_at(shoulder_y),
        "hip_px": width_at(hip_y),
        "waist_px": float(waist[0]) if waist else 0.0,
        "widest_px": float(widest[0]),
        "widest_y": widest[1],
        "top_y": top,
        "bottom_y": bottom,
    }


def shape_sentence(shoulder_px: float, hip_px: float) -> str:
    """The outline described in words, with no judgement attached."""
    if hip_px <= 0 or shoulder_px <= 0:
        return ""
    ratio = shoulder_px / hip_px
    if ratio >= 1.05:
        return "الكتفين أعرض من الحوض"
    if ratio <= 0.95:
        return "الحوض أعرض من الكتفين"
    return "عرض الكتفين والحوض متقارب"


def head_forward_angle(person, frame_size: tuple[int, int]) -> float | None:
    """The craniovertebral angle from a side view, in degrees.

    The published measurement uses the tragus of the ear and the C7 vertebra.
    Here the ear and the shoulder point stand in for them, which is why this is
    offered as a side-view reading with its method written next to it, and only
    when the person has actually turned sideways.
    """
    height_px, width_px = int(frame_size[1]), int(frame_size[0])
    # only a body turned sideways has narrow shoulders in the picture; facing
    # the camera the angle would be meaningless, so say there is no reading
    shoulder_width = abs(person.landmarks[LEFT_SHOULDER][0]
                         - person.landmarks[RIGHT_SHOULDER][0]) * width_px
    span = body_span_px(person, height_px)
    if span <= 1 or shoulder_width > 0.22 * span:
        return None
    best = None
    for ear, shoulder in ((LEFT_EAR, LEFT_SHOULDER), (RIGHT_EAR, RIGHT_SHOULDER)):
        if not (visible(person, ear) and visible(person, shoulder)):
            continue
        ex, ey = person.landmarks[ear][0] * width_px, person.landmarks[ear][1] * height_px
        sx, sy = person.landmarks[shoulder][0] * width_px, person.landmarks[shoulder][1] * height_px
        dx = abs(ex - sx)
        dy = sy - ey                      # up is positive
        if dx < 1 or dy < 1:              # facing the camera, not sideways
            continue
        angle = math.degrees(math.atan2(dy, dx))
        score = person.landmarks[ear][2] + person.landmarks[shoulder][2]
        if best is None or score > best[0]:
            best = (score, angle)
    return None if best is None else best[1]


def measure_side(person, frame_size: tuple[int, int]) -> Measurement:
    """The side-view reading on its own: head-forward posture."""
    result = Measurement()
    angle = head_forward_angle(person, frame_size)
    result.metrics.append(Metric(
        "cva", "زاوية الرأس والرقبة (من الجنب)", angle, "درجة",
        normal_low=50.0, normal_high=None, normal_text="50 درجة أو أكتر", decimals=0,
        source_key="cva", error=2.0,
        method=("الزاوية بين خط من الكتف لأذنك والخط الأفقي، من صورة جانبية. "
                "المعتمد في الأبحاث بيستخدم نتوء الأذن وفقرة C7، وهنا بنستخدم نقطة "
                "الأذن والكتف من الموديل."),
        note=("لازم تقف بجنبك للكاميرا. الرقم أقل من 50 درجة يعني الراس مايل قدام، "
              "وده وصف لوضع مش تشخيص."),
    ))
    if angle is None:
        result.notes.append("مش شايف جنبك. لف جسمك 90 درجة ناحية الكاميرا وجرب تاني.")
    return result


def measure(person, frame_size: tuple[int, int], profile: dict | None = None,
            mask=None) -> Measurement:
    """Every measurement for one standing body, with its range and source."""
    profile = profile or {}
    height_px, width_px = int(frame_size[1]), int(frame_size[0])
    ok, reason = can_measure(person)
    result = Measurement(notes=[] if ok else [reason])
    if not ok:
        return result

    cm_per_px = float(profile.get("cm_per_px") or 0.0)
    weight_kg = float(profile.get("weight_kg") or 0.0)
    height_cm = height_cm_from(person, height_px, cm_per_px) if cm_per_px else None
    result.calibrated = bool(cm_per_px)
    result.height_cm = height_cm
    result.weight_kg = weight_kg or None

    def point(index):
        x, y, _ = person.landmarks[index]
        return (x * width_px, y * height_px)

    # shoulder level: a level pair of shoulders is the reference
    shoulder_tilt = tilt_from_horizontal(point(LEFT_SHOULDER), point(RIGHT_SHOULDER))
    result.metrics.append(Metric(
        "shoulder_tilt", "ميل الكتفين", shoulder_tilt, "درجة",
        normal_low=None, normal_high=2.0, normal_text="أقل من 2 درجة",
        source_key="posture_standard", error=2.0,
        method="الزاوية بين خط الكتفين والأفقي، من نقطتي الكتف في الصورة.",
    ))

    # trunk lean: hip centre to shoulder centre, against vertical
    hip_mid = ((point(LEFT_HIP)[0] + point(RIGHT_HIP)[0]) / 2.0,
               (point(LEFT_HIP)[1] + point(RIGHT_HIP)[1]) / 2.0)
    shoulder_mid = ((point(LEFT_SHOULDER)[0] + point(RIGHT_SHOULDER)[0]) / 2.0,
                    (point(LEFT_SHOULDER)[1] + point(RIGHT_SHOULDER)[1]) / 2.0)
    trunk_tilt = tilt_from_vertical(hip_mid, shoulder_mid)
    result.metrics.append(Metric(
        "trunk_tilt", "ميل الجذع", trunk_tilt, "درجة",
        normal_low=None, normal_high=2.0, normal_text="أقل من 2 درجة",
        source_key="posture_standard", error=2.0,
        method="الزاوية بين خط من منتصف الحوض لمنتصف الكتفين والخط الرأسي.",
    ))

    # leg length symmetry: the two ankles, in millimetres
    if cm_per_px:
        leg_diff_mm = abs(point(LEFT_ANKLE)[1] - point(RIGHT_ANKLE)[1]) * cm_per_px * 10.0
        result.metrics.append(Metric(
            "leg_length_diff", "فرق طول الرجلين", leg_diff_mm, "مم",
            normal_low=None, normal_high=20.0, normal_text="حتى 20 مم (المتوسط 5 مم)",
            source_key="leg_length", decimals=0, error=5.0,
            method="فرق ارتفاع الكاحلين في الصورة، محوّل من البكسل بمعايرة الطول.",
            note=("القياس من صورة مش أشعة، فخُد الرقم كمؤشر مش كتشخيص. ولو رجل قدام "
                  "التانية الرقم يطلع أكبر من حقيقته."),
        ))
    else:
        result.metrics.append(Metric(
            "leg_length_diff", "فرق طول الرجلين", None, "مم",
            normal_text="محتاج معايرة الطول الأول",
            source_key="leg_length", decimals=0,
            method="فرق ارتفاع الكاحلين في الصورة، محوّل من البكسل بمعايرة الطول.",
        ))

    # arm span against height: only means something with the arms held out
    arm_span_px = abs(point(LEFT_WRIST)[0] - point(RIGHT_WRIST)[0])
    span_px = body_span_px(person, height_px)
    shoulder_width_px = abs(point(LEFT_SHOULDER)[0] - point(RIGHT_SHOULDER)[0])
    # arms out means the wrists are level with the shoulders, not hanging down
    wrist_y = (point(LEFT_WRIST)[1] + point(RIGHT_WRIST)[1]) / 2.0
    shoulder_y = (point(LEFT_SHOULDER)[1] + point(RIGHT_SHOULDER)[1]) / 2.0
    arms_out = (abs(wrist_y - shoulder_y) < 0.12 * height_px
                and arm_span_px > 1.2 * max(1.0, shoulder_width_px))
    result.metrics.append(Metric(
        "arm_span_ratio", "طول الأطراف بالنسبة للطول",
        (arm_span_px / span_px) if (arms_out and span_px > 1) else None, "×",
        normal_text="مفيش مدى منشور", decimals=2,
        method="المسافة بين الرسغين مقسومة على طول الجسم في الصورة.",
        note=("مد إيديك على الجنبين وانت واقف عشان الرقم ده يبقى له معنى."
              if not arms_out else "بيتأثر بوضع الإيدين، فخليه رقم للاستئناس بس."),
    ))

    # knee angle, each leg: a straight standing leg is close to 180
    for side, (hip, knee, ankle, label) in {
        "left": (LEFT_HIP, LEFT_KNEE, LEFT_ANKLE, "الرجل الشمال"),
        "right": (RIGHT_HIP, RIGHT_KNEE, RIGHT_ANKLE, "الرجل اليمين"),
    }.items():
        angle = angle_at(point(hip), point(knee), point(ankle))
        result.metrics.append(Metric(
            f"knee_angle_{side}", f"زاوية الركبة ({label})", angle, "درجة",
            normal_low=175.0, normal_high=180.0, normal_text="من 175 لـ 180 درجة وانت واقف",
            decimals=0, error=2.0,
            method="الزاوية عند الركبة بين الفخذ والساق.",
            note="لازم تكون واقف مستقيم ومش مايل على رجل واحدة.",
        ))

    # shoulder to hip width: a proportion of shape, not a judgement
    shoulder_width = abs(point(LEFT_SHOULDER)[0] - point(RIGHT_SHOULDER)[0])
    hip_width = abs(point(LEFT_HIP)[0] - point(RIGHT_HIP)[0])
    if hip_width > 1:
        result.metrics.append(Metric(
            "shoulder_hip_ratio", "عرض الكتفين بالنسبة لعرض الحوض", shoulder_width / hip_width, "×",
            normal_text="مفيش مدى منشور", decimals=2,
            method="عرض الكتفين مقسوم على عرض الحوض من نقاط الجسم.",
            note="ده شكل مش وزن، ومش بيتحوّل لأي نسبة دهون.",
        ))

    # height itself, so the report shows where the centimetres came from
    result.metrics.insert(0, Metric(
        "height", "الطول", height_cm, "سم",
        normal_text="مفيش مدى منشور", decimals=1, error=3.0,
        method=("الطول محسوب من المسافة بين الكاحل والعين في الصورة، مضروبة في معايرة "
                "انت عملتها بنفسك مرة واحدة (طولك انت)."),
        note=("من غير المعايرة مفيش سنتيمترات خالص، والبرنامج مبيخمّنش."
              if not height_cm else "دقة تقديرية بزيادة أو نقص 3 سم، لأنها من صورة كاميرا ويب."),
    ))

    # the outline itself, when the app handed a mask over
    if mask is not None:
        shape = silhouette_shape(mask, person, frame_size)
        if shape:
            body_px = shape["body_height_px"]
            for key, name, value in (
                ("silhouette_shoulder", "عرض الكتفين بالنسبة لطول الجسم",
                 shape["shoulder_px"] / body_px),
                ("silhouette_hip", "عرض الحوض بالنسبة لطول الجسم", shape["hip_px"] / body_px),
                ("silhouette_waist", "أضيق عرض عند الوسط بالنسبة لطول الجسم",
                 shape["waist_px"] / body_px),
                ("silhouette_widest", "أعرض جزء في الجسم بالنسبة لطوله",
                 shape["widest_px"] / body_px),
            ):
                result.metrics.append(Metric(
                    key, name, value, "×",
                    normal_text=SHAPE_NO_RANGE, decimals=2,
                    method="عرض حدود الجسم في الصورة عند المستوى ده، مقسوم على طول الجسم في الصورة.",
                    note=("الحدود بتشمل الهدوم والشعر والإيدين لو على الجنب، فده شكل "
                          "مش وزن ومش نسبة دهون."),
                ))
            result.shape_note = shape_sentence(shape["shoulder_px"], shape["hip_px"])
    else:
        result.metrics.append(Metric(
            "silhouette_shoulder", "عرض الكتفين بالنسبة لطول الجسم", None, "×",
            normal_text=SHAPE_NO_RANGE,
            method="عرض حدود الجسم من قناع الفصل (segmentation).",
            note="محتاج صورة فيها الجسم كله عشان الحدود تتقري.",
        ))

    # weight and BMI: typed weight and calibrated height
    if height_cm and weight_kg:
        value = bmi(weight_kg, height_cm)
        result.bmi = value
        result.metrics.insert(0, Metric(
            "bmi", "مؤشر كتلة الجسم", value, "",
            normal_low=18.5, normal_high=24.9, normal_text="من 18.5 لـ 24.9",
            source_key="who_bmi", decimals=1,
            method=f"الوزن اللي كتبته ({weight_kg:.0f} كجم) مقسوم على مربع الطول ({height_cm / 100:.2f} م).",
            note=f"التصنيف: {bmi_category(value)}. الوزن مكتوب بإيدك، مش مقاس بالكاميرا.",
        ))
    else:
        missing = []
        if not height_cm:
            missing.append("الطول (محتاج معايرة)")
        if not weight_kg:
            missing.append("الوزن (اكتبه مرة واحدة)")
        result.metrics.insert(0, Metric(
            "bmi", "مؤشر كتلة الجسم", None, "",
            normal_text="من 18.5 لـ 24.9", source_key="who_bmi",
            method="الوزن المكتوب مقسوم على مربع الطول.",
            note="ناقص: " + " و".join(missing),
        ))

    return result
