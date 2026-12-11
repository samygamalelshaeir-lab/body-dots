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
import urllib.error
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


# ---------------------------------------------------------------- the sensor
def _post(port: int, path: str, payload, raw: bytes | None = None):
    body = raw if raw is not None else json.dumps(payload).encode()
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body,
                                     method="POST",
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def test_the_sensor_door_is_shut_when_no_sensor_is_configured():
    mode, _ = _mode(port=0)
    mode.start_server()
    port = mode._server.server_address[1]
    status, _ = _post(port, "/sensor", {"present": True, "state": "present"})
    assert status == 404, f"the sensor door answered {status} while switched off"
    assert not mode.events, "a switched-off sensor created a clip"
    mode.stop()


def test_a_sensor_report_starts_a_clip_and_a_snapshot_like_the_camera():
    mode, _ = _mode(port=0, sensor_enabled=True)
    mode.active = True
    # the camera is running, so there is a frame to attach to the alert
    start = time.time()
    for index in range(6):
        mode.on_frame(_frame(30), False, now=start + index * 0.1)
    mode.start_server()
    port = mode._server.server_address[1]
    status, _ = _post(port, "/sensor",
                      {"present": True, "state": "present", "distance_cm": 180,
                       "wifi": -58, "uptime_s": 900})
    assert status == 200, f"the sensor report was refused with {status}"
    assert mode.events or mode._current is not None, "the sensor report started no clip"
    current = mode._current
    assert current is not None and current.source == "sensor", "the clip is not marked as the sensor's"
    assert current.frames > 0, "the clip has no frames in it"
    snap = current.clip.with_suffix(".jpg")
    assert snap.exists() and snap.stat().st_size > 0, "no snapshot was saved for the alert"
    assert mode.sensor["reports"] == 1 and mode.sensor["distance_cm"] == 180
    line, healthy = mode.sensor_status()
    assert healthy and "متوصل" in line, f"the panel line is wrong: {line}"
    mode.stop()


def test_the_heartbeat_is_not_an_event_and_a_silent_sensor_shows_as_lost():
    mode, _ = _mode(port=0, sensor_enabled=True, sensor_stale_seconds=1.0)
    mode.active = True
    mode.start_server()
    port = mode._server.server_address[1]
    status, _ = _post(port, "/sensor", {"present": False, "state": "quiet", "uptime_s": 120})
    assert status == 200
    assert not mode.events and mode._current is None, "a quiet heartbeat started a clip"
    assert mode.sensor["last_seen"] is not None, "the heartbeat was not recorded"
    line, healthy = mode.sensor_status()
    assert healthy, "a fresh heartbeat reads as lost"
    time.sleep(1.2)
    line, healthy = mode.sensor_status()
    assert not healthy and "مقطوع" in line, f"a silent sensor still reads as fine: {line}"
    mode.stop()


def test_a_malformed_report_is_ignored_and_the_app_keeps_running():
    mode, _ = _mode(port=0, sensor_enabled=True)
    mode.active = True
    mode.start_server()
    port = mode._server.server_address[1]
    assert _post(port, "/sensor", None, raw=b"not json at all")[0] == 400
    assert _post(port, "/sensor", {"state": "present"})[0] == 400      # no "present"
    assert _post(port, "/sensor", {"present": {"nested": 1}})[0] == 400
    assert _post(port, "/other", {"present": True})[0] == 404          # wrong path
    assert not mode.events and mode._current is None, "a malformed report created a clip"
    # still alive and still serving
    assert urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).status == 200
    mode.stop()


def test_only_the_local_network_can_reach_the_sensor_door():
    from bd.security import is_local_address
    assert is_local_address("127.0.0.1")
    assert is_local_address("192.168.1.24")
    assert is_local_address("10.0.0.7")
    assert is_local_address("172.16.4.9")
    assert is_local_address("::1")
    assert is_local_address("fe80::1")
    assert not is_local_address("8.8.8.8")
    assert not is_local_address("41.33.10.5")
    assert not is_local_address("not an address")


def test_the_address_shown_is_the_port_actually_listening():
    mode, _ = _mode(port=0, sensor_enabled=True)
    mode.start_server()
    port = mode._server.server_address[1]
    assert mode.listening_port() == port, "the app reports a port it is not on"
    assert f":{port}/" in mode.url(), mode.url()
    assert mode.sensor_url().endswith(f":{port}/sensor"), mode.sensor_url()
    mode.stop()


def test_a_busy_port_says_so_instead_of_moving_somewhere_quietly():
    import socket
    blocker = socket.socket()
    blocker.bind(("0.0.0.0", 0))
    blocker.listen(1)
    taken = blocker.getsockname()[1]
    try:
        mode, _ = _mode(port=taken, sensor_enabled=True)
        mode.start_server()
        assert not mode.server_ok, "the app claimed to be listening on a busy port"
        assert mode.server_error, "the reason the page did not start was lost"
        assert mode.listening_port() == taken, "the app invented a different port"
        line, healthy = mode.sensor_status()
        assert not healthy and "مفيش استقبال" in line, line
        page = mode.page()
        assert f"البورت {taken} مشغول" in page, "the page does not say the port is busy"
        mode.stop()
    finally:
        blocker.close()


# --------------------------------------------------------------- the chat id
class _StubBot(http.server.BaseHTTPRequestHandler):
    """A stand-in for Telegram: one inbox, and a sendPhoto that records."""
    updates: list = []
    sent: list = []

    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802
        body = json.dumps({"ok": True, "result": _StubBot.updates}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", 0))
        _StubBot.sent.append(self.rfile.read(length))
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")


def _bot():
    _StubBot.updates = []
    _StubBot.sent = []
    server = http.server.HTTPServer(("127.0.0.1", 0), _StubBot)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    return server, base


def _alert_for(base: str, chat_id: str = ""):
    return TelegramAlert("123456:TEST-TOKEN", chat_id, log=lambda text: None,
                         api=base + "/bot{token}/sendPhoto",
                         api_updates=base + "/bot{token}/getUpdates")


def test_the_chat_id_is_learned_from_a_message_to_the_bot():
    server, base = _bot()
    try:
        _StubBot.updates = [
            {"message": {"chat": {"id": 111}, "text": "old"}},
            {"message": {"chat": {"id": 5755200659}, "text": "hi bot"}},
        ]
        alert = _alert_for(base)                 # nothing configured
        assert alert.resolve_chat_id() == "5755200659", "did not take the newest chat"
        assert alert.learned and alert.chat_id == "5755200659"
        assert alert.send(b"\xff\xd8photo", "caption"), "the send after learning failed"
        assert len(_StubBot.sent) == 1
        assert b"5755200659" in _StubBot.sent[0], "the learned id was not used"
    finally:
        server.shutdown()


def test_a_configured_id_that_disagrees_loses_to_the_one_that_works():
    server, base = _bot()
    try:
        _StubBot.updates = [{"message": {"chat": {"id": 5755200659}}}]
        alert = _alert_for(base, chat_id="999")
        assert alert.resolve_chat_id() == "5755200659"
        assert alert.corrected_from == "999", "the correction was not recorded"
        assert alert.send(b"\xff\xd8photo", "caption")
        assert b"5755200659" in _StubBot.sent[0]
    finally:
        server.shutdown()


def test_the_panel_says_what_the_telegram_alert_is_waiting_for():
    server, base = _bot()
    try:
        mode, _ = _mode(port=0)
        mode.alert = _alert_for(base)
        mode.alert.token = ""                     # nothing configured at all
        mode.refresh_telegram(force=True)
        assert mode.telegram_level == "off" and "مش متظبط" in mode.telegram_line

        mode.alert = _alert_for(base)             # a token, but no message yet
        _StubBot.updates = []
        mode.refresh_telegram(force=True)
        assert mode.telegram_level == "waiting", mode.telegram_line
        assert "محتاج رسالة للبوت" in mode.telegram_line

        _StubBot.updates = [{"message": {"chat": {"id": 5755200659}}}]
        mode.refresh_telegram(force=True)
        assert mode.telegram_level == "ok", mode.telegram_line
        assert "متوصل" in mode.telegram_line and "5755200659" in mode.telegram_line
    finally:
        server.shutdown()


def test_an_alert_with_no_frame_still_arrives_as_a_line_of_text():
    server, base = _bot()
    try:
        mode, _ = _mode(port=0, sensor_enabled=True)
        mode.active = True
        mode.alert = _alert_for(base, chat_id="5755200659")
        # no camera frames at all: the buffer is empty and there is no picture
        mode.trigger(source="sensor")
        assert mode._current is not None and mode._current.snapshot is None
        time.sleep(0.4)
        assert _StubBot.sent, "nothing was sent when the camera had no frame"
        body = _StubBot.sent[0]
        payload = json.loads(body.decode("utf-8"))
        assert "من غير صورة" in payload.get("text", ""), payload
        assert payload.get("chat_id") == "5755200659"
        mode.stop()
    finally:
        server.shutdown()
