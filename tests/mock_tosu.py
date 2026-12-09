"""A tiny tosu stand-in for tests: a WebSocket server on 127.0.0.1 that sends tosu v2-shaped JSON."""
import base64
import hashlib
import json
import socket
import struct
import threading


def v2_message(acc=97.5, combo=321, pp=187.4, misses=2, state=2, name="play"):
    return {"state": {"number": state, "name": name},
            "beatmap": {"checksum": "b5959a5fe1468e64fdeabbad85093f38", "artist": "Lib Fixtures", "title": "Alpha",
                        "version": "Normal", "mapper": "fixture-bot", "stats": {"stars": {"live": 4.1, "total": 5.25}, "ar": {"converted": 9}}},
            "play": {"playerName": "fixture_player", "accuracy": acc, "combo": {"current": combo, "max": combo + 10},
                     "pp": {"current": pp, "fc": pp + 40}, "hits": {"0": misses, "50": 0, "100": 4, "300": 400},
                     "mods": {"number": 8, "name": "HD"}, "unstableRate": 101.5, "score": 1234567}}


def frame(op, payload: bytes, fin=True):
    n = len(payload)
    head = bytes([(0x80 if fin else 0) | op])
    head += bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n) if n < 65536 else bytes([127]) + struct.pack(">Q", n)
    return head + payload


class MockTosu:
    """Accepts WebSocket clients; for each one sends a ping, then one fragmented message, then whole ones."""

    def __init__(self, path="/websocket/v2", messages=None, interval=0.05, forever=False):
        self.path, self.interval, self.forever = path, interval, forever
        self.messages = messages or [v2_message(), v2_message(acc=96.0, combo=400, pp=201.0, misses=3)]
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self.url = f"ws://127.0.0.1:{self.port}{path}"
        self.pongs = 0
        self.requests = []
        self._stop = threading.Event()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        self.sock.settimeout(0.2)
        while not self._stop.is_set():
            try:
                c, _ = self.sock.accept()
            except OSError:
                continue
            threading.Thread(target=self._client, args=(c,), daemon=True).start()

    def _client(self, c):
        try:
            c.settimeout(5)
            head = b""
            while b"\r\n\r\n" not in head:
                head += c.recv(4096)
            line = head.split(b"\r\n")[0].decode()
            self.requests.append(line)
            if f" {self.path} " not in line:
                c.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
                return
            key = next(l.split(b":", 1)[1].strip() for l in head.split(b"\r\n") if l.lower().startswith(b"sec-websocket-key"))
            acc = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
            c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + acc + b"\r\n\r\n")
            c.sendall(frame(0x9, b"hi"))
            first = json.dumps(self.messages[0]).encode()
            c.sendall(frame(0x1, first[:20], fin=False) + frame(0x0, first[20:]))
            i = 1
            while not self._stop.is_set():
                if i >= len(self.messages) and not self.forever:
                    break
                c.sendall(frame(0x1, json.dumps(self.messages[i % len(self.messages)]).encode()))
                i += 1
                c.settimeout(self.interval)
                try:  # read the client's pong (masked) if it arrived
                    d = c.recv(64)
                    if d and d[0] & 0x0F == 0xA:
                        self.pongs += 1
                except OSError:
                    pass
            self._stop.wait(0.5)
        except OSError:
            pass
        finally:
            c.close()

    def close(self):
        self._stop.set()
        self.sock.close()
