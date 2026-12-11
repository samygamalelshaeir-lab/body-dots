"""The PDF report, in Arabic.

Every number is printed next to the range it is compared with and the source of
that range, and the last page says plainly that this is not a medical device and
not a diagnosis.
"""

from __future__ import annotations

import time
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .assets import asset_path
from . import measure
from .measure import Measurement, bmi_category as _bmi_category
from .render import FONT_NAME

PAGE_W, PAGE_H = A4
MARGIN = 18 * mm
NOT_MEDICAL = ("التقرير ده مش جهاز طبي ومش تشخيص. الأرقام محسوبة من صورة كاميرا ويب، "
               "وفيها نسبة خطأ، ومش بديل عن كشف عند دكتور.")
TITLE = "تقرير قياسات الجسم"
FONT = "BodyDotsArabic"


def _register_font() -> str:
    if FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT, str(asset_path(FONT_NAME))))
    return FONT


def _ltr(text: str) -> str:
    """Wrap a date, a number or a link so it is not reordered inside Arabic."""
    return "\u202A" + text + "\u202C"


def _shape(text: str) -> str:
    """Arabic for a PDF: join the letters and order them right to left."""
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display

        return get_display(arabic_reshaper.reshape(text), base_dir="R")
    except Exception:
        return text


class _Writer:
    """A very small right-to-left page writer: title, lines, a table, wrapping."""

    def __init__(self, path: Path) -> None:
        self.pdf = canvas.Canvas(str(path), pagesize=A4)
        self.font = _register_font()
        self.y = PAGE_H - MARGIN

    def _wrap(self, text: str, size: float, width: float) -> list[str]:
        words = text.split()
        lines, current = [], ""
        for word in words:
            trial = f"{current} {word}".strip()
            if pdfmetrics.stringWidth(_shape(trial), self.font, size) <= width:
                current = trial
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines or [""]

    def line(self, text: str, size: float = 11, gap: float = 6, colour=(0.1, 0.1, 0.12),
             bold: bool = False) -> None:
        width = PAGE_W - 2 * MARGIN
        for part in self._wrap(text, size, width):
            if self.y < MARGIN + 20 * mm:
                self.new_page()
            self.pdf.setFont(self.font, size + (1 if bold else 0))
            self.pdf.setFillColorRGB(*colour)
            self.pdf.drawRightString(PAGE_W - MARGIN, self.y, _shape(part))
            self.y -= (size + gap)

    def space(self, points: float = 8) -> None:
        self.y -= points

    def rule(self) -> None:
        self.pdf.setStrokeColorRGB(0.8, 0.8, 0.82)
        self.pdf.line(MARGIN, self.y, PAGE_W - MARGIN, self.y)
        self.y -= 6

    def table_row(self, cells: list[str], size: float = 9, bold: bool = False,
                  colour=(0.1, 0.1, 0.12)) -> None:
        """One row, right to left: name, value, range, status.

        Each cell is wrapped inside its own column and drawn from the column's
        right edge, so nothing spills into the next column or off the page.
        """
        widths = [0.25, 0.15, 0.27, 0.17, 0.16]
        total = PAGE_W - 2 * MARGIN
        columns = []
        right = PAGE_W - MARGIN
        for share in widths:
            width = total * share
            columns.append((right - width, width))
            right -= width

        wrapped = []
        for cell, (_, width) in zip(cells, columns):
            wrapped.append(self._wrap(cell or "-", size, width - 6))

        height = max(len(lines) for lines in wrapped) * (size + 4)
        if self.y - height < MARGIN + 26 * mm:
            self.new_page()
        self.pdf.setFont(self.font, size + (1 if bold else 0))
        self.pdf.setFillColorRGB(*colour)
        for lines, (left, width) in zip(wrapped, columns):
            for index, line in enumerate(lines):
                self.pdf.drawRightString(left + width - 3, self.y - index * (size + 4),
                                         _shape(line))
        self.y -= height + 4

    def new_page(self) -> None:
        self.pdf.showPage()
        self.y = PAGE_H - MARGIN

    def footer(self, text: str) -> None:
        """A line at the foot of the page, so the page is not mostly white space."""
        self.pdf.setFont(self.font, 8)
        self.pdf.setFillColorRGB(0.45, 0.45, 0.5)
        self.pdf.drawCentredString(PAGE_W / 2, MARGIN - 6 * mm, _shape(text))

    def finish(self) -> None:
        self.pdf.showPage()
        self.pdf.save()


def build_report(measurement: Measurement, out_path: str | Path,
                 profile: dict | None = None) -> Path:
    """Write the report and return where it landed."""
    profile = profile or {}
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    writer = _Writer(out)

    writer.line(TITLE, size=20, gap=10, bold=True)
    writer.line(_ltr(time.strftime("%Y-%m-%d   %H:%M")), size=10, colour=(0.35, 0.35, 0.4))
    writer.rule()
    writer.space(4)

    if not measurement.calibrated:
        writer.line("الطول مش متعاير، فالأرقام اللي بالسنتمتر والسنتيمتر مش موجودة. "
                    "من الشاشة: اضغط c واكتب طولك مرة واحدة.", size=10,
                    colour=(0.6, 0.25, 0.1))
    if not profile.get("weight_kg"):
        writer.line("الوزن مش مكتوب، فمؤشر كتلة الجسم مش محسوب. من الشاشة: اضغط w واكتب وزنك.",
                    size=10, colour=(0.6, 0.25, 0.1))

    writer.space(6)
    height = measurement.get("height")
    weight = measurement.weight_kg
    writer.line("الطول: " + (height.value_text() if height and height.value else "مش متعاير"),
                size=11, gap=4)
    writer.line("الوزن: " + (f"{weight:.0f} كجم (مكتوب بإيدك)" if weight else "مش مكتوب"),
                size=11, gap=4)
    if measurement.bmi:
        writer.line(f"مؤشر كتلة الجسم: {measurement.bmi:.1f} — {_bmi_category(measurement.bmi)}",
                    size=11, gap=8)
    writer.space(4)
    writer.line("القياسات", size=14, gap=8, bold=True)
    writer.table_row(["القياس", "القيمة", "المدى المنشور", "الحالة", "الثقة"], bold=True)
    writer.rule()
    for metric in measurement.metrics:
        if metric.key == "bmi":
            continue                      # it is already in the summary above
        colour = {"in": (0.1, 0.45, 0.2), "border": (0.72, 0.48, 0.05),
                  "out": (0.65, 0.2, 0.1)}.get(metric.verdict(), (0.1, 0.1, 0.12))
        writer.table_row([metric.name, metric.value_text(), metric.normal_text or "-",
                          metric.status_ar(), metric.confidence or "-"], colour=colour)
    writer.line(measure.CONFIDENCE_LEGEND, size=8, gap=16, colour=(0.35, 0.35, 0.4))
    if measurement.shape_note:
        writer.line(f"الشكل العام من حدود الجسم: {measurement.shape_note}", size=10, gap=6)
    writer.space(8)

    writer.line("لو رقم طلع برا المدى", size=14, gap=8, bold=True)
    for note in (
        "برا المدى معناه إن الرقم مختلف عن المدى المنشور، ومش معناه إن فيه مرض.",
        "ولو الحالة «على الحد»، فالرقم برا المدى بفرق أصغر من خطأ القياس نفسه، فمش ممكن نأكد إنه برا المدى.",
        "لو الرقم برا المدى بشكل واضح، أو معاه ألم أو إحساس بعدم الراحة، اعرض التقرير ده على دكتور أو أخصائي علاج طبيعي.",
        "البرنامج مش بيشخّص ومش بيقول نسبة خطر، وبيسيب القرار لحد مختص شافك.",
    ):
        writer.line(note, size=10, gap=7)
    writer.space(8)
    methods = [m for m in measurement.metrics if m.method]
    if methods:
        # page two starts here: the numbers and the table stay on page one, the
        # method of every number and the notes share the pages after it, so no
        # sheet is left mostly empty
        writer.new_page()
        writer.line("إزاي اتقاست كل حاجة", size=14, gap=8, bold=True)
        # one line per method, with the measurements that use it, so four
        # silhouette rows do not repeat the same sentence four times
        grouped: dict[str, list] = {}
        for metric in methods:
            grouped.setdefault(metric.method, []).append(metric)
        for method, metrics in grouped.items():
            names = "، ".join(metric.name for metric in metrics)
            writer.line(f"{names}: {method}", size=9, gap=5)
            notes = []
            for metric in metrics:
                if metric.note and metric.note not in notes:
                    notes.append(metric.note)
            for note in notes:
                writer.line(note, size=9, gap=9, colour=(0.35, 0.35, 0.4))
        writer.space(4)

    sources = {}
    for metric in measurement.metrics:
        name, url = metric.source()
        if name:
            sources[name] = url
    # the sources and the notes get a page of their own, so neither page is a
    # half-empty sheet
    writer.space(6)
    writer.line("ملاحظات مهمة", size=14, gap=8, bold=True)
    writer.line(measure.ANGLE_NOTE, size=9, gap=6, colour=(0.35, 0.35, 0.4))
    for note in (
        "الأرقام محسوبة من صورة كاميرا ويب، ففيها نسبة خطأ. الطول وحده تقديري، بزيادة أو نقص حوالي 3 سم.",
        "الوزن مكتوب بإيدك، والكاميرا مش بتقيسه. والشكل من حدود الجسم مش نسبة دهون.",
        "نفس الشخص ممكن يطلع أرقام مختلفة شوية من مرة لمرة، حسب الوقفة والهدوم والإضاءة والمسافة من الكاميرا.",
        "أفضل نتيجة بتطلع وانت واقف مستقيم، جسمك كله في الكادر، وإيديك على جنبك.",
    ):
        writer.line(note, size=10, gap=7)
    writer.space(8)

    writer.line("إزاي تقرا الجدول", size=14, gap=8, bold=True)
    for column, meaning in (
        ("القياس", "اسم الحاجة اللي اتقاست، زي ميل الكتفين أو مؤشر كتلة الجسم."),
        ("القيمة", "الرقم اللي طلع من صورتك، بالوحدة المكتوبة جنبه."),
        ("المدى المنشور", "الرقم اللي بنقارن بيه، ومصدره مكتوب تحت في المصادر."),
        ("الحالة", "داخل المدى أو برا المدى. والشرطة معناها إن مفيش مدى منشور للمقارنة."),
        ("على الحد", "الرقم برا المدى بالحاجة البسيطة، لكن الفرق أصغر من نسبة الخطأ في القياس، "
                     "فمش ممكن نقول إنه برا المدى بثقة."),
    ):
        writer.line(f"{column}: {meaning}", size=10, gap=6)
    writer.line("ولو القيمة نفسها شرطة، يعني الحاجة دي مش مقاسة لسه، والسبب مكتوب في "
                "خانة المدى أو في الملاحظة.", size=10, gap=8)
    writer.space(6)



    writer.space(6)
    writer.line("اللي محتاج جهاز تاني", size=14, gap=8, bold=True)
    for line in (
        "الوزن: محتاج ميزان. الكاميرا مش بتقيس وزن، والبرنامج بياخد الرقم اللي بتكتبه بإيدك.",
        "محيط الصدر أو الوسط بالسنتيمتر: محتاج كاميرا عمق أو كاميرتين. كاميرا واحدة "
        "بتديك العرض في الصورة، مش المحيط الحقيقي حوالين الجسم.",
        "وضع الراس لقدام بدقة: محتاج صورة من الجنب (دوس s). من قدام لوحدها الزاوية دي "
        "مش بتتقاس.",
        "الطول من غير معايرة: محتاج حاجة بارتفاع معروف على مسافة معروفة، أو كاميرا عمق. "
        "من غير كده الطول تقديري.",
        "معدل التنفس أو النبض: مش من كاميرا ويب عادية.",
    ):
        writer.line(line, size=9, gap=6, colour=(0.25, 0.25, 0.3))

    writer.new_page()
    writer.line("أسئلة بتتكرر", size=14, gap=8, bold=True)
    for question, answer in (
        ("ليه الطول تقديري ومش رقم مضبوط؟",
         "لأنه محسوب من عدد بكسلات طولك في الصورة بعد ما كتبت طولك مرة واحدة، والكاميرا مش شريط قياس. "
         "الفرق ممكن يوصل لحوالي 3 سم، وبيزيد لو جسمك مش كامل في الكادر أو واقف بعيد."),
        ("ليه الوزن مكتوب بإيدي ومش من الكاميرا؟",
         "مفيش كاميرا ويب تقدر تقيس الوزن. البرنامج بياخد الرقم اللي بتكتبه انت، وبيستخدمه هو والطول "
         "في حساب مؤشر كتلة الجسم بس."),
        ("أعيد القياس إمتى؟",
         "لو حابب تتابع التغيير، قيس في نفس الوقت من اليوم، على نفس المسافة من الكاميرا، وبنفس الوقفة. "
         "القياس مرة واحدة مش بيقول حاجة، اللي بيقول حاجة هو الفرق بين قياسات متكررة."),
        ("الشكل العام اللي مكتوب في التقرير معناه إيه؟",
         "ده وصف لشكل حدود جسمك زي ما الكاميرا شافته، زي الكتف الأعرض من الوسط. مش نسبة دهون، "
         "ومش تقييم لوزنك، ومش تشخيص."),
        ("إيه اللي التطبيق مش بيعمله؟",
         "مش بيشخّص مرض، ومش بيقول نسبة خطر، ومش بيقيس دهون أو كتلة عضل، ومش بيقيس ضغط أو سكر. "
         "لو عندك سؤال طبي، اسأل دكتور."),
    ):
        writer.line(question, size=10, gap=3, bold=True)
        writer.line(answer, size=10, gap=8)
    writer.space(6)

    if sources:
        writer.line("المصادر", size=14, gap=8, bold=True)
        for name, url in sources.items():
            writer.line(f"{name} — {_ltr(url)}", size=8, gap=6, colour=(0.3, 0.3, 0.35))
        writer.space(4)

    writer.space(6)
    writer.rule()
    writer.line(NOT_MEDICAL, size=10, gap=6, colour=(0.55, 0.2, 0.1))
    writer.footer("Body Dots — تقرير القياسات")
    writer.finish()
    return out


def report_name(folder: str | Path | None = None) -> Path:
    """Where a new report goes: next to the app, with the date in the name."""
    base = Path(folder) if folder else Path(asset_path(".")).resolve().parent
    stamp = time.strftime("%Y-%m-%d_%H%M")
    return base / f"body_dots_report_{stamp}.pdf"
