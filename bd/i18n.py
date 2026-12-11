"""Console and log messages, in Arabic and English.

The window itself is Arabic (see bd/render.py). These strings are for the
console, the log file and error dialogs, where a Windows terminal may not draw
Arabic, so both languages are always available.
"""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "started": {
        "ar": "بدأنا. الكاميرا شغالة، وأي حد يقف قدام اللاب هيظهر على الشاشة كنقط.",
        "en": "Started. The camera is running; anyone in front of the laptop shows up as dots.",
    },
    "quit": {
        "ar": "سلام.",
        "en": "Bye.",
    },
    "camera_error": {
        "ar": "مش لاقي الكاميرا (رقم {index}). اتأكد إنها موصولة ومش مستخدمة في برنامج تاني.",
        "en": "No camera found at index {index}. Check that it is plugged in and not in use by another app.",
    },
    "camera_busy": {
        "ar": "الكاميرا مفتوحة بس مش بترسل صورة. اقفل زوم أو أي تاب بيستخدم الكاميرا وجرب تاني.",
        "en": "The camera opened but is not sending frames. Close Zoom or any browser tab using the camera and try again.",
    },
    "camera_size": {
        "ar": "حجم صورة الكاميرا: {width}x{height}",
        "en": "Camera frame size: {width}x{height}",
    },
    "missing_dependency": {
        "ar": "ناقص مكتبة: {module}. شغّل: pip install -r requirements.txt",
        "en": "Missing package: {module}. Run: pip install -r requirements.txt",
    },
    "missing_model": {
        "ar": "ملف الموديل مش موجود: {path}",
        "en": "The pose model file is missing: {path}",
    },
    "missing_font": {
        "ar": "ملف الخط العربي مش موجود: {path}",
        "en": "The Arabic font file is missing: {path}",
    },
    "config_note": {
        "ar": "{note}",
        "en": "{note}",
    },
    "hotkey_fallback": {
        "ar": "مفتاح Esc هيشتغل جوه نافذة الكاميرا بس (مقدرتش أعمل اختصار عام).",
        "en": "Esc works inside the camera window only (the global shortcut was not available).",
    },
    "keep_awake": {
        "ar": "التطبيق بيمنع اللاب من النوم وهو شغال، والشاشة ممكن تطفى أو تقفل الشاشة. لو قفلت الغطا الكاميرا بتتغطى ومش هتشوف حاجة.",
        "en": "The app keeps the laptop awake while it runs, so the screen can go dark or be locked. A closed lid covers the camera and it will see nothing.",
    },
    "camera_blocked": {
        "ar": "الكاميرا مش بتبعت صورة (الغطا مقفول؟). افتح الغطا أو اتأكد إن الكاميرا مش مغطاة.",
        "en": "The camera is sending black frames (lid closed?). Open the lid or uncover the camera.",
    },
    "first_run": {
        "ar": "أول مرة: دوس c واكتب طولك مرة واحدة، و w واكتب وزنك، وبعدين m وانت قدام الكاميرا هيطلعلك تقرير PDF.",
        "en": "First time: press c and type your height once, w for your weight, then m in front of the camera to get a PDF report.",
    },
    "camera_back": {
        "ar": "الكاميرا رجعت تشوف تاني.",
        "en": "The camera can see again.",
    },
    "self_test_ok": {
        "ar": "الفحص الذاتي نجح: الموديل والخط شغالين، و{count} شخص اتلقى في الصورة.",
        "en": "Self-test passed: model and font loaded, {count} person(s) found in the test image.",
    },
}


def msg(lang: str, key: str, **kwargs) -> str:
    """One language. Falls back to English for an unknown language."""
    table = MESSAGES.get(key, {})
    text = table.get(lang) or table.get("en") or key
    try:
        return text.format(**kwargs)
    except (KeyError, IndexError):
        return text


def bilingual(key: str, **kwargs) -> str:
    """Both languages, Arabic first, for the console and the log."""
    ar = msg("ar", key, **kwargs)
    en = msg("en", key, **kwargs)
    if ar == en:
        return en
    return f"{ar}\n{en}"
