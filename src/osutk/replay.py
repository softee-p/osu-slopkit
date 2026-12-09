"""Reader and writer for osu! replays (.osr).

Format: https://osu.ppy.sh/wiki/en/Client/File_formats/osr_(file_format)
The frame data is an LZMA ("alone" format) stream of "w|x|y|z" actions separated by commas:
w = ms since the previous action, x/y = cursor (0-512, 0-384), z = keys (M1=1, M2=2, K1=4, K2=8, smoke=16).
In osu!mania x holds the pressed columns as a bitmask. A final "-12345|0|0|seed" frame holds the RNG seed.
"""
from __future__ import annotations

import lzma
from bisect import bisect_left
from dataclasses import dataclass, field

from .binio import Reader, Writer
from .legacydb import MOD_TARGET_PRACTICE

SEED_MARK = -12345
LAZER_FIRST_VERSION = 30000000  # osu!lazer writes versions from 30000000 (LegacyScoreEncoder)


@dataclass
class Frame:
    w: int
    x: float
    y: float
    keys: int
    t: int = 0  # absolute time (ms), filled in by parse


@dataclass
class Replay:
    mode: int
    version: int
    beatmap_md5: str | None
    player: str | None
    replay_md5: str | None
    n300: int
    n100: int
    n50: int
    geki: int
    katu: int
    miss: int
    score: int
    max_combo: int
    perfect: bool
    mods: int
    life_bar: str | None
    timestamp: int
    frames: list[Frame] = field(default_factory=list)
    online_id: int = 0
    extra: float | None = None
    seed: int | None = None
    lazer_blob: bytes | None = None  # osu!lazer (version >= 30000001): LZMA-compressed JSON score info

    @property
    def is_lazer(self) -> bool:
        return self.version >= LAZER_FIRST_VERSION

    def lazer_info(self) -> dict | None:
        """Decoded LegacyReplaySoloScoreInfo (mods with settings, statistics, maximum_statistics, rank...)."""
        if not self.lazer_blob:
            return None
        import json
        return json.loads(lzma.decompress(self.lazer_blob, format=lzma.FORMAT_ALONE).decode("utf-8"))

    def life(self) -> list[tuple[int, float]]:
        out = []
        for part in (self.life_bar or "").split(","):
            if "|" in part:
                u, v = part.split("|", 1)
                try:
                    out.append((int(float(u)), float(v)))
                except ValueError:
                    pass
        return out

    # cursor position at time t, linearly interpolated
    def cursor_at(self, t: float) -> tuple[float, float]:
        fr = self.frames
        if not fr:
            return (256.0, 192.0)
        times = self._times()
        i = bisect_left(times, t)
        if i <= 0:
            return fr[0].x, fr[0].y
        if i >= len(fr):
            return fr[-1].x, fr[-1].y
        a, b = fr[i - 1], fr[i]
        if b.t == a.t:
            return b.x, b.y
        k = (t - a.t) / (b.t - a.t)
        return a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k

    def _times(self):
        if getattr(self, "_tcache", None) is None or len(self._tcache) != len(self.frames):
            self._tcache = [f.t for f in self.frames]
        return self._tcache


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else repr(float(v))


def parse_frames(text: str) -> tuple[list[Frame], int | None]:
    frames, seed, t = [], None, 0
    for part in text.split(","):
        if not part.strip():
            continue
        bits = part.split("|")
        if len(bits) != 4:
            continue
        w = int(float(bits[0]))
        if w == SEED_MARK:
            seed = int(float(bits[3]))
            continue
        t += w
        frames.append(Frame(w, float(bits[1]), float(bits[2]), int(float(bits[3])), t))
    return frames, seed


def frames_text(frames: list[Frame], seed: int | None) -> str:
    parts = [f"{f.w}|{_fmt(f.x)}|{_fmt(f.y)}|{f.keys}" for f in frames]
    if seed is not None:
        parts.append(f"{SEED_MARK}|0|0|{seed}")
    return ",".join(parts) + ","


def parse_osr(data: bytes) -> Replay:
    r = Reader(data)
    mode, version = r.byte(), r.int()
    bmd5, player, rmd5 = r.string(), r.string(), r.string()
    n300, n100, n50, geki, katu, miss = (r.short() for _ in range(6))
    score, combo, perfect, mods = r.int(), r.short(), r.bool(), r.int()
    life, ts = r.string(), r.long()
    n = r.sint()
    frames, seed = [], None
    if n > 0:
        raw = lzma.decompress(r.take(n), format=lzma.FORMAT_ALONE)
        frames, seed = parse_frames(raw.decode("ascii", "replace"))
    online = 0
    if not r.eof():
        online = r.long() if version >= 20140721 else r.sint()
    extra = r.double() if (mods & MOD_TARGET_PRACTICE and not r.eof()) else None
    blob = None
    if version >= LAZER_FIRST_VERSION + 1 and not r.eof():
        n2 = r.sint()
        blob = r.take(n2) if n2 > 0 else b""
    return Replay(mode, version, bmd5, player, rmd5, n300, n100, n50, geki, katu, miss, score, combo, perfect, mods,
                  life, ts, frames, online, extra, seed, blob)


def lazer_blob(info: dict) -> bytes:
    """Compress a score-info dict the way osu!lazer does (LZMA alone format with the size in the header)."""
    import json
    return lzma.compress(json.dumps(info).encode("utf-8"), format=lzma.FORMAT_ALONE)


def write_osr(rp: Replay) -> bytes:
    w = Writer().byte(rp.mode).int(rp.version).string(rp.beatmap_md5).string(rp.player).string(rp.replay_md5)
    for v in (rp.n300, rp.n100, rp.n50, rp.geki, rp.katu, rp.miss):
        w.short(v)
    w.int(rp.score).short(rp.max_combo).bool(rp.perfect).int(rp.mods).string(rp.life_bar).long(rp.timestamp)
    comp = lzma.compress(frames_text(rp.frames, rp.seed).encode("ascii"), format=lzma.FORMAT_ALONE)
    w.sint(len(comp))
    w.b += comp
    if rp.version >= 20140721:
        w.long(rp.online_id)
    else:
        w.sint(rp.online_id)
    if rp.mods & MOD_TARGET_PRACTICE:
        w.double(rp.extra or 0.0)
    if rp.lazer_blob is not None:
        w.sint(len(rp.lazer_blob))
        w.b += rp.lazer_blob
    return w.bytes()
