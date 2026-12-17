# Body Dots

**A Windows app that opens your webcam, draws whoever is in front of the laptop as dots
joined by lines, then measures how they stand and writes an Arabic PDF report. For anyone
who wants to see their whole body on screen without touching the laptop, with no account
and no internet.**

![Two people in frame, one half hidden behind furniture, both drawn as dots with the hidden joints fainter](docs/shots/partly-hidden.png)

I am Samy, a computer science student. This program sees whoever is standing in front
of the camera and draws them on screen as dots joined by lines, without you touching
the laptop, then it works out a few measurements and writes a PDF report in Arabic.

Free and open source (MIT). No paid API, no account, and nothing is uploaded anywhere.

## Get it running

1. Open the download page:
   <https://github.com/samygamalelshaeir-lab/body-dots/releases/latest>
2. Download `BodyDots.exe` from the **Assets** section.
3. Double click it. Windows may say "Windows protected your PC": click **More info**,
   then **Run anyway**. That is only because the file is not code signed, and it happens
   with any unsigned program. Do not change your machine's protection settings to run a
   program from someone you do not know.
4. Press `c` and type your height in centimetres once, then Enter. After that, press `m`
   while you stand in front of the camera and the PDF report is written next to the
   program.

No account, no setup and no internet after the download. A longer walkthrough with
screenshots is in [docs/INSTALL.md](docs/INSTALL.md), and the SHA-256 to check the file
you downloaded is under [Checking the file](#checking-the-file-sha-256).

## Why I built it

After I made Hand Control (driving the laptop with hand gestures), I noticed the hand
alone was not the whole story. I wanted something that sees the whole body, tells me
things about how I stand, and produces a paper I can open, print, or show to someone
who understands.

I also wanted something that opens and works straight away: no internet, no account,
no first-run setup. That is why it is built this way.

## What it does

- It opens the camera (1280x720 when the camera supports it), finds bodies with a
  MediaPipe model, and gets 33 points per person.
- It draws each person as dots joined by lines on a dark background. With `b` you can
  see the camera picture faintly under the dots, so you can tell how the shape sits on
  your body.
- A point the model is unsure about is drawn faint, so the drawing tells the truth
  instead of guessing.
- It measures: height (after one calibration), weight (typed by you), BMI, shoulder
  tilt, trunk tilt, leg length difference, knee angle, a side view head and neck angle,
  and overall shape from the body outline.
- Every measurement sits next to the published range it is compared with, the source of
  that range, and the method.
- It writes a PDF report in Arabic with all of it.

This is not a second version of Hand Control: it is a separate app, and its job is the
whole body, not only the hand.

## Keys

| Key | What it does |
|---|---|
| `Esc` | Quit |
| `q` | Quit too |
| `h` | Hide or show the on-screen text |
| `c` | Height calibration: type your height in centimetres once, then Enter |
| `w` | Weight: type your weight in kilograms, then Enter |
| `m` | Measure and write the PDF report |
| `s` | Side reading: head and neck angle (3 second countdown) |
| `b` | Faint camera picture under the dots (press `b` again for the dark background) |
| `a` | Angles on the body: knee angle and its arc, a horizontal reference line at the shoulders, and trunk tilt |
| `o` | Open the last report written |
| `t` | Security mode: watching, clips and the phone notification (details below) |

### What the window says

| On screen | What it means |
|---|---|
| **Person in frame** (green) | The camera sees a body right now |
| **No one in frame** (grey) | The frame is empty |
| **People: 3** | More than one person, each with a number |
| **Last known point** (orange) | The body disappeared for a moment, and this is the last shape seen |
| Red border | The camera itself sees nothing (covered or closed) |

## Measurements and the report

Only two things have to be typed by hand, because the camera cannot know them:

- **Height**: typed once, and from it the program learns how to turn pixels into
  centimetres. After that, anyone standing in front of the camera is measured against
  you. Without calibration the program says "not calibrated" and gives no figure in
  centimetres rather than guessing.
- **Weight**: a camera does not measure weight, so there is no other way. The number
  you type is what BMI is worked out from, together with height.

| Measurement | Published range |
|---|---|
| BMI (from height and weight) | 18.5 to 24.9 |
| Shoulder tilt | under 2 degrees |
| Trunk tilt | under 2 degrees |
| Leg length difference | up to 20 mm (average 5 mm) |
| Knee angle | 175 to 180 degrees standing |
| Head and neck angle (side view, key `s`) | 50 degrees or more |
| Shoulder, waist and hip width against height | no published range, written as shape and not as a verdict |

The report runs to three pages: a numbers page (each measurement, its value, the range
it is compared with, its state, and a confidence column: typed, estimated, from
standing, from the picture), a page on the method behind each figure plus notes and
what needs another device, and a page of questions and sources. It ends with a clear
line that the program is not a medical device and does not diagnose. It is saved next
to the program as `body_dots_report_2026-12-14_2230.pdf`, using the date and time of
the run.

## Limits, honestly

- **It is not a medical device and it does not diagnose.** There is no disease
  percentage, no risk percentage and no body fat percentage, and it does not make a
  decision in place of a doctor. If a figure comes out clearly outside the range, or
  comes with pain, show the report to a doctor.
- **Height from the camera is an estimate**: about 3 cm over or under, and it needs you
  standing straight with your whole body in frame.
- **One measurement says nothing**; the change between measurements over time is what
  says something.
- **More than one person is not reliable** at 1280x720: two people in a wide frame can
  mean one is missed or counted twice, so measure one person at a time.
- **The side reading** needs your body actually sideways to the camera, otherwise the
  program says "I cannot see your side" and refuses to give a figure.
- **Light matters a lot.** A dark room or a window behind the person both reduce
  accuracy.
- **The file is big** (about 109 MB) because the whole MediaPipe model is inside it,
  and it needs Windows 10 or 11, or Python 3.9 to 3.12 if you run it from source.

Those numbers were measured on a weak machine (one CPU core, no graphics card): the
window runs at about 34 frames per second with one person in front of it, and 19
frames per second in an empty room. The farthest distance where a person was tracked
steadily was 17.7 metres, which is the best case for an ordinary laptop camera against
a dark background, not a promise for every room.

## Checking the file (SHA-256)

```
28c7c791d9c79b74a05d1c3a03a14b6bb73d56706606e4e574a9343b701d727d
```

The file is 114,560,184 bytes (about 109 MB). If the size is not that, the file is
incomplete or is not the one published.

Open PowerShell in the download folder and run:

```
Get-FileHash .\BodyDots.exe -Algorithm SHA256
```

It has to match exactly. The point is to confirm the file you downloaded is the one
that came out of this repository's build, and that nobody changed it on the way.

---

## Security mode (key `t`)

Press `t` and the camera keeps running. As soon as someone appears in frame, a clip is
saved that starts about 5 seconds before they appeared (from a circular buffer in
memory) and continues until they leave, plus a few seconds. If they stand there a long
time, the clip closes at 3 minutes and a new one starts, instead of one huge file.

- Clips are saved in a `clips` folder next to the program, named by date and time.
- The last 7 days are kept (you can change that with `retention_days`), and anything
  older is deleted by itself.
- The panel in the window says whether the camera is running, the last event, how many
  clips there are and how much space they take, and thumbnails of the last events.
- If you do not know the chat id: send the bot any message and the program fetches it
  itself from `getUpdates` and uses it. If the id in the settings is not the one that
  works, the program uses the one that does and says so in the panel.
- **The phone notification**: the program sends a Telegram message with a picture of
  the moment and a line with the time and the camera name. It needs a bot token and a
  chat id in the settings (`security.telegram_token` and `security.telegram_chat_id`)
  or in the two environment variables `BODYDOTS_TELEGRAM_TOKEN` and
  `BODYDOTS_TELEGRAM_CHAT`. Without them the program still records clips, it just does
  not send. One message per visit, and a second only if the person stays more than 10
  minutes. If sending fails, the clip is already saved: recording is the point and the
  notification is an attempt. And if there is no picture at all (the camera is off and
  the sensor felt movement), you get a text only message saying the camera is not
  running, not a silent message.
- **A page on the same wifi**: the program serves a small page from the laptop, and the
  address and a QR code appear in the panel. Open it from your phone on the same
  network and it updates by itself and shows the last events with pictures and clips.
  If the phone is not on the same network the page will not open, and the page says so
  itself.

### Motion sensor (optional)

If you have a motion sensor that posts JSON, the program receives it on the same port
as the page:

```
POST http://<laptop address>:8765/sensor
{"present": true, "state": "present", "distance_cm": 180, "wifi": -58, "uptime_s": 900}
```

- The path is `/sensor` and the port is `8765` (the same port as the phone page). You
  can change them with `security.sensor_path` and `security.port`, and the full address
  the program is serving appears in the panel under the page address, so take it from
  there instead of guessing.
- The port is fixed and there is no automatic switching: if 8765 is taken, the program
  says in the panel "page not running: port 8765 is taken, close the program holding it
  and start again", and it does not show you an address that does not work.
- Off by default: `security.sensor_enabled` has to be `true` in the settings, otherwise
  the path returns 404 and nothing happens.
- When `present` goes from `false` to `true`, a clip is made exactly as with the
  camera, and the same Telegram notification goes out with the picture (the last frame
  from the camera).
- `present: false`, or a heartbeat every minute, only updates "last signal"; it does not
  make a clip. The panel and the page say whether the sensor is connected and how long
  ago the last signal was, or that it has been disconnected for however long.
- From outside the local network the request is refused (403), and the port is not open
  to the internet.

**Limits, honestly:** a camera cannot see through a wall or a closed door, and someone
almost completely hidden can be missed. If the laptop sleeps, the watching stops, and
the program tries to prevent sleep while it runs and warns you if it cannot, and if the
camera disconnects it tries to bring it back and tells you if it cannot. A real motion
sensor is separate hardware that does not exist here yet, and the program is ready for
it to start the same clip and the same notification.

---

## Code signing policy

Body Dots is not code signed today. This project has applied to
[SignPath Foundation](https://signpath.org/) for free code signing of open source
projects. If the application is approved, releases published from then on will be
signed by SignPath Foundation, and Windows will show SignPath Foundation as the
publisher of `BodyDots.exe`. Until then the download is unsigned, which is why Windows
may warn about it, or block it on machines where Smart App Control is on.

- **Authors, reviewers and approvers:** Samy Gamal
  ([@samygamalelshaeir-lab](https://github.com/samygamalelshaeir-lab)). One person
  holds all three roles for now: he reviews every change and approves every signing
  request.
- **Privacy:** This program will not transfer any information to other networked
  systems unless specifically requested by the user or the person installing or
  operating it. The pose model (MediaPipe, Apache 2.0) and the Arabic font (Noto Naskh
  Arabic, SIL OFL) travel inside the exe and run locally. There is no telemetry, no
  account and no network access at all.

---

## Running from source

You need Python 3.9 to 3.12, and a camera.

```bash
git clone https://github.com/samygamalelshaeir-lab/body-dots.git
cd body-dots
pip install -r requirements.txt
python body_dots.py
```

`--self-test` checks that the model and the font work and prints a report, and
`--version` prints the version.

The tests run the real app loop, with the camera and the model replaced by scripted
input:

```bash
pip install -r requirements-dev.txt
python tests/run_tests.py
```

## Building the exe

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

The result is in `dist/BodyDots.exe`. The workflow in
`.github/workflows/build-exe.yml` does this automatically on Windows when I push a tag
like `v3.1.5`, uploads the file to Releases, and also runs `BodyDots.exe --self-test`
on the built copy and checks the report it wrote before uploading it.

## How something like this is built

- The model is MediaPipe Pose Landmarker (`pose_landmarker_full`), which reads a
  distant body and a partly hidden one better than `lite`.
- Drawing is OpenCV, the Arabic text is Pillow because OpenCV cannot draw Arabic, and
  the letters are joined with arabic-reshaper and python-bidi.
- The report is ReportLab.
- The exe is PyInstaller, and the tag on GitHub is what builds and publishes.

## Privacy

- The camera picture is not shown, not recorded and not uploaded to any server.
- No internet is needed after the download, and there is no account and no tracking.
- What is saved on your machine: `body_dots.log` (run and error messages), and
  `body_dots_profile.json` (the height and weight you typed and the calibration, with
  nothing at all from the camera picture), and a PDF report if you asked for one.

## Common problems

| Problem | Fix |
|---|---|
| "Camera not found" | Close Zoom or any tab using the camera, and start the program again |
| Nobody shows up at all | Light the room, and keep the person all or mostly inside the frame |
| The shape flickers | It improves with better light; the screen keeps the last shape for a few frames |
| The program does not open | Look at `body_dots.log` next to it |
| The report says "not calibrated" | Press `c` and type your height while standing straight with your whole body in frame |
| "I cannot see your side" when pressing `s` | Turn your body 90 degrees to the camera and keep your shoulder and ear visible |
| Windows blocked it with no Run anyway button | That is Smart App Control, see the signing policy section above |

## Licence

The code: MIT (see `LICENSE`). Inside `assets/`: `NotoNaskhArabic-Regular.ttf` under
the SIL Open Font License 1.1, and `pose_landmarker_full.task` with the MediaPipe Pose
Landmarker model under Apache 2.0.

## How to reach me

Any question, problem or suggestion: open an issue in this repository, or reach me on
GitHub at [@samygamalelshaeir-lab](https://github.com/samygamalelshaeir-lab). I answer
the issues myself.

## About me

I am Samy Gamal, a computer science student at King Salman International University,
third year, graduating 2028. I build small apps end to end, from the idea to the
version people download, and I work in Python and Flutter.

I am looking for an internship in Flutter, web or security, remote or in Egypt. If you
have a place or some advice, I am on GitHub.

---

If this was useful to you, a star on the repository helps other people find it.
