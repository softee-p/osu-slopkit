"""Optional client for tosu's documented local WebSocket API (https://github.com/tosuapp/tosu, README and
wiki "v2 websocket api response"). Only used when the user runs tosu themselves and turns this on.

osu-toolkit never reads game memory. tosu is a separate program the user installs; this module only listens
to the JSON that tosu already serves on the user's own computer, by default ws://127.0.0.1:24050/websocket/v2.
Only loopback addresses are accepted. Standard library only (a minimal RFC 6455 client, text frames).
"""
from __future__ import annotations

import base64
import json
import os
import socket
import struct
import threading
import time
import urllib.parse

DEFAULT_URL = "ws://127.0.0.1:24050/websocket/v2"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class TosuError(Exception):
    pass


def check_url(url: str) -> tuple[str, int, str]:
    u = urllib.parse.urlparse(url)
    if u.scheme != "ws":
        raise ValueError("tosu URL must start with ws:// (tosu runs on your own computer)")
    host = (u.hostname or "").lower()
    if host not in LOOPBACK:
        raise ValueError("tosu URL must point at this computer (127.0.0.1 or localhost)")
    return host, u.port or 24050, (u.path or "/") + (f"?{u.query}" if u.query else "")


class TosuClient:
    def __init__(self, url: str = DEFAULT_URL, timeout: float = 5.0):
        self.host, self.port, self.path = check_url(url)
        self.url = url
        self.timeout = timeout
        self.sock: socket.socket | None = None
        self._buf = b""

    def connect(self):
        try:
            s = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except OSError as e:
            raise TosuError(f"tosu is not running at {self.url} ({e.strerror or e})") from None
        key = base64.b64encode(os.urandom(16)).decode()
        s.sendall((f"GET {self.path} HTTP/1.1\r\nHost: {self.host}:{self.port}\r\nUpgrade: websocket\r\n"
                   f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = s.recv(4096)
            if not chunk:
                raise TosuError("tosu closed the connection during the handshake")
            head += chunk
        head, self._buf = head.split(b"\r\n\r\n", 1)
        status = head.split(b"\r\n", 1)[0]
        if b" 101 " not in status + b" ":
            raise TosuError(f"tosu refused the WebSocket upgrade: {status.decode(errors='replace')}")
        import hashlib
        want = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        if want not in head:
            raise TosuError("bad WebSocket handshake answer")
        self.sock = s
        return self

    def _read(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise TosuError("tosu closed the connection")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _send(self, opcode: int, payload: bytes = b""):
        mask = os.urandom(4)
        n = len(payload)
        head = bytes([0x80 | opcode])
        head += bytes([0x80 | n]) if n < 126 else (bytes([0x80 | 126]) + struct.pack(">H", n))
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def recv_json(self) -> dict:
        """Next JSON message (handles ping/pong, fragmented text frames and close)."""
        parts = []
        while True:
            b1, b2 = self._read(2)
            fin, op = b1 & 0x80, b1 & 0x0F
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 0x9:
                self._send(0xA, data)
                continue
            if op == 0x8:
                raise TosuError("tosu closed the connection")
            if op in (0x1, 0x0):
                parts.append(data)
                if fin:
                    return json.loads(b"".join(parts).decode("utf-8"))

    def close(self):
        if self.sock:
            try:
                self._send(0x8, struct.pack(">H", 1000))
            except OSError:
                pass
            self.sock.close()
            self.sock = None


def _g(d, *path, default=None):
    for p in path:
        if not isinstance(d, dict) or p not in d:
            return default
        d = d[p]
    return d


def normalize(msg: dict) -> dict:
    """Pick what the overlay shows from a tosu v2 message (falls back to the gosumemory-style v1 shape)."""
    if "menu" in msg and "gameplay" in msg:  # v1 /ws
        bm = _g(msg, "menu", "bm", default={})
        md = _g(bm, "metadata", default={})
        gp = msg["gameplay"]
        return {"source": "tosu v1", "state": _g(msg, "menu", "state"), "state_name": None,
                "map": {"artist": md.get("artist"), "title": md.get("title"), "version": md.get("difficulty"),
                        "mapper": md.get("mapper"), "stars": _g(bm, "stats", "fullSR"), "md5": bm.get("md5")},
                "play": {"player": gp.get("name"), "accuracy": gp.get("accuracy"), "combo": _g(gp, "combo", "current"),
                         "max_combo": _g(gp, "combo", "max"), "pp": _g(gp, "pp", "current"), "pp_fc": _g(gp, "pp", "fc"),
                         "misses": _g(gp, "hits", "0"), "ur": _g(gp, "hits", "unstableRate"), "mods": _g(msg, "menu", "mods", "str"),
                         "score": gp.get("score")}}
    play = msg.get("play") or {}
    bm = msg.get("beatmap") or {}
    return {"source": "tosu v2", "state": _g(msg, "state", "number"), "state_name": _g(msg, "state", "name"),
            "map": {"artist": bm.get("artist"), "title": bm.get("title"), "version": bm.get("version"), "mapper": bm.get("mapper"),
                    "stars": _g(bm, "stats", "stars", "total"), "md5": bm.get("checksum")},
            "play": {"player": play.get("playerName"), "accuracy": play.get("accuracy"), "combo": _g(play, "combo", "current"),
                     "max_combo": _g(play, "combo", "max"), "pp": _g(play, "pp", "current"), "pp_fc": _g(play, "pp", "fc"),
                     "misses": _g(play, "hits", "0"), "ur": play.get("unstableRate"), "mods": _g(play, "mods", "name"),
                     "score": play.get("score")}}


class TosuBridge:
    """Background thread that keeps the latest normalized tosu state for the local overlay.
    Reconnects every few seconds while tosu is not running. Off unless the user starts it."""

    def __init__(self, url: str = DEFAULT_URL, retry: float = 3.0):
        check_url(url)
        self.url, self.retry = url, retry
        self.latest: dict | None = None
        self.status = "starting"
        self.error: str | None = None
        self.updated = 0.0
        self.messages = 0
        self._stop = threading.Event()
        self._client: TosuClient | None = None
        self.thread = threading.Thread(target=self._run, daemon=True, name="tosu-bridge")

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self._client:
            self._client.close()

    def _run(self):
        while not self._stop.is_set():
            try:
                self._client = TosuClient(self.url).connect()
                self.status, self.error = "connected", None
                while not self._stop.is_set():
                    self.latest = normalize(self._client.recv_json())
                    self.updated = time.time()
                    self.messages += 1
            except (TosuError, OSError, ValueError) as e:
                self.status, self.error = "waiting for tosu", str(e)
            finally:
                if self._client:
                    self._client.close()
                    self._client = None
            self._stop.wait(self.retry)

    def snapshot(self) -> dict:
        return {"enabled": True, "connected": self.status == "connected", "url": self.url, "status": self.status, "error": self.error,
                "age_s": round(time.time() - self.updated, 2) if self.updated else None,
                "messages": self.messages, "live": self.latest}
