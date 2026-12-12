# Body Dots

أنا سامي، طالب علوم حاسب. البرنامج ده بيشوف اللي واقف قدام الكاميرا ويرسمه على
الشاشة كنقط متوصلة بخطوط، من غير ما تلمس اللاب، وبعدين بيطلع قياسات وتقرير PDF
بالعربي.

مجاني ومفتوح المصدر (MIT). مفيش API مدفوع، مفيش حساب، ومفيش أي حاجة بتترفع على النت.

![شخص بعيد عن الكاميرا](docs/shots/distance.png)

## ليه عملته

بعد ما عملت Hand Control (تحكم في اللاب بحركة الإيد)، لاحظت إن الإيد لوحدها مش كل
الحكاية. كنت عايز حاجة تشوف الجسم كله، وتقولي حاجات عن وقفتي أنا، وتطلع ورقة عربية
أقدر أفتحها أو أطبعها أو أوريها لحد بيفهم.

وكمان عايز حاجة تفتح وتشتغل على طول: من غير نت، من غير حساب، ومن غير أي إعداد أول
مرة. ده اللي خلاني أعملها كده.

## اللي بيعمله

- بيفتح الكاميرا (1280×720 لو بتدعمها) وبيدوّر على الجسم بموديل MediaPipe، ويطلع
  33 نقطة لكل شخص.
- بيرسم كل شخص كنقط متوصلة بخطوط على خلفية غامقة. وبمفتاح `b` تشوف صورة الكاميرا
  باهتة تحت النقط، عشان تعرف الشكل واقع على جسمك إزاي.
- النقطة اللي الموديل مش متأكد منها بتترسم باهتة، فالشكل بيقول الحقيقة بدل ما يخمّن.
- بيقيس: الطول (بعد معايرة مرة واحدة)، والوزن (مكتوب بإيدك)، ومؤشر كتلة الجسم، وميل
  الكتفين، وميل الجذع، وفرق طول الرجلين، وزاوية الركبة، وزاوية الراس والرقبة من الجنب،
  والشكل العام من حدود الجسم.
- كل قياس جنبه المدى المنشور اللي بيتقارن بيه ومصدره، وطريقة القياس.
- بيطلع تقرير PDF بالعربي فيه كل ده.

مش نسخة تانية من Hand Control: ده تطبيق منفصل، ووظيفته الجسم كله مش الإيد بس.

## المفاتيح

| المفتاح | الوظيفة |
|---|---|
| `Esc` | خروج |
| `q` | خروج كمان |
| `h` | إخفاء / إظهار الكلام اللي على الشاشة |
| `c` | معايرة الطول: اكتب طولك بالسنتيمتر مرة واحدة وبعدين Enter |
| `w` | الوزن: اكتب وزنك بالكيلوجرام وبعدين Enter |
| `m` | قياس + تقرير PDF |
| `s` | قراءة من الجنب: زاوية الراس والرقبة (عدّاد 3 ثواني) |
| `b` | صورة الكاميرا باهتة تحت النقط (دوس `b` تاني ترجع للخلفية الغامقة) |
| `a` | الزوايا على الجسم: زاوية الركبة وقوسها، وخط أفقي مرجعي عند الكتفين، وميل الجذع |
| `o` | يفتح آخر تقرير اتكتب |
| `t` | وضع الأمان: المراقبة والمقاطع والإشعار على التليفون (التفاصيل تحت) |

### اللي مكتوب في النافذة

| اللي على الشاشة | معناه |
|---|---|
| **فيه شخص في الكادر** (أخضر) | الكاميرا شايفة جسم دلوقتي |
| **مفيش حد في الكادر** (رمادي) | الكادر فاضي |
| **الأشخاص: ٣** | أكتر من شخص، وكل واحد له رقم |
| **آخر نقطة معروفة** (برتقالي) | الجسم اختفى لحظة، وده آخر شكل اتشاف |
| إطار أحمر | الكاميرا نفسها مش شايفة (متغطية أو مقفولة) |

## القياسات والتقرير

حاجتين بس لازم تكتبهم بإيدك، لأن الكاميرا مش بتعرفهم:

- **الطول**: بيتكتب مرة واحدة، ومنه البرنامج بيتعلم إزاي يحوّل البكسل لسنتيمتر. بعد
  كده أي حد واقف قدام الكاميرا بيتقاس بالنسبة لك. لو مش معاير، البرنامج بيقول
  "مش متعاير" ومش بيطلع أي رقم بالسنتيمتر بدل ما يخمّن.
- **الوزن**: الكاميرا مبيتقيسش الوزن، فمفيش طريقة تانية. الرقم اللي بتكتبه هو اللي
  بيتحسب بيه مؤشر كتلة الجسم مع الطول.

| القياس | المدى المنشور |
|---|---|
| مؤشر كتلة الجسم (من الطول والوزن) | من 18.5 لـ 24.9 |
| ميل الكتفين | أقل من 2 درجة |
| ميل الجذع | أقل من 2 درجة |
| فرق طول الرجلين | حتى 20 مم (المتوسط 5 مم) |
| زاوية الركبة | من 175 لـ 180 درجة وانت واقف |
| زاوية الراس والرقبة (من الجنب، بمفتاح `s`) | 50 درجة أو أكتر |
| عرض الكتفين والوسط والحوض بالنسبة للطول | مفيش مدى منشور، بيتكتب كشكل مش كتقييم |

التقرير بيطلع في تلات صفحات: صفحة الأرقام (كل قياس وقيمته والمدى اللي بيتقارن بيه
وحالته وخانة الثقة: مكتوب، تقديري، من الوقفة، من الصورة)، وصفحة طريقة كل رقم
والملاحظات واللي محتاج جهاز تاني، وصفحة الأسئلة والمصادر. وفي الآخر سطر واضح إن
البرنامج مش جهاز طبي ومش بيشخّص. بيتحفظ
جنب البرنامج باسم `body_dots_report_التاريخ_الساعة.pdf`.

## الحدود، بصراحة

- **البرنامج مش جهاز طبي ومش بيشخّص**. مفيش فيه نسبة مرض ولا نسبة خطر ولا نسبة دهون،
  ومش بياخد قرار مكان دكتور. لو رقم طلع برا المدى بشكل واضح أو معاه ألم، اعرض التقرير
  على دكتور.
- **الطول من الكاميرا تقديري**: بزيادة أو نقص حوالي 3 سم، ومحتاج تقف مستقيم وجسمك كله
  في الكادر.
- **القياس الواحد مش بيقول حاجة**، الفرق بين قياسات على مدى فترة هو اللي بيقول.
- **أكتر من شخص مش مضمون** على 1280×720: شخصين في كادر واسع ممكن واحد يتفوّت أو
  يتحسب مرتين، فالأحسن تقيس واحد لوحده.
- **القراءة من الجنب** محتاجة جسمك يكون جانب للكاميرا فعلاً، وإلا البرنامج بيقول
  "مش شايف جنبك" ويرفض يطلّع رقم.
- **الإضاءة** بتفرق كتير. أوضة ضلمة أو شباك ورا الشخص بيقللوا الدقة.
- **الملف كبير** (حوالي 109 ميجا) لأن موديل MediaPipe كله جواه، ومحتاج ويندوز 10 أو 11
  أو بايثون 3.9 لـ 3.12 لو هتشغّله من السورس.

أرقام اتحسبت على ماكينة ضعيفة (نواة معالج واحدة، من غير كارت شاشة): النافذة بتمشي
حوالي 34 صورة/ثانية وواحد قدام الكاميرا، و19 صورة/ثانية في أوضة فاضية. وأبعد مسافة
اتلقى فيها الشخص بثبات 17.7 متر، وده أحسن حالة لكاميرا لابتوب عادية على خلفية غامقة،
مش وعد بيه في كل أوضة.

## التحميل

1. افتح صفحة التنزيل: <https://github.com/samygamalelshaeir-lab/body-dots/releases/latest>
2. نزّل `BodyDots.exe` من خانة Assets.
3. دوس عليه مرتين. مفيش أي إعداد ومفيش أي سؤال: بيفتح الكاميرا ويشتغل على طول.

> **قبل ما تشغّله:** الملف مش موقّع رقميًا، فـ SmartScreen ممكن يقول "Windows protected
> your PC": دوس **More info** وبعدين **Run anyway**. على أجهزة فيها Smart App Control
> شغال، ويندوز ممكن يمنعه خالص من غير زرار "Run anyway"، وده بيحصل مع أي برنامج مش
> موقّع. متغيّرش إعدادات حماية جهازك عشان تشغّل برنامج من حد مش عارفه.

### التحقق من الملف (SHA-256)

```
28c7c791d9c79b74a05d1c3a03a14b6bb73d56706606e4e574a9343b701d727d
```

حجم الملف 114,560,184 بايت (حوالي 109 ميجا). لو الحجم مش هو، الملف ناقص أو مش هو
اللي اتنشر.

افتح PowerShell في مجلد التنزيل واكتب:

```
Get-FileHash .\BodyDots.exe -Algorithm SHA256
```

لازم تطلع نفس البصمة بالحرف. الغرض منها إنك تتأكد إن الملف اللي نزّلته هو نفسه اللي
خرج من بناء المستودع ده، ومحدش غيّره في الطريق.

---

## وضع الأمان (مفتاح `t`)

دوس `t` والكاميرا تفضل شغالة، وأول ما حد يبان في الكادر بيتحفظ مقطع بيبدأ من قبله
بحوالي 5 ثواني (من بافر دائري في الذاكرة) وبيكمل لحد ما يمشي، وبعده بكام ثانية. لو فضل
واقف مدة طويلة، المقطع بيتقفل عند 3 دقايق وبيبدأ واحد جديد بدل ملف ضخم واحد.

- المقاطع بتتحفظ في فولدر `clips` جنب البرنامج، واسمها بالتاريخ والوقت.
- بيتحفظ آخر 7 أيام (تقدر تغيّرها من `retention_days`)، وأي حاجة أقدم بتتمسح لوحدها.
- البانل في النافذة بيقول: الكاميرا شغالة ولا لأ، آخر حدث، عدد المقاطع وحجمها على
  الديسك، وصور صغيرة لآخر الأحداث.
- لو مش عارف الـ chat id: ابعت للبوت أي رسالة، والبرنامج بيجيبه لوحده من
  `getUpdates` ويستخدمه، ولو الـ id اللي في الإعدادات مش هو اللي بيشتغل، البرنامج
  بيستخدم اللي بيشتغل فعلاً ويقول كده في البانل.
- **الإشعار على التليفون**: البرنامج بيبعت رسالة تليجرام فيها صورة اللحظة وسطر بالوقت
  واسم الكاميرا. محتاج توكن البوت و chat id في الإعدادات (`security.telegram_token`
  و `security.telegram_chat_id`) أو في متغيرين بيئة `BODYDOTS_TELEGRAM_TOKEN` و
  `BODYDOTS_TELEGRAM_CHAT`. من غيرهم البرنامج بيسجّل المقاطع عادي وبس مش بيبعت.
  رسالة واحدة لكل زيارة، ورسالة تانية بس لو الشخص فضل واقف أكتر من 10 دقايق.
  لو الإرسال فشل، المقطع بيكون اتحفظ خلاص: التسجيل هو الأصل والإشعار محاولة.
  ولو مفيش صورة أصلاً (الكاميرا مش شغالة والحساس حس بحركة)، بتيجي رسالة نص بس
  بتقول إن الكاميرا مش شغالة، مش رسالة صامتة.
- **صفحة على نفس الواي فاي**: البرنامج بيشغّل صفحة صغيرة على اللابتوب، والعنوان والـ QR
  بيظهروا في البانل. افتحها من تليفونك على نفس الشبكة وبتتحدث لوحدها وبتوريك آخر
  الأحداث بالصور والمقاطع. لو التليفون مش على نفس الشبكة الصفحة مش هتفتح، وده مكتوب
  في الصفحة نفسها.

### حساس الحركة (اختياري)

لو عندك حساس حركة بيبعت JSON، البرنامج بيستقبله على نفس بورت الصفحة:

```
POST http://<عنوان اللابتوب>:8765/sensor
{"present": true, "state": "present", "distance_cm": 180, "wifi": -58, "uptime_s": 900}
```

- المسار `/sensor` والبورت `8765` (نفس بورت صفحة التليفون). تقدر تغيّرهم من
  `security.sensor_path` و `security.port`، والعنوان الكامل اللي البرنامج شغال عليه
  بيظهر في البانل تحت عنوان الصفحة، فتاخده منه بدل ما تخمّنه.
- البورت ثابت ومفيش تبديل تلقائي: لو 8765 مشغول البرنامج بيقول في البانل
  "الصفحة مش شغالة: البورت 8765 مشغول، اقفل البرنامج اللي واخده وشغّل تاني"،
  ومش بيوريك عنوان مش شغال.
- مطفّي افتراضيًا: لازم `security.sensor_enabled` يبقى `true` في الإعدادات، وغير كده
  المسار بيرجع 404 ومش بيحصل أي حاجة.
- لما `present` يبقى `true` بعد ما كان `false`، بيتعمل مقطع زي الكاميرا بالظبط،
  وبيتبعت نفس إشعار التليجرام بالصورة (صورة آخر فريم من الكاميرا).
- `present: false` أو نبضة كل دقيقة بتحدّث "آخر إشارة" وبس، مش بتعمل مقطع. البانل
  والصفحة بيقولوا: الحساس متوصل وآخر إشارة قبل كام، أو مقطوع من كام.
- من برّه الشبكة المحلية الطلب بيترفض (403)، والبورت مش مفتوح على النت.

**الحدود، بصراحة:** الكاميرا مش بتشوف من ورا حيطة ولا باب مقفول، وشخص متخبي تقريباً
بالكامل ممكن يتفوّت. لو اللابتوب نام، المراقبة بتقف، والبرنامج بيحاول يمنع النوم وهو
شغال وبيحذّرك لو مقدرش، ولو الكاميرا فصلت بيحاول يرجعها لوحده ويقولك لو مقدرش. حساس
الحركة الحقيقي هاردوير منفصل لسه مش موجود، والبرنامج جاهز إن حدث منه يبدأ نفس المقطع
ونفس الإشعار.

---

## Code signing policy

**بالعربي:** البرنامج مش موقّع رقميًا دلوقتي. المشروع قدّم طلب لـ SignPath Foundation
عشان توقيع مجاني للمشاريع مفتوحة المصدر، ولو الطلب اتقبل، النسخ اللي هتتنشر بعد كده
هتكون موقّعة منهم، وويندوز هيعرض **SignPath Foundation** كاسم الناشر. لحد ما ده يحصل،
الملف اللي بتنزّله مش موقّع، فممكن ويندوز يحذّر منه، أو يمنعه خالص على الأجهزة اللي
فيها Smart App Control شغال.

Body Dots is not code signed today. This project has applied to
[SignPath Foundation](https://signpath.org/) for free code signing of open source
projects. If the application is approved, releases published from then on will be
signed by SignPath Foundation, and Windows will show SignPath Foundation as the
publisher of `BodyDots.exe`. Until then the download is unsigned, which is why
Windows may warn about it, or block it on machines where Smart App Control is on.

- **Authors, reviewers and approvers:** Samy Gamal
  ([@samygamalelshaeir-lab](https://github.com/samygamalelshaeir-lab)). One person
  holds all three roles for now: he reviews every change and approves every signing
  request.
- **Privacy:** This program will not transfer any information to other networked
  systems unless specifically requested by the user or the person installing or
  operating it. The pose model (MediaPipe, Apache 2.0) and the Arabic font (Noto
  Naskh Arabic, SIL OFL) travel inside the exe and run locally. There is no
  telemetry, no account and no network access at all.

---

## التشغيل من السورس

محتاج بايثون 3.9 لـ 3.12، وكاميرا.

```bash
git clone https://github.com/samygamalelshaeir-lab/body-dots.git
cd body-dots
pip install -r requirements.txt
python body_dots.py
```

`--self-test` بيتأكد إن الموديل والخط شغالين ويطبع تقرير، و `--version` بيطبع الإصدار.

الاختبارات بتشغّل حلقة التطبيق الحقيقية، والكاميرا والموديل بيتستبدلوا بمدخلات مكتوبة:

```bash
pip install -r requirements-dev.txt
python tests/run_tests.py
```

## بناء الـ exe

```bash
pip install pyinstaller
python scripts/make_version_info.py --ref v3.1.5 --out build/version_info.txt
python -m PyInstaller --onefile --noconsole --name BodyDots ^
  --version-file build/version_info.txt ^
  --add-data "assets/NotoNaskhArabic-Regular.ttf;assets" ^
  --add-data "assets/pose_landmarker_full.task;assets" ^
  --collect-binaries mediapipe ^
  --exclude-module jax --exclude-module jaxlib --exclude-module matplotlib ^
  --exclude-module scipy --exclude-module pandas ^
  body_dots.py
```

النتيجة في `dist/BodyDots.exe`. الـ workflow في `.github/workflows/build-exe.yml`
بيعمل ده أوتوماتيك على ويندوز لما أدفع تاج زي `v3.1.5`، وبيرفع الملف على Releases،
وكمان بيشغّل `BodyDots.exe --self-test` على النسخة المبنية ويتأكد من التقرير اللي
كتبه قبل ما يرفعها.

## إزاي تعمل حاجة زي دي

- الموديل MediaPipe Pose Landmarker (`pose_landmarker_full`)، وبيقرا الجسم البعيد
  والجزء المستخبي أحسن من `lite`.
- الرسم بـ OpenCV، والكلام العربي بـ Pillow لأن OpenCV مبيعرفش يرسم عربي، والحروف
  بتتوصل بـ arabic-reshaper و python-bidi.
- التقرير بـ ReportLab.
- الـ exe بـ PyInstaller، والتاج على GitHub هو اللي بيبني وينشر.

## الخصوصية

- صورة الكاميرا مش بتتعرض ومش بتتسجل ومش بتترفع على أي سيرفر.
- مفيش نت مطلوب بعد التنزيل، ومفيش حساب ومفيش تتبّع.
- اللي بيتحفظ على جهازك: `body_dots.log` (رسائل التشغيل والأخطاء)، و
  `body_dots_profile.json` (الطول والوزن اللي كتبتهم والمعايرة، ومفيش فيه أي حاجة من
  صورة الكاميرا)، وتقرير PDF لو انت طلبته.

## مشاكل شائعة

| المشكلة | الحل |
|---|---|
| "مش لاقي الكاميرا" | اقفل زوم أو أي تاب بيستخدم الكاميرا، وشغّل البرنامج تاني |
| مفيش حد بيظهر خالص | نوّر المكان، وخلي الشخص كله أو معظمه داخل الكادر |
| الجسم بيرمش | ده بيقل مع الإضاءة الأحسن؛ الشاشة بتحتفظ بآخر شكل كام فريم |
| البرنامج مش بيفتح | شوف `body_dots.log` جنبه |
| التقرير بيقول "مش متعاير" | دوس `c` واكتب طولك وانت واقف مستقيم وجسمك كله في الكادر |
| "مش شايف جنبك" لما بدوس `s` | لف جسمك 90 درجة ناحية الكاميرا وخلي كتفك وأذنك باينين |
| ويندوز منعه ومفيش زرار Run anyway | ده Smart App Control، وشوف قسم سياسة التوقيع فوق |

## الترخيص

الكود: MIT (شوف `LICENSE`). جوه `assets/`:
`NotoNaskhArabic-Regular.ttf` بترخيص SIL Open Font License 1.1، و
`pose_landmarker_full.task` بموديل MediaPipe Pose Landmarker بترخيص Apache 2.0.

## إزاي تكلمني

أي سؤال أو مشكلة أو اقتراح: افتح Issue في المستودع ده، أو ابعتلي على جيت هاب
[@samygamalelshaeir-lab](https://github.com/samygamalelshaeir-lab). أنا اللي برد
على الإيشوز بنفسي.

## عني

أنا سامي جمال، طالب علوم حاسب في جامعة الملك سلمان الدولية، سنة تالتة، متخرج 2028.
بابني تطبيقات صغيرة كاملة من أول الفكرة لحد النسخة اللي الناس تنزّلها، وبستخدم
بايثون و Flutter.

بدوّر على تدريب (internship) في Flutter أو الويب أو الأمن السيبراني، عن بعد أو في مصر.
لو عندك مكان أو نصيحة، أنا موجود على جيت هاب.

---

## English

I am Samy Gamal, a computer science student at King Salman International University
(third year, graduating 2028). Body Dots is my own project: it watches whoever is in
front of the camera, draws them as dots joined by bones, and measures a few things
about how they stand, with an Arabic PDF report.

I built it after Hand Control (hand gestures for the laptop) because hands were not
the whole story: I wanted the whole body, and I wanted an app that opens and works
with no account, no setup and no internet.

**What it does:** pose tracking at 1280x720, plus height (from one typed calibration),
typed weight, BMI, shoulder and trunk tilt, leg length difference, knee angle, a
side-view head and neck angle, and body shape from the silhouette. Every measurement
carries the published range it is compared with, the method, and the source.

**Honest limits:** it is not a medical device and does not diagnose anything. Height
from the camera is off by about 3 cm. More than one person in a wide frame at
1280x720 is not reliable. The side reading needs you actually sideways to the camera.
The exe is about 109 MB because the model is inside it.

**Run it:** Python 3.9 to 3.12, `pip install -r requirements.txt`, then
`python body_dots.py`. The download page is
<https://github.com/samygamalelshaeir-lab/body-dots/releases/latest>. The exe is
unsigned, so SmartScreen may warn, and Smart App Control on Windows 11 may block it
outright. See the code signing policy above.

**Security mode (key `t`):** the camera watches continuously, a clip is saved from about
five seconds before someone appears until they leave, clips older than seven days are
deleted, the window shows the state and the last events, and the phone gets a Telegram
message with a snapshot when someone arrives. A small page on the local network shows
the latest events and a QR code in the panel opens it. A camera cannot see through a
wall or a closed door, and a sleeping laptop stops watching.

**Contact:** open an issue on this repository, or reach me on GitHub at
[@samygamalelshaeir-lab](https://github.com/samygamalelshaeir-lab). I am looking for
an internship in Flutter, web or security, remote or in Egypt.
