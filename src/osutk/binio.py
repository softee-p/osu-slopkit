"""Little-endian binary reader/writer for osu! stable .db files.

Strings use the osu! convention: 0x00 = absent, or 0x0b + ULEB128 byte length + UTF-8 bytes.
"""
from __future__ import annotations

import struct
from datetime import datetime, timedelta, timezone

_EPOCH = datetime(1, 1, 1, tzinfo=timezone.utc)


class Reader:
    def __init__(self, data: bytes):
        self.b = data
        self.p = 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.p + n > len(self.b):
            raise EOFError(f"unexpected end of data at byte {self.p} (wanted {n})")
        v = self.b[self.p:self.p + n]
        self.p += n
        return v

    def _u(self, fmt: str, n: int):
        return struct.unpack(fmt, self.take(n))[0]

    def byte(self) -> int: return self.take(1)[0]
    def bool(self) -> bool: return self.byte() != 0
    def short(self) -> int: return self._u("<H", 2)
    def int(self) -> int: return self._u("<I", 4)
    def sint(self) -> int: return self._u("<i", 4)
    def long(self) -> int: return self._u("<Q", 8)
    def slong(self) -> int: return self._u("<q", 8)
    def single(self) -> float: return self._u("<f", 4)
    def double(self) -> float: return self._u("<d", 8)

    def uleb(self) -> int:
        result = shift = 0
        while True:
            b = self.byte()
            result |= (b & 0x7F) << shift
            if not b & 0x80:
                return result
            shift += 7
            if shift > 63:
                raise ValueError("ULEB128 value too long")

    def string(self) -> str | None:
        marker = self.byte()
        if marker == 0x00:
            return None
        if marker != 0x0B:
            raise ValueError(f"bad string marker 0x{marker:02x} at byte {self.p - 1}")
        return self.take(self.uleb()).decode("utf-8", "replace")

    def eof(self) -> bool:
        return self.p >= len(self.b)


class Writer:
    def __init__(self):
        self.b = bytearray()

    def _p(self, fmt, v):
        self.b += struct.pack(fmt, v)
        return self

    def byte(self, v): return self._p("<B", v)
    def bool(self, v): return self._p("<B", 1 if v else 0)
    def short(self, v): return self._p("<H", v & 0xFFFF)
    def int(self, v): return self._p("<I", v & 0xFFFFFFFF)
    def sint(self, v): return self._p("<i", v)
    def long(self, v): return self._p("<Q", v & 0xFFFFFFFFFFFFFFFF)
    def single(self, v): return self._p("<f", v)
    def double(self, v): return self._p("<d", v)

    def uleb(self, v: int):
        if v < 0:
            raise ValueError("ULEB128 must be non-negative")
        while True:
            byte = v & 0x7F
            v >>= 7
            if v:
                self.b.append(byte | 0x80)
            else:
                self.b.append(byte)
                return self

    def string(self, s: str | None):
        if s is None:
            self.b.append(0x00)
            return self
        data = s.encode("utf-8")
        self.b.append(0x0B)
        self.uleb(len(data))
        self.b += data
        return self

    def bytes(self) -> bytes:
        return bytes(self.b)


def ticks_to_datetime(ticks: int) -> datetime | None:
    """.NET ticks (100ns since 0001-01-01 UTC) -> aware datetime, None if zero/out of range."""
    if not ticks:
        return None
    try:
        return _EPOCH + timedelta(microseconds=ticks // 10)
    except OverflowError:
        return None


def datetime_to_ticks(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    delta = dt - _EPOCH
    return (delta.days * 86400 + delta.seconds) * 10_000_000 + delta.microseconds * 10
