"""Parser for the .osu text beatmap format (file format v3 to v14).

Computes BPM (main/min/max), length, drain time, object counts and an osu!standard
max-combo estimate (circles + slider head/ticks/repeats/ends + spinners).
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field

_KV_SECTIONS = {"General", "Editor", "Metadata", "Difficulty"}
_VERSION_RE = re.compile(r"osu file format v(\d+)")


@dataclass
class TimingPoint:
    time: float
    beat_length: float
    meter: int = 4
    uninherited: bool = True


@dataclass
class HitObject:
    x: int
    y: int
    time: int
    kind: str  # circle | slider | spinner | hold
    end_time: int
    slides: int = 1
    length: float = 0.0
    combo: int = 1


@dataclass
class Beatmap:
    format_version: int
    general: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)
    difficulty: dict = field(default_factory=dict)
    timing_points: list[TimingPoint] = field(default_factory=list)
    hit_objects: list[HitObject] = field(default_factory=list)
    breaks: list[tuple[int, int]] = field(default_factory=list)
    md5: str = ""

    # ------------------------------------------------------------ derived values
    @property
    def mode(self) -> int:
        try:
            return int(self.general.get("Mode", 0))
        except ValueError:
            return 0

    def diff(self, key: str, default: float) -> float:
        try:
            return float(self.difficulty[key])
        except (KeyError, ValueError):
            return default

    @property
    def od(self) -> float: return self.diff("OverallDifficulty", 5.0)
    @property
    def cs(self) -> float: return self.diff("CircleSize", 5.0)
    @property
    def hp(self) -> float: return self.diff("HPDrainRate", 5.0)
    @property
    def ar(self) -> float:
        # Old formats (pre-v8) had no ApproachRate; it equalled OverallDifficulty.
        return self.diff("ApproachRate", self.od)

    def counts(self) -> dict:
        c = {"circles": 0, "sliders": 0, "spinners": 0, "holds": 0}
        for h in self.hit_objects:
            c[{"circle": "circles", "slider": "sliders", "spinner": "spinners", "hold": "holds"}[h.kind]] += 1
        return c

    def bpm(self) -> dict:
        unin = [t for t in self.timing_points if t.uninherited and t.beat_length > 0]
        if not unin:
            return {"main": None, "min": None, "max": None}
        end = self.hit_objects[-1].end_time if self.hit_objects else unin[-1].time
        durations: dict[float, float] = {}
        for i, t in enumerate(unin):
            nxt = unin[i + 1].time if i + 1 < len(unin) else max(end, t.time)
            bpm = round(60000.0 / t.beat_length, 3)
            durations[bpm] = durations.get(bpm, 0.0) + max(0.0, nxt - t.time)
        bpms = list(durations)
        main = max(durations.items(), key=lambda kv: kv[1])[0] if any(durations.values()) else bpms[0]
        return {"main": main, "min": min(bpms), "max": max(bpms)}

    def length_ms(self) -> int:
        if not self.hit_objects:
            return 0
        return max(h.end_time for h in self.hit_objects) - self.hit_objects[0].time

    def drain_ms(self) -> int:
        total = self.length_ms()
        return max(0, total - sum(max(0, e - s) for s, e in self.breaks))

    def max_combo(self) -> int:
        return sum(h.combo for h in self.hit_objects)

    def summary(self) -> dict:
        c = self.counts()
        b = self.bpm()
        m = self.metadata
        return {
            "format_version": self.format_version,
            "md5": self.md5,
            "artist": m.get("Artist", ""),
            "title": m.get("Title", ""),
            "creator": m.get("Creator", ""),
            "version": m.get("Version", ""),
            "beatmap_id": _int_or_none(m.get("BeatmapID")),
            "beatmapset_id": _int_or_none(m.get("BeatmapSetID")),
            "audio": self.general.get("AudioFilename", ""),
            "mode": self.mode,
            "ar": self.ar, "od": self.od, "cs": self.cs, "hp": self.hp,
            "bpm": b["main"], "bpm_min": b["min"], "bpm_max": b["max"],
            "length_s": round(self.length_ms() / 1000),
            "drain_s": round(self.drain_ms() / 1000),
            "circles": c["circles"], "sliders": c["sliders"], "spinners": c["spinners"], "holds": c["holds"],
            "max_combo": self.max_combo(),
        }


def _int_or_none(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _num(s: str, default=0.0) -> float:
    try:
        return float(s)
    except ValueError:
        return default


def parse_osu(data: bytes | str) -> Beatmap:
    if isinstance(data, bytes):
        md5 = hashlib.md5(data).hexdigest()
        text = data.decode("utf-8-sig", "replace")
    else:
        md5 = hashlib.md5(data.encode("utf-8")).hexdigest()
        text = data.lstrip("\ufeff")
    lines = text.splitlines()
    fmt = 0
    for line in lines[:5]:
        m = _VERSION_RE.search(line)
        if m:
            fmt = int(m.group(1))
            break
    bm = Beatmap(format_version=fmt, md5=md5)
    section = None
    raw_objects: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if section in _KV_SECTIONS:
            if ":" in line:
                k, v = line.split(":", 1)
                getattr(bm, section.lower() if section != "Editor" else "general").setdefault(k.strip(), v.strip())
        elif section == "Events":
            parts = line.split(",")
            if parts[0] in ("2", "Break") and len(parts) >= 3:
                bm.breaks.append((int(_num(parts[1])), int(_num(parts[2]))))
        elif section == "TimingPoints":
            p = line.split(",")
            if len(p) < 2:
                continue
            bl = _num(p[1])
            unin = (p[6].strip() == "1") if len(p) > 6 else bl > 0
            meter = int(_num(p[2], 4)) if len(p) > 2 else 4
            bm.timing_points.append(TimingPoint(_num(p[0]), bl, meter, unin))
        elif section == "HitObjects":
            raw_objects.append(line)
    bm.timing_points.sort(key=lambda t: t.time)
    for line in raw_objects:
        h = _parse_object(line, bm)
        if h:
            bm.hit_objects.append(h)
    bm.hit_objects.sort(key=lambda h: h.time)
    return bm


def _timing_at(bm: Beatmap, t: float) -> tuple[float, float]:
    """Return (beat_length_ms, slider_velocity_multiplier) in effect at time t."""
    beat, sv = 500.0, 1.0
    for tp in bm.timing_points:
        if tp.time > t + 1e-6:
            break
        if tp.uninherited and tp.beat_length > 0:
            beat, sv = tp.beat_length, 1.0
        elif tp.beat_length < 0:
            sv = min(10.0, max(0.1, -100.0 / tp.beat_length))
    return beat, sv


def _parse_object(line: str, bm: Beatmap) -> HitObject | None:
    p = line.split(",")
    if len(p) < 4:
        return None
    x, y, t, typ = int(_num(p[0])), int(_num(p[1])), int(_num(p[2])), int(_num(p[3]))
    if typ & 2 and len(p) >= 8:  # slider
        slides = max(1, int(_num(p[6], 1)))
        length = _num(p[7])
        beat, sv = _timing_at(bm, t)
        mult = bm.diff("SliderMultiplier", 1.4)
        tick_rate = bm.diff("SliderTickRate", 1.0)
        px_per_beat = mult * 100.0 * sv
        span_beats = length / px_per_beat if px_per_beat > 0 else 0
        ticks = max(0, math.ceil(span_beats * tick_rate - 0.01) - 1)
        duration = span_beats * beat * slides
        return HitObject(x, y, t, "slider", int(t + duration), slides, length, 1 + slides * (ticks + 1))
    if typ & 8:  # spinner
        end = int(_num(p[5], t)) if len(p) > 5 else t
        return HitObject(x, y, t, "spinner", end, combo=1)
    if typ & 128:  # mania hold
        end = int(_num(p[5].split(":")[0], t)) if len(p) > 5 else t
        return HitObject(x, y, t, "hold", end, combo=1)
    return HitObject(x, y, t, "circle", t, combo=1)
