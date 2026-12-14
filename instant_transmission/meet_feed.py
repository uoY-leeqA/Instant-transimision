"""Optional loopback-only audio/video output for a browser presentation tab."""
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from secrets import token_urlsafe
from threading import Condition, Thread
from time import monotonic
import json

import cv2
import numpy as np

from .config import ROOT


class MeetFeed:
    def __init__(self):
        self.condition = Condition()
        self.server = None
        self.worker = None
        self.url = ""
        self.blank = np.zeros((360, 640, 3), dtype=np.uint8)
        self.frame = None
        self.jpeg = None
        self.serial = 0
        self.events = deque(maxlen=32)
        self.event_id = 0
        self.settings = None
        self.listeners = 0
        self.viewers = 0

    def start(self):
        if self.server is not None:
            return self.url
        server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        server.prefix = "/" + token_urlsafe(24) + "/"
        self.server = server
        self.url = f"http://127.0.0.1:{server.server_port}{server.prefix}"
        Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
        self.worker = Thread(target=self._encode, args=(server,), daemon=True)
        self.worker.start()
        return self.url

    def close(self):
        with self.condition:
            server = self.server
            self.server = None
            self.url = ""
            self.frame = self.jpeg = None
            self.events.clear()
            self.condition.notify_all()
        if server is not None:
            server.shutdown()
            server.server_close()
            self.worker.join(timeout=1)

    def publish(self, frame, settings):
        if self.server is not None:
            with self.condition:
                self.frame = self.blank if frame is None else frame
                self.settings = settings
                self.condition.notify_all()

    def play(self, side, part, settings):
        if not settings.sound_enabled or side not in ("out", "in", "crow_out", "crow_in") or not self.listeners:
            return
        with self.condition:
            self.event_id += 1
            self.events.append((self.event_id, f"{side}_{part}", settings.volume))
            self.condition.notify_all()

    def _encode(self, server):
        old = None
        while True:
            with self.condition:
                self.condition.wait_for(lambda: self.server is not server or
                                        (self.viewers and self.frame is not None and self.frame is not old))
                if self.server is not server:
                    return
                old = self.frame
            height, width = old.shape[:2]
            frame = old if width <= 1280 else cv2.resize(old, (1280, round(height * 1280 / width)))
            ready, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
            if ready:
                with self.condition:
                    if self.server is server:
                        self.serial += 1
                        self.jpeg = encoded.tobytes()
                        self.condition.notify_all()

    def _handler(self):
        feed = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, _format, *_args):
                return

            def do_GET(self):
                prefix = self.server.prefix
                host = f"127.0.0.1:{self.server.server_port}"
                if self.headers.get("Host") != host or not self.path.startswith(prefix):
                    self.send_error(404)
                    return
                self.connection.settimeout(4)
                route = self.path[len(prefix):].split("?", 1)[0]
                try:
                    if route == "":
                        self._file(ROOT / "assets" / "meet_feed.html", "text/html; charset=utf-8")
                    elif route == "video":
                        self._video()
                    elif route == "events":
                        self._events()
                    elif route in {f"{side}_{part}" for side in ("out", "in", "crow_out", "crow_in") for part in ("lead", "hit")}:
                        self._sound(route)
                    else:
                        self.send_error(404)
                except (BrokenPipeError, ConnectionResetError, TimeoutError):
                    pass

            def _headers(self, content_type, length=None):
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                if length is None:
                    self.send_header("Connection", "close")
                    self.close_connection = True
                else:
                    self.send_header("Content-Length", str(length))
                self.end_headers()

            def _file(self, path, content_type):
                try:
                    with path.open("rb") as stream:
                        content = stream.read(8 * 1024 * 1024 + 1)
                except OSError:
                    self.send_error(404)
                    return
                if len(content) > 8 * 1024 * 1024:
                    self.send_error(413)
                    return
                self._headers(content_type, len(content))
                self.wfile.write(content)

            def _sound(self, route):
                settings = feed.settings
                custom = ""
                if settings is not None:
                    custom = {"out_hit": settings.out_sound, "in_hit": settings.in_sound}.get(route.removeprefix("crow_"), "")
                path = ROOT / Path(custom).expanduser() if custom else None
                if path is not None and path.suffix.lower() in (".wav", ".mp3"):
                    try:
                        usable = 0 < path.stat().st_size <= 8 * 1024 * 1024 and path.is_file()
                    except OSError:
                        usable = False
                    if usable:
                        self._file(path, "audio/mpeg" if path.suffix.lower() == ".mp3" else "audio/wav")
                        return
                supplied = ROOT / "assets" / "transmission_hit.wav"
                if route in ("out_hit", "in_hit") and supplied.is_file():
                    self._file(supplied, "audio/wav")
                else:
                    self._file(ROOT / "assets" / f"{route}.wav", "audio/wav")

            def _video(self):
                self._headers("multipart/x-mixed-replace; boundary=frame")
                with feed.condition:
                    feed.viewers += 1
                    feed.condition.notify_all()
                index = -1
                try:
                    while feed.server is self.server:
                        with feed.condition:
                            feed.condition.wait_for(lambda: feed.server is not self.server or feed.serial != index,
                                                    timeout=2)
                            if feed.server is not self.server:
                                break
                            index, jpeg = feed.serial, feed.jpeg
                        if jpeg:
                            headers = f"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n"
                            self.wfile.write(headers.encode("ascii") + jpeg + b"\r\n")
                finally:
                    with feed.condition:
                        feed.viewers -= 1

            def _events(self):
                self._headers("text/event-stream")
                with feed.condition:
                    cursor = feed.event_id
                    feed.listeners += 1
                try:
                    self.wfile.write(b": connected\n\n")
                    while feed.server is self.server:
                        with feed.condition:
                            feed.condition.wait_for(lambda: feed.server is not self.server or feed.event_id > cursor,
                                                    timeout=1.5)
                            if feed.server is not self.server:
                                break
                            events = [event for event in feed.events if event[0] > cursor]
                            cursor = feed.event_id
                        for _, name, volume in events:
                            body = json.dumps([name, volume])
                            self.wfile.write(f"data: {body}\n\n".encode("utf-8"))
                        if not events:
                            self.wfile.write(b": keepalive\n\n")
                finally:
                    with feed.condition:
                        feed.listeners -= 1

        return Handler
