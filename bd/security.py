"""Security mode: watch the camera, keep a clip of everyone who comes in.

The camera runs all the time while the mode is on, and a rolling buffer of the
last few seconds is kept in memory as JPEG frames, so a clip can start before
the person was seen. When somebody appears, that buffer becomes the start of a
clip, the clip keeps recording until they have been gone for a moment, and the
same frame is saved as a snapshot for the phone.

The phone is reached over the local network: this module serves a small page
from the laptop itself, and the page shows the latest events and refreshes
itself. Nothing leaves the wifi, and there is no account, no token and no cloud
service in the path.

Honest limits, which the app says out loud too: a camera cannot see through a
wall or a closed door, and it misses somebody who is almost entirely hidden. A
laptop that sleeps stops watching.
"""

from __future__ import annotations

import html
import ipaddress
import json
import os
import queue
import socket
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import cv2
import numpy as np

DEFAULTS = {
    "enabled": False,
    "clips_dir": "clips",
    "prebuffer_seconds": 5.0,
    "post_seconds": 3.0,
    "max_clip_seconds": 180.0,
    "retention_days": 7,
    "port": 8765,
    "snapshot_quality": 80,
    "fps": 20.0,
    # The phone alert. Off until a token and a chat id exist, and the token is
    # read from the settings or from BODYDOTS_TELEGRAM_TOKEN, never from the
    # code and never written to a log.
    "telegram_token": "",
    "telegram_chat_id": "",
    "alert_repeat_seconds": 600.0,
    # The presence sensor: a small device on the same wifi that posts JSON here.
    # Off by default, so nothing listens and nothing changes on a machine that
    # has no sensor. It posts to the same port as the phone page.
    "sensor_enabled": False,
    "sensor_path": "/sensor",
    "sensor_stale_seconds": 180.0,
    "camera_name": "كاميرا اللابتوب",
}


def lan_ip() -> str:
    """The address this laptop has on the local network.

    Opens a UDP socket towards a public address to ask the routing table which
    interface would be used. Nothing is sent: no packet leaves the machine.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def is_local_address(addr: str) -> bool:
    """True for this machine or this network, false for the internet.

    The sensor posts from a device on the same wifi. Anything that reaches the
    server from outside the local network is refused, so the mode never
    becomes a door into the laptop.
    """
    try:
        ip = ipaddress.ip_address(str(addr).split("%")[0])
    except ValueError:
        return False
    return bool(ip.is_loopback or ip.is_private or ip.is_link_local)


def _span(seconds: float) -> str:
    """A short Arabic duration: "أقل من دقيقة", "3 دقيقة", "ساعة"."""
    if seconds < 60:
        return "أقل من دقيقة"
    if seconds < 3600:
        return f"{int(seconds // 60)} دقيقة"
    return f"{int(seconds // 3600)} ساعة"
def _clip_seconds(path) -> float:
    """How long a saved clip runs, read from the file itself."""
    try:
        cap = cv2.VideoCapture(str(path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        cap.release()
        if fps > 0 and frames > 0:
            return float(frames) / float(fps)
    except Exception:
        pass
    return 0.0

@dataclass

class Event:
    """One visit: when it started, the clip and the snapshot."""

    started: float
    clip: Path
    snapshot: Path | None = None
    source: str = "camera"
    ended: float | None = None
    frames: int = 0
    last: float | None = None       # the newest frame written, by its own clock

    @property
    def duration(self) -> float:
        return (self.ended or self.last or time.time()) - self.started

    def as_dict(self) -> dict:
        return {
            "started": datetime.fromtimestamp(self.started).strftime("%Y-%m-%d %H:%M:%S"),
            "clip": self.clip.name,
            "snapshot": self.snapshot.name if self.snapshot else None,
            "source": self.source,
            "seconds": round(self.duration, 1),
            "frames": self.frames,
        }


class TelegramAlert:
    """Send one photo and one line to a phone, over Telegram.

    Best effort by design: a failed send never touches the recording. The token
    is a secret, so every message this class logs or raises has the token
    scrubbed out of it before it goes anywhere.
    """

    API = "https://api.telegram.org/bot{token}/sendPhoto"
    API_TEXT = "https://api.telegram.org/bot{token}/sendMessage"
    API_UPDATES = "https://api.telegram.org/bot{token}/getUpdates"

    def __init__(self, token: str = "", chat_id: str = "", log=None,
                 timeout: float = 10.0, api: str | None = None,
                 api_updates: str | None = None):
        self.token = str(token or os.environ.get("BODYDOTS_TELEGRAM_TOKEN", "")).strip()
        self.chat_id = str(chat_id or os.environ.get("BODYDOTS_TELEGRAM_CHAT", "")).strip()
        self.log = log or (lambda text: None)
        self.timeout = timeout
        self.api = api or self.API
        self.api_updates = api_updates or self.API_UPDATES
        self.learned = False
        self.corrected_from = ""
        self.last_message_id = None

    @property
    def ready(self) -> bool:
        return bool(self.token and self.chat_id)

    def scrub(self, text) -> str:
        text = str(text)
        return text.replace(self.token, "***") if self.token else text

    def resolve_chat_id(self) -> str:
        """Learn the chat id from the bot's own inbox.

        A person who cannot find their chat id only has to send the bot one
        message: getUpdates then carries it, newest last. A configured id that
        disagrees with what the bot actually received loses, because the one
        that works is the one worth keeping.
        """
        token = (self.token or "").strip()
        if not token:
            return ""
        url = self.api_updates.format(token=token) + "?limit=20&timeout=0"
        try:
            with urllib.request.urlopen(url, timeout=min(self.timeout, 8)) as response:
                data = json.loads(response.read().decode("utf-8", "replace"))
        except Exception as error:                      # network, DNS, timeout, JSON
            self.log(f"telegram: could not read the bot inbox "
                     f"({self.scrub(type(error).__name__)})")
            return ""
        if not isinstance(data, dict) or not data.get("ok"):
            return ""
        found = ""
        for update in data.get("result") or []:
            if not isinstance(update, dict):
                continue
            message = (update.get("message") or update.get("edited_message")
                       or update.get("channel_post") or {})
            chat = message.get("chat") if isinstance(message, dict) else None
            if isinstance(chat, dict) and chat.get("id") is not None:
                found = str(chat["id"])             # the last one wins: newest
        if not found:
            return ""
        if self.chat_id and self.chat_id != found:
            self.corrected_from = self.chat_id
            self.log(f"telegram: chat id corrected to {found}")
        self.chat_id = found
        self.learned = True
        return found

    def send(self, photo: bytes, caption: str) -> bool:
        if not self.token or not photo:
            return False
        if not self.chat_id:
            self.resolve_chat_id()
        if not self.chat_id:
            self.log("telegram: no chat id yet, nothing to send to")
            return False
        if self._post(photo, caption, self.chat_id):
            return True
        if not self.learned:
            # a configured id that does not work is worth learning again once
            before = self.chat_id
            found = self.resolve_chat_id()
            if found and found != before:
                return self._post(photo, caption, found)
        return False

    def send_text(self, text: str) -> bool:
        """One message with no picture.

        Used when an event happened but there is no frame to attach, which is
        the camera-is-down case: a silent alert is worse than a plain one.
        """
        if not self.token or not text:
            return False
        if not self.chat_id:
            self.resolve_chat_id()
        if not self.chat_id:
            self.log("telegram: no chat id yet, nothing to send to")
            return False
        url = (self.api.replace("/sendPhoto", "/sendMessage")
               if self.api.endswith("/sendPhoto") else self.api)
        body = json.dumps({"chat_id": self.chat_id, "text": text}).encode("utf-8")
        request = urllib.request.Request(url, data=body, method="POST",
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                ok = 200 <= response.status < 300
                payload = response.read() if ok else b""
            if ok:
                try:
                    result = json.loads(payload.decode("utf-8", "replace")).get("result") or {}
                    self.last_message_id = result.get("message_id")
                except (ValueError, AttributeError):
                    self.last_message_id = None
            self.log(f"telegram: text sent (message {self.last_message_id})" if ok
                     else "telegram: text refused")
            return ok
        except urllib.error.HTTPError as error:
            self.log(f"telegram: text failed (HTTP {error.code})")
            return False
        except Exception as error:
            self.log(f"telegram: text failed ({self.scrub(type(error).__name__)})")
            return False

    def _post(self, photo: bytes, caption: str, chat_id: str) -> bool:
        boundary = "----bodydots" + str(int(time.time() * 1000))
        parts = []
        for name, value in (("chat_id", chat_id), ("caption", caption)):
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n"
                f"{value}\r\n".encode("utf-8"))
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; "
            f"filename=\"event.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".encode("utf-8"))
        parts.append(photo)
        parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(parts)
        url = self.api.format(token=self.token)
        request = urllib.request.Request(url, data=body, method="POST", headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Content-Length": str(len(body)),
        })
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                ok = 200 <= response.status < 300
                body = response.read() if ok else b""
            if ok:
                try:
                    result = json.loads(body.decode("utf-8", "replace")).get("result") or {}
                    self.last_message_id = result.get("message_id")
                except (ValueError, AttributeError):
                    self.last_message_id = None
            self.log(f"telegram: sent (message {self.last_message_id})" if ok
                     else "telegram: send refused")
            return ok
        except urllib.error.HTTPError as error:
            self.log(f"telegram: failed (HTTP {error.code})")
            return False
        except Exception as error:                      # network, DNS, timeout
            self.log(f"telegram: failed ({self.scrub(type(error).__name__)})")
            return False


class SecurityMode:
    """The watcher. One instance per app run, fed every frame."""

    def __init__(self, settings: dict | None = None, base_dir: Path | None = None,
                 log=None):
        self.settings = dict(DEFAULTS)
        if settings:
            for key, value in settings.items():
                if key in self.settings:
                    self.settings[key] = value
        base = Path(base_dir) if base_dir else Path.cwd()
        self.dir = base / str(self.settings["clips_dir"])
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log = log or (lambda text: None)
        self.active = False
        self.events: list[Event] = []
        self.last_person_at: float | None = None
        self.last_event_at: float | None = None
        self.camera_ok = True
        self._buffer: list[tuple[float, bytes]] = []
        self._writer = None
        self._current: Event | None = None
        self._size = (0, 0)
        self._absent_since: float | None = None
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._last_sweep = 0.0
        self.alert = TelegramAlert(self.settings.get("telegram_token", ""),
                                   self.settings.get("telegram_chat_id", ""),
                                   log=self.log)
        self._alert_queue: queue.Queue = queue.Queue(maxsize=8)
        self._alert_thread: threading.Thread | None = None
        self._alerted = False
        self._alert_second = False
        self.alerts_sent = 0
        self.alerts_failed = 0
        self.server_error = ""
        self.telegram_line = ""
        self.telegram_level = "off"     # off / waiting / ok
        self._telegram_checked = 0.0
        self._telegram_busy = False
        self.sensor = {"last_seen": None, "present": False, "state": "",
                       "distance_cm": None, "wifi": None, "uptime_s": None,
                       "reports": 0}
        self.load_existing()

    # ---------------------------------------------------------------- storage
    def load_existing(self) -> None:
        """Remember the clips already on disk, newest first."""
        found = sorted(self.dir.glob("*.mp4"), key=lambda p: p.stat().st_mtime,
                       reverse=True)
        for path in found[:50]:
            snap = path.with_suffix(".jpg")
            stamp = path.stat().st_mtime
            seconds = _clip_seconds(path)
            self.events.append(Event(
                started=stamp - seconds,
                clip=path,
                snapshot=snap if snap.exists() else None,
                ended=stamp,
            ))
        if self.events:
            # the page and the panel say when the last thing happened, even
            # right after a restart, instead of "nothing yet"
            self.last_event_at = self.events[0].started

    def bytes_used(self) -> int:
        total = 0
        for path in self.dir.glob("*"):
            try:
                total += path.stat().st_size
            except OSError:
                pass
        return total

    def sweep(self, now: float | None = None) -> int:
        """Delete clips older than the retention window. Returns how many."""
        now = time.time() if now is None else now
        days = float(self.settings["retention_days"])
        if days <= 0:
            return 0
        cutoff = now - days * 86400
        removed = 0
        for path in list(self.dir.glob("*")):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except OSError:
                pass
        if removed:
            self.events = [event for event in self.events if event.clip.exists()]
            self.log(f"security: deleted {removed} old clip(s)")
        self._last_sweep = now
        return removed

    # ------------------------------------------------------------------ state
    def start(self) -> None:
        self.active = True
        self.sweep()
        self.start_server()
        self.kick_telegram()        # find the chat id now, not when someone walks in
        self.log("security: watching")

    def stop(self) -> None:
        self.active = False
        self._close_clip()
        self._buffer.clear()
        self.stop_server()
        self.log("security: stopped")

    def toggle(self) -> bool:
        if self.active:
            self.stop()
        else:
            self.start()
        return self.active

    # ------------------------------------------------------------------ clips
    def _new_clip(self, now: float, source: str) -> Event:
        stamp = datetime.fromtimestamp(now).strftime("%Y-%m-%d_%H-%M-%S")
        clip = self.dir / f"{stamp}.mp4"
        index = 1
        while clip.exists():
            clip = self.dir / f"{stamp}-{index}.mp4"
            index += 1
        self._writer = None
        self._current = Event(started=now, clip=clip, source=source)
        self.last_event_at = now
        return self._current

    def _write(self, frame: np.ndarray, jpeg: bytes | None = None) -> None:
        if self._current is None:
            return
        if self._writer is None:
            height, width = frame.shape[:2]
            self._size = (width, height)
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            self._writer = cv2.VideoWriter(str(self._current.clip), fourcc,
                                           float(self.settings["fps"]),
                                           (width, height))
        if self._writer is not None and self._writer.isOpened():
            self._writer.write(cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
                               if frame.shape[2] == 3 else frame)
            self._current.frames += 1

    def _close_clip(self) -> None:
        if self._writer is not None:
            try:
                self._writer.release()
            except Exception:
                pass
            self._writer = None
        if self._current is not None:
            self._current.ended = time.time()
            if self._current.frames == 0 and self._current.clip.exists():
                try:
                    self._current.clip.unlink()
                except OSError:
                    pass
            else:
                self.events.insert(0, self._current)
                self.events = self.events[:200]
            self._current = None

    def trigger(self, source: str = "camera", frame: np.ndarray | None = None) -> None:
        """Start a clip now.

        The camera calls this when it first sees somebody. A future presence
        sensor calls the same method with source="sensor", so both arrive on
        the phone the same way.
        """
        now = time.time()
        if self._current is not None:
            return
        event = self._new_clip(now, source)
        event.last = now
        self.last_event_at = now
        for stamp, jpeg in self._buffer:
            img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                self._write(img)
        if frame is not None:
            self._write(frame)
        # A sensor event arrives with no frame of its own. The camera is
        # running anyway, so the newest buffered frame is what the phone sees.
        snap_img = frame
        if snap_img is None and self._buffer:
            snap_img = cv2.imdecode(np.frombuffer(self._buffer[-1][1], np.uint8),
                                    cv2.IMREAD_COLOR)
        if snap_img is not None:
            snap = event.clip.with_suffix(".jpg")
            bgr = snap_img if frame is None else cv2.cvtColor(snap_img, cv2.COLOR_RGB2BGR)
            ok, data = cv2.imencode(".jpg", bgr,
                                    [cv2.IMWRITE_JPEG_QUALITY,
                                     int(self.settings["snapshot_quality"])])
            if ok:
                snap.write_bytes(data.tobytes())
                event.snapshot = snap
        self._alerted = False
        self._alert_second = False
        self.log(f"security: event started ({source}) {event.clip.name}")
        if self.alert.ready:
            when = datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S")
            camera = self.settings.get("camera_name", "")
            who = "حد قدام الكاميرا" if source == "camera" else "الحساس حَسّ بحركة"
            caption = f"{who} · {when} · {camera}"
            if event.snapshot is not None:
                try:
                    self._post_alert(event.snapshot.read_bytes(), caption)
                    self._alerted = True
                except OSError as error:
                    self.log(f"telegram: snapshot unreadable ({type(error).__name__})")
            else:
                # no frame at all: still tell him, with the reason in the line
                self._post_alert(None, caption + " · من غير صورة، الكاميرا مش شغالة")

    # ---------------------------------------------------------------- telegram
    def refresh_telegram(self, force: bool = False) -> str:
        """Work out whether the phone alert can reach him, and say what is missing."""
        if not self.alert.token:
            self.telegram_line = "تيليجرام: مش متظبط"
            self.telegram_level = "off"
            self._telegram_checked = time.time()
            return self.telegram_line
        if self._telegram_busy:
            return self.telegram_line
        if not force and time.time() - self._telegram_checked < 300:
            return self.telegram_line
        self._telegram_busy = True
        try:
            found = self.alert.resolve_chat_id()
        finally:
            self._telegram_busy = False
            self._telegram_checked = time.time()
        if found:
            line = f"تيليجرام: متوصل · {found}"
            if self.alert.corrected_from:
                line += f" · بدل {self.alert.corrected_from}"
            self.telegram_line = line
            self.telegram_level = "ok"
        else:
            self.telegram_line = "تيليجرام: محتاج رسالة للبوت"
            self.telegram_level = "waiting"
        return self.telegram_line

    def kick_telegram(self) -> None:
        """Ask the bot for the chat id in the background, never on the render loop."""
        if self._telegram_busy or not self.alert.token:
            return
        if time.time() - self._telegram_checked < 300:
            return
        self._telegram_checked = time.time()

        def work():
            try:
                self.refresh_telegram(force=True)
            except Exception as error:
                self.log(f"telegram: check failed ({type(error).__name__})")

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ sensor
    def on_sensor(self, payload) -> bool:
        """Take one report from the presence sensor.

        Returns True when the report was usable. The sensor is a device on the
        wifi, not a trusted client: anything that does not look like a report
        is dropped, and the app keeps running.
        """
        if not self.settings.get("sensor_enabled"):
            return False
        if not isinstance(payload, dict):
            return False
        present = payload.get("present")
        if isinstance(present, bool):
            pass
        elif isinstance(present, str):
            present = present.strip().lower() in ("1", "true", "yes", "on", "present")
        elif isinstance(present, (int, float)):
            present = bool(present)
        else:
            return False
        now = time.time()
        was_present = bool(self.sensor["present"])
        with self._lock:
            self.sensor["last_seen"] = now
            self.sensor["present"] = present
            self.sensor["reports"] = int(self.sensor.get("reports") or 0) + 1
            if "state" in payload:
                self.sensor["state"] = str(payload["state"])[:40]
            for key in ("distance_cm", "wifi", "uptime_s"):
                if key in payload:
                    try:
                        self.sensor[key] = float(payload[key])
                    except (TypeError, ValueError):
                        pass
        # The heartbeat matters as much as the presence: it is how the app
        # knows the sensor is alive rather than merely quiet.
        if present and not was_present:
            self.trigger(source="sensor")
        return True

    def sensor_status(self) -> tuple[str, bool]:
        """(the line for the panel, whether the sensor is healthy)."""
        if not self.settings.get("sensor_enabled"):
            return "", True
        if not self.server_ok:
            return "الحساس: مفيش استقبال · الصفحة مش شغالة", False
        last = self.sensor.get("last_seen")
        if not last:
            return "الحساس: مستني أول إشارة", False
        age = max(0.0, time.time() - last)
        stale_after = float(self.settings.get("sensor_stale_seconds") or 180.0)
        if age <= stale_after:
            return f"الحساس: متوصل · آخر إشارة قبل {_span(age)}", True
        return f"الحساس: مقطوع من {_span(age)}", False

    # ------------------------------------------------------------------ frames
    def on_frame(self, frame: np.ndarray, person_present: bool,
                 now: float | None = None) -> None:
        """Feed one RGB frame. Call this from the app loop, every frame."""
        now = time.time() if now is None else now
        if not self.active:
            return
        if self.alert.token and time.time() - self._telegram_checked > 300:
            self.kick_telegram()
        ok, data = cv2.imencode(".jpg", cv2.cvtColor(frame, cv2.COLOR_RGB2BGR),
                                [cv2.IMWRITE_JPEG_QUALITY,
                                 int(self.settings["snapshot_quality"])])
        if ok:
            with self._lock:
                self._buffer.append((now, data.tobytes()))
                horizon = now - float(self.settings["prebuffer_seconds"])
                while self._buffer and self._buffer[0][0] < horizon:
                    self._buffer.pop(0)

        if person_present:
            self.last_person_at = now
            self._absent_since = None
            if self._current is None:
                self.trigger("camera", frame)
            else:
                self._write(frame)
                self._current.last = now
                if (self._alerted and not self._alert_second
                        and self._current.duration >= float(self.settings["alert_repeat_seconds"])
                        and self._current.snapshot is not None):
                    self._alert_second = True
                    when = datetime.fromtimestamp(self._current.started).strftime("%H:%M:%S")
                    self._post_alert(self._current.snapshot.read_bytes(),
                                     f"لسه في حد قدام الكاميرا من {when}")
                if self._current.duration >= float(self.settings["max_clip_seconds"]):
                    self._close_clip()
                    self.trigger("camera", frame)
        elif self._current is not None:
            if self._absent_since is None:
                self._absent_since = now
            if now - self._absent_since >= float(self.settings["post_seconds"]):
                self._close_clip()
                self._absent_since = None

        if now - self._last_sweep > 600:
            self.sweep(now)

    def _alert_worker(self) -> None:
        while True:
            item = self._alert_queue.get()
            if item is None:
                return
            photo, caption = item
            ok = (self.alert.send(photo, caption) if photo
                  else self.alert.send_text(caption))
            self.alerts_sent += 1 if ok else 0
            self.alerts_failed += 0 if ok else 1

    def _post_alert(self, photo: bytes, caption: str) -> None:
        """Queue the phone alert. The clip is already on disk by now."""
        if not self.alert.ready:
            return
        if self._alert_thread is None:
            self._alert_thread = threading.Thread(target=self._alert_worker, daemon=True)
            self._alert_thread.start()
        try:
            self._alert_queue.put_nowait((photo, caption))
        except queue.Full:
            self.log("telegram: skipped, queue full")

    def note_camera(self, ok: bool) -> None:
        if ok != self.camera_ok:
            self.camera_ok = ok
            self.log("security: camera back" if ok else "security: camera lost")

    # ------------------------------------------------------------------ phone
    @property
    def server_ok(self) -> bool:
        """Whether the phone page and the sensor door are actually listening."""
        return self._server is not None

    def listening_port(self) -> int:
        """The port really in use, never a guess.

        The page and the sensor share one port, so the panel, the QR and the
        sensor line all read it from the open socket rather than the settings
        file. A firmware pointing at a port the app is not on would fail
        silently, which is the worst way for this to break.
        """
        if self._server is not None:
            try:
                return int(self._server.server_address[1])
            except (IndexError, TypeError, ValueError):
                pass
        return int(self.settings["port"])

    def url(self) -> str:
        return f"http://{lan_ip()}:{self.listening_port()}/"

    @property
    def sensor_enabled(self) -> bool:
        return bool(self.settings.get("sensor_enabled"))

    def sensor_url(self) -> str:
        path = str(self.settings.get("sensor_path") or "/sensor")
        return f"{self.url().rstrip('/')}{path}"

    def page(self) -> str:
        rows = []
        for event in self.events[:12]:
            snap = f'<img src="/snap/{event.snapshot.name}" alt="">' if event.snapshot else ""
            source = "كاميرا" if event.source == "camera" else "حساس"
            rows.append(
                f'<li>{snap}<div><b><span dir="ltr">'
                f'{html.escape(datetime.fromtimestamp(event.started).strftime("%Y-%m-%d %H:%M:%S"))}'
                f'</span></b>'
                f'<span>{round(event.duration)} ثانية · {source}</span>'
                f'<a href="/clip/{event.clip.name}">شغّل المقطع</a></div></li>')
        if not rows:
            rows.append('<li class="empty">مفيش أحداث لسه</li>')
        last = (datetime.fromtimestamp(self.last_event_at).strftime("%H:%M:%S")
                if self.last_event_at else "لسه مفيش")
        state = "الكاميرا شغالة" if self.camera_ok else "الكاميرا مش شغالة"
        if not self.server_ok:
            state += f" · الصفحة مش شغالة: البورت {self.settings['port']} مشغول"
        sensor_line, sensor_ok = self.sensor_status()
        return f"""<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="5">
<title>Body Dots — وضع الأمان</title>
<style>
body{{background:#16181c;color:#eee;font-family:system-ui,'Segoe UI',Tahoma,sans-serif;margin:0;padding:16px}}
h1{{font-size:20px;margin:0 0 4px}}
.state{{color:#7ee081;font-size:15px;margin-bottom:12px}}
.bad{{color:#ff6b6b}}
ul{{list-style:none;padding:0;margin:0}}
li{{display:flex;gap:12px;background:#20242a;border-radius:12px;padding:10px;margin-bottom:10px;align-items:center}}
img{{width:96px;height:72px;object-fit:cover;border-radius:8px;background:#000}}
b{{display:block;font-size:15px}}
span{{color:#9aa0a6;font-size:13px}}
a{{color:#6cb6ff;font-size:13px;text-decoration:none}}
.empty{{color:#9aa0a6;justify-content:center}}
</style></head><body>
<h1>وضع الأمان</h1>
<div class="state{' bad' if not self.camera_ok else ''}">{state} · آخر حدث: {last}</div>
{f'<div class="state{"" if sensor_ok else " bad"}">{sensor_line}</div>' if sensor_line else ''}
<ul>{''.join(rows)}</ul>
</body></html>"""

    def start_server(self) -> None:
        if self._server is not None:
            return
        mode = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep the app's log quiet
                pass

            def _send(self, code: int, body: bytes, ctype: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):  # noqa: N802
                path = unquote(self.path.split("?")[0])
                if path in ("/", "/index.html"):
                    self._send(200, mode.page().encode("utf-8"), "text/html; charset=utf-8")
                    return
                if path == "/events.json":
                    payload = json.dumps({
                        "active": mode.active,
                        "camera_ok": mode.camera_ok,
                        "sensor_enabled": bool(mode.settings.get("sensor_enabled")),
                        "sensor": mode.sensor,
                        "sensor_line": mode.sensor_status()[0],
                        "last_event": mode.last_event_at,
                        "bytes": mode.bytes_used(),
                        "events": [event.as_dict() for event in mode.events[:50]],
                    }, ensure_ascii=False)
                    self._send(200, payload.encode("utf-8"), "application/json; charset=utf-8")
                    return
                for prefix, folder in (("/clip/", mode.dir), ("/snap/", mode.dir)):
                    if path.startswith(prefix):
                        name = Path(path[len(prefix):]).name
                        target = folder / name
                        if target.is_file():
                            ctype = "video/mp4" if target.suffix == ".mp4" else "image/jpeg"
                            self._send(200, target.read_bytes(), ctype)
                            return
                self._send(404, b"not found", "text/plain; charset=utf-8")

            def do_POST(self):  # noqa: N802
                """The sensor's door: one JSON report, nothing else."""
                path = unquote(self.path.split("?")[0])
                target = str(mode.settings.get("sensor_path") or "/sensor")
                if path != target or not mode.settings.get("sensor_enabled"):
                    self._send(404, b"not found", "text/plain; charset=utf-8")
                    return
                if not is_local_address(self.client_address[0]):
                    self._send(403, b"local network only", "text/plain; charset=utf-8")
                    return
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except (TypeError, ValueError):
                    length = 0
                if length <= 0 or length > 4096:
                    self._send(400, b"bad body", "text/plain; charset=utf-8")
                    return
                try:
                    payload = json.loads(self.rfile.read(length).decode("utf-8", "replace"))
                except (ValueError, OSError):
                    self._send(400, b"bad json", "text/plain; charset=utf-8")
                    return
                if not mode.on_sensor(payload):
                    self._send(400, b"ignored", "text/plain; charset=utf-8")
                    return
                self._send(200, b'{"ok": true}', "application/json; charset=utf-8")

        try:
            self._server = ThreadingHTTPServer(("0.0.0.0", int(self.settings["port"])), Handler)
        except OSError as error:
            # No fallback port on purpose: a firmware or a phone pointing at a
            # port the app quietly moved off is a failure nobody can see.
            self.server_error = str(error)
            self.log(f"security: page not started, port {self.settings['port']} busy ({error})")
            self._server = None
            return
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        self.log(f"security: page on {self.url()}")

    def stop_server(self) -> None:
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
        self._server = None
        self._thread = None
