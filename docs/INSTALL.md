# Downloading and running Body Dots on Windows

This guide is for anyone who wants to see their body on screen, even without
programming knowledge and without a GitHub account.

## 1) Download the program

1. Open this link in any browser: <https://github.com/samygamalelshaeir-lab/body-dots/releases/latest>
2. Under **Assets**, click `BodyDots.exe`.
3. The file lands in your Downloads folder.

You do not need a GitHub account or a sign in, and you can send the link to anyone.

## 2) Run it

1. Double click `BodyDots.exe`.
2. The first time, Windows may say **"Windows protected your PC"**. That happens
   because the file is not code signed (signing costs money and the program is free).
   - Click **More info**
   - Then **Run anyway**
3. If Windows asks for camera permission, choose **Allow**.
4. Wait 10 to 30 seconds the first time, then it opens straight away.

No setup and no questions: the program opens the camera and runs.

## 3) First use

- A window opens with a dark background, and anyone standing in front of the laptop
  appears as dots joined by lines.
- Top left says **Person in frame** or **No one in frame**.
- Try standing far from the laptop, and try walking to the side near a wall: the body
  stays drawn.
- To close: press **Esc** (or **q**, or close the window).

## 3b) Measurements and the report

The program measures from the camera picture, and only two things are typed by hand:

1. **Height once**: press **c** while standing straight with your whole body in frame,
   type your height in centimetres, then **Enter**. That is what lets the program turn
   pixels into centimetres, and everyone else is measured against you. Without
   calibration the program says "not calibrated" and gives no figures in centimetres.
2. **Weight**: press **w**, type your weight in kilograms, then **Enter**. A camera
   does not measure weight, so this is the number BMI is worked out from, with height.

After that:

- **m**: a full measurement and a PDF report. It is saved next to the program as
  `body_dots_report_2026-12-14_2230.pdf` (date and time of the run), and **o** opens
  the last report.
- **s**: a side reading (head and neck angle). The program counts 3 seconds, so turn
  your body 90 degrees to the camera and wait. If it cannot see your shoulder and ear,
  it asks you to turn again.
- **b**: the camera picture faintly under the dots, so you can see how the shape sits
  on your body. Press **b** again for the dark background.
- **a**: angles on the body: the knee angle and its arc, a horizontal reference line at
  the shoulders, and trunk tilt.

The report is three pages: a numbers page (each measurement, its value, the published
range it is compared with, its state, and a confidence column: typed, estimated, from
standing, from the picture), a page on the method behind each figure plus notes and
what needs another device, and a page of questions and sources.

**It is not a medical device and it does not diagnose**: there is no disease
percentage, no risk percentage and no body fat percentage. The numbers carry error, and
height on its own is an estimate about 3 cm over or under. If a figure comes out
clearly outside the range, or comes with pain, show the report to a doctor.

A small file called `body_dots_profile.json` is saved next to the program and holds
only the height and weight you typed and the calibration. There is nothing in it from
the camera picture, and you can delete it at any time and the program will ask for your
height again.

## 4) Leaving it running while you are away

- The program keeps the laptop awake while it runs, so the screen can turn off
  normally, or you can lock the screen with Win+L and the camera keeps running.
- If you close the laptop lid: the lid covers the camera itself, so nothing can be
  seen. The program will write on screen "camera covered, open the laptop lid".
- To let the screen turn off and the laptop stay awake: in the power settings set "when
  I close the lid" to "do nothing" while on charge. That setting needs admin rights, so
  the program does not change it by itself.
- There is a log called `body_dots.log` next to the program with any message or problem
  that happened.
- If you want to leave it watching while you are not in front of it: press **t**. The
  camera keeps running, a clip is saved as soon as someone appears starting about 5
  seconds before them, a Telegram notification reaches you with a picture of the
  moment, and the page on the same wifi shows the last events. Clips are kept 7 days
  and deleted by themselves.

## 5) If something goes wrong

| Problem | Fix |
|---|---|
| "Camera not found" | Close Zoom, Teams or any tab using the camera, then start the program again |
| Nobody appears | Light the room, and keep the whole or most of the body inside the frame |
| The shape shakes | It improves with better light; the program holds the last shape for a few frames so it does not jump |
| The program does not open at all | Look at `body_dots.log` next to it and send it to anyone helping you |
| The report says "not calibrated" | Press `c` and type your height while standing straight with your whole body in frame |
| "I cannot see your side" on `s` | Turn your body 90 degrees to the camera and keep your shoulder and ear visible |
| Key `o` says there is no report | There is no report yet; press `m` first while in front of the camera |

`body_dots.log` is written automatically next to the program and holds the run and
error messages.

## 6) Requirements

- Windows 10 or 11
- A camera (any ordinary laptop camera)
- No internet needed after the download
- No account and no subscription
