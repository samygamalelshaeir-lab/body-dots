"""Security mode: the pre-roll, the retention, the phone page and the alert.

These run without a camera and without the network: frames are synthetic, the
page is fetched from the local server the mode starts, and Telegram is replaced
by a stand-in HTTP server on the loopback address.
"""

from __future__ import annotations

import http.server
import json
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import numpy as np

from bd.security import Event, SecurityMode, TelegramAlert


def _mode(**overrides):
    settings = {"prebuffer_seconds": 1.0, "post_seconds": 0.5, "fps": 10,
                "retention_days": 7, "port": 0}
    settings.update(overrides)
    directory = Path(tempfile.mkdtemp())
    return SecurityMode(settings, base_dir=directory, log=lambda text: None), directory


def _frame(value: int = 0):
    frame = np.zeros((72, 128, 3), np.uint8)
    frame[:] = value
    return frame


def test_a_clip_starts_before_the_person_was_seen():
    mode, _ = _mode()
    mode.active = True
    start = time.time()
    for index in range(10):                 # one second of empty room
        mode.on_frame(_frame(10), False, now=start + index * 0.1)
    for index in range(5):                  # then the person
        mode.on_frame(_frame(40), True, now=start + 1.0 + index * 0.1)
    for index in range(10):                 # and gone again
        mode.on_frame(_frame(10), False, now=start + 1.5 + index * 0.1)
    mode._close_clip()
    assert mode.events, "no event was kept"
    event = mode.events[0]
    assert event.clip.exists(), "the clip file is missing"
    # the frames from before the trigger are in the file, so the clip is
    # longer than the five frames the person was actually present for
    assert event.frames > 5, f"clip only has {event.frames} frames, no pre-roll"
    mode.stop()


def test_a_visit_that_never_ends_is_cut_into_clips():
    mode, _ = _mode(max_clip_seconds=0.4)
    mode.active = True
    start = time.time()
    for index in range(30):                 # three seconds of one visitor
        mode.on_frame(_frame(40), True, now=start + index * 0.1)
    mode._close_clip()
    assert len(mode.events) >= 2, f"expected several clips, got {len(mode.events)}"
    mode.stop()


def test_old_clips_are_deleted_and_new_ones_kept():
    mode, directory = _mode()
    clips = directory / "clips"
    clips.mkdir(exist_ok=True)
    old = clips / "old.mp4"
    old.write_bytes(b"x" * 10)
    fresh = clips / "fresh.mp4"
    fresh.write_bytes(b"x" * 10)
    eight_days = time.time() - 8 * 86400
    import os
    os.utime(old, (eight_days, eight_days))
    removed = mode.sweep()
    assert removed == 1, f"removed {removed} files"
    assert not old.exists() and fresh.exists()


def test_the_page_shows_the_events_and_the_state():
    mode, directory = _mode(port=0)
    mode.active = True
    mode.last_event_at = time.time()
    clip = directory / "clips" / "2026-12-11_19-40-00.mp4"
    clip.parent.mkdir(exist_ok=True)
    clip.write_bytes(b"x" * 2048)
    mode.events = [Event(started=time.time() - 5, clip=clip, ended=time.time())]
    mode.start_server()
    port = mode._server.server_address[1]
    page = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read().decode()
    assert "وضع الأمان" in page, "the page is not the security page"
    assert "2026-12-11_19-40-00.mp4" in page, "the clip is not listed"
    data = json.loads(urllib.request.urlopen(
        f"http://127.0.0.1:{port}/events.json", timeout=5).read().decode())
    assert data["active"] is True and len(data["events"]) == 1
    mode.stop()


class _StubTelegram(http.server.BaseHTTPRequestHandler):
    received: list = []

    def log_message(self, *args):
        pass

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        _StubTelegram.received.append((self.path, body))
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")


def test_the_alert_sends_one_photo_and_keeps_the_token_out_of_the_log():
    server = http.server.HTTPServer(("127.0.0.1", 0), _StubTelegram)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    logs: list[str] = []
    mode, _ = _mode(prebuffer_seconds=0.2, post_seconds=0.2, port=0)
    mode.log = logs.append
    mode.alert = TelegramAlert("123:SECRET", "555", log=logs.append,
                               api=f"http://127.0.0.1:{port}/bot{{token}}/sendPhoto")
    mode.active = True
    start = time.time()
    mode.on_frame(_frame(40), True, now=start)
    mode.on_frame(_frame(40), True, now=start + 0.1)
    mode.on_frame(_frame(10), False, now=start + 0.2)
    mode.on_frame(_frame(10), False, now=start + 0.5)
    mode._close_clip()
    for _ in range(30):
        if mode.alerts_sent or mode.alerts_failed:
            break
        time.sleep(0.1)
    server.shutdown()
    assert _StubTelegram.received, "nothing was sent to the phone"
    path, body = _StubTelegram.received[0]
    assert "sendPhoto" in path
    assert b'name="photo"' in body and b'name="chat_id"' in body and b'name="caption"' in body
    assert not any("SECRET" in line for line in logs), "the token reached the log"
    mode.stop()


def test_a_failed_alert_still_leaves_the_clip_on_disk():
    logs: list[str] = []
    mode, _ = _mode(prebuffer_seconds=0.2, post_seconds=0.2, port=0)
    mode.log = logs.append
    mode.alert = TelegramAlert("999:BADTOKEN", "555", log=logs.append,
                               api="http://127.0.0.1:9/bot{token}/sendPhoto", timeout=1)
    mode.active = True
    start = time.time()
    mode.on_frame(_frame(40), True, now=start)
    mode.on_frame(_frame(10), False, now=start + 0.3)
    mode.on_frame(_frame(10), False, now=start + 0.6)
    mode._close_clip()
    for _ in range(30):
        if mode.alerts_failed:
            break
        time.sleep(0.1)
    assert mode.events and mode.events[0].clip.exists(), "the recording was lost"
    assert mode.alerts_failed >= 1, "the failure was not noticed"
    assert not any("BADTOKEN" in line for line in logs), "the token reached the log"
    mode.stop()
