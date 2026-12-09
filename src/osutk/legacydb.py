"""Readers and writers for osu! stable databases: scores.db, collection.db, osu!.db.

Format reference: https://github.com/ppy/osu/wiki/Legacy-database-file-structure
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

from .binio import Reader, Writer

MOD_TARGET_PRACTICE = 1 << 23
MODES = {0: "osu", 1: "taiko", 2: "catch", 3: "mania"}

_MOD_NAMES = [
    (1, "NF"), (2, "EZ"), (4, "TD"), (8, "HD"), (16, "HR"), (32, "SD"), (64, "DT"), (128, "RX"),
    (256, "HT"), (512, "NC"), (1024, "FL"), (2048, "AT"), (4096, "SO"), (8192, "AP"), (16384, "PF"),
    (1 << 20, "FI"), (1 << 23, "TP"), (1 << 29, "V2"), (1 << 30, "MR"),
]


def mods_to_str(mods: int) -> str:
    names = [n for bit, n in _MOD_NAMES if mods & bit]
    if "NC" in names and "DT" in names:
        names.remove("DT")
    if "PF" in names and "SD" in names:
        names.remove("SD")
    return "".join(names) or "NM"


# ---------------------------------------------------------------- scores.db
@dataclass
class Score:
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
    timestamp: int  # .NET ticks
    online_id: int
    extra: float | None = None  # Target Practice total accuracy
    blank: str | None = None    # "should always be empty"
    marker: int = 0xFFFFFFFF

    def to_dict(self):
        return asdict(self)


def read_scores(data: bytes) -> tuple[int, list[Score]]:
    r = Reader(data)
    version = r.int()
    out: list[Score] = []
    for _ in range(r.int()):
        r.string()  # beatmap md5 (repeated inside each score)
        for _ in range(r.int()):
            mode = r.byte()
            sv = r.int()
            bmd5 = r.string()
            player = r.string()
            rmd5 = r.string()
            n300, n100, n50, geki, katu, miss = (r.short() for _ in range(6))
            score = r.int()
            combo = r.short()
            perfect = r.bool()
            mods = r.int()
            blank = r.string()
            ts = r.long()
            marker = r.int()
            online = r.long()
            extra = r.double() if mods & MOD_TARGET_PRACTICE else None
            out.append(Score(mode, sv, bmd5, player, rmd5, n300, n100, n50, geki, katu, miss,
                             score, combo, perfect, mods, ts, online, extra, blank, marker))
    return version, out


def write_scores(version: int, scores: list[Score]) -> bytes:
    groups: dict[str | None, list[Score]] = {}
    for s in scores:
        groups.setdefault(s.beatmap_md5, []).append(s)
    w = Writer().int(version).int(len(groups))
    for md5, items in groups.items():
        w.string(md5).int(len(items))
        for s in items:
            w.byte(s.mode).int(s.version).string(s.beatmap_md5).string(s.player).string(s.replay_md5)
            for v in (s.n300, s.n100, s.n50, s.geki, s.katu, s.miss):
                w.short(v)
            w.int(s.score).short(s.max_combo).bool(s.perfect).int(s.mods).string(s.blank)
            w.long(s.timestamp).int(s.marker).long(s.online_id)
            if s.mods & MOD_TARGET_PRACTICE:
                w.double(s.extra or 0.0)
    return w.bytes()


# ---------------------------------------------------------------- collection.db
@dataclass
class Collection:
    name: str
    md5s: list[str] = field(default_factory=list)


def read_collections(data: bytes) -> tuple[int, list[Collection]]:
    r = Reader(data)
    version = r.int()
    cols = []
    for _ in range(r.int()):
        name = r.string() or ""
        md5s = [r.string() or "" for _ in range(r.int())]
        cols.append(Collection(name, md5s))
    return version, cols


def write_collections(version: int, collections: list[Collection]) -> bytes:
    w = Writer().int(version).int(len(collections))
    for c in collections:
        w.string(c.name).int(len(c.md5s))
        for m in c.md5s:
            w.string(m)
    return w.bytes()


# ---------------------------------------------------------------- osu!.db
V_FLOAT_DIFF = 20140609   # AR/CS/HP/OD become Single, star ratings appear
V_NO_SIZE = 20191106      # entry size prefix removed
V_FLOAT_STARS = 20250107  # star pairs become Int-Float (were Int-Double)


@dataclass
class OsuDb:
    version: int
    folder_count: int
    account_unlocked: bool
    unlock_date: int
    player: str | None
    beatmaps: list[dict]
    permissions: int


def _read_star_pairs(r: Reader) -> dict[int, float]:
    out = {}
    for _ in range(r.int()):
        if r.byte() != 0x08:
            raise ValueError("bad star-rating pair marker")
        mods = r.int()
        kind = r.byte()
        if kind == 0x0C:
            out[mods] = r.single()
        elif kind == 0x0D:
            out[mods] = r.double()
        else:
            raise ValueError(f"bad star-rating value marker 0x{kind:02x}")
    return out


def _read_osudb_beatmap(r: Reader, v: int) -> dict:
    if v < V_NO_SIZE:
        r.int()
    m: dict = {}
    for k in ("artist", "artist_unicode", "title", "title_unicode", "creator", "version",
              "audio_file", "md5", "osu_file"):
        m[k] = r.string()
    m["status"] = r.byte()
    m["circles"], m["sliders"], m["spinners"] = r.short(), r.short(), r.short()
    m["modified"] = r.long()
    rd = r.single if v >= V_FLOAT_DIFF else r.byte
    m["ar"], m["cs"], m["hp"], m["od"] = rd(), rd(), rd(), rd()
    m["slider_velocity"] = r.double()
    if v >= V_FLOAT_DIFF:
        m["stars"] = {name: _read_star_pairs(r) for name in ("osu", "taiko", "catch", "mania")}
    else:
        m["stars"] = {}
    m["drain_s"], m["total_ms"], m["preview_ms"] = r.int(), r.int(), r.int()
    m["timing_points"] = [(r.double(), r.double(), r.bool()) for _ in range(r.int())]
    m["difficulty_id"], m["beatmapset_id"], m["thread_id"] = r.int(), r.int(), r.int()
    m["grades"] = [r.byte() for _ in range(4)]
    m["local_offset"] = r.short()
    m["stack_leniency"] = r.single()
    m["mode"] = r.byte()
    m["source"], m["tags"] = r.string(), r.string()
    m["online_offset"] = r.short()
    m["title_font"] = r.string()
    m["unplayed"] = r.bool()
    m["last_played"] = r.long()
    m["osz2"] = r.bool()
    m["folder"] = r.string()
    m["last_checked"] = r.long()
    m["ignore_sound"], m["ignore_skin"], m["disable_storyboard"], m["disable_video"], m["visual_override"] = (
        r.bool(), r.bool(), r.bool(), r.bool(), r.bool())
    if v < V_FLOAT_DIFF:
        r.short()
    m["last_modified2"] = r.int()
    m["mania_scroll"] = r.byte()
    return m


def read_osudb(data: bytes) -> OsuDb:
    r = Reader(data)
    v = r.int()
    folder_count = r.int()
    unlocked = r.bool()
    unlock_date = r.long()
    player = r.string()
    maps = [_read_osudb_beatmap(r, v) for _ in range(r.int())]
    perms = r.int() if not r.eof() else 0
    return OsuDb(v, folder_count, unlocked, unlock_date, player, maps, perms)


def write_osudb(db: OsuDb) -> bytes:
    """Writer used for fixtures and round-trip tests. Supports versions >= 20191106."""
    v = db.version
    if v < V_NO_SIZE:
        raise ValueError("writer supports osu!.db version >= 20191106 only")
    w = Writer().int(v).int(db.folder_count).bool(db.account_unlocked).long(db.unlock_date)
    w.string(db.player).int(len(db.beatmaps))
    for m in db.beatmaps:
        for k in ("artist", "artist_unicode", "title", "title_unicode", "creator", "version",
                  "audio_file", "md5", "osu_file"):
            w.string(m.get(k))
        w.byte(m.get("status", 0)).short(m.get("circles", 0)).short(m.get("sliders", 0)).short(m.get("spinners", 0))
        w.long(m.get("modified", 0))
        for k in ("ar", "cs", "hp", "od"):
            w.single(m.get(k, 5.0))
        w.double(m.get("slider_velocity", 1.4))
        stars = m.get("stars", {})
        for name in ("osu", "taiko", "catch", "mania"):
            pairs = stars.get(name, {})
            w.int(len(pairs))
            for mods, sr in pairs.items():
                w.byte(0x08).int(mods)
                if v >= V_FLOAT_STARS:
                    w.byte(0x0C).single(sr)
                else:
                    w.byte(0x0D).double(sr)
        w.int(m.get("drain_s", 0)).int(m.get("total_ms", 0)).int(m.get("preview_ms", 0))
        tps = m.get("timing_points", [])
        w.int(len(tps))
        for bpm, off, unin in tps:
            w.double(bpm).double(off).bool(unin)
        w.int(m.get("difficulty_id", 0)).int(m.get("beatmapset_id", 0)).int(m.get("thread_id", 0))
        for g in m.get("grades", [9, 9, 9, 9]):
            w.byte(g)
        w.short(m.get("local_offset", 0)).single(m.get("stack_leniency", 0.7)).byte(m.get("mode", 0))
        w.string(m.get("source")).string(m.get("tags")).short(m.get("online_offset", 0)).string(m.get("title_font"))
        w.bool(m.get("unplayed", True)).long(m.get("last_played", 0)).bool(m.get("osz2", False))
        w.string(m.get("folder")).long(m.get("last_checked", 0))
        for k in ("ignore_sound", "ignore_skin", "disable_storyboard", "disable_video", "visual_override"):
            w.bool(m.get(k, False))
        w.int(m.get("last_modified2", 0)).byte(m.get("mania_scroll", 0))
    w.int(db.permissions)
    return w.bytes()


# ---------------------------------------------------------------- accuracy / grade
def accuracy(mode: int, n300: int, n100: int, n50: int, geki: int, katu: int, miss: int) -> float:
    if mode == 1:
        total = n300 + n100 + miss
        return (n300 + 0.5 * n100) / total if total else 0.0
    if mode == 2:
        total = n300 + n100 + n50 + katu + miss
        return (n300 + n100 + n50) / total if total else 0.0
    if mode == 3:
        total = geki + n300 + katu + n100 + n50 + miss
        return (300 * (geki + n300) + 200 * katu + 100 * n100 + 50 * n50) / (300 * total) if total else 0.0
    total = n300 + n100 + n50 + miss
    return (300 * n300 + 100 * n100 + 50 * n50) / (300 * total) if total else 0.0


def grade(mode: int, n300: int, n100: int, n50: int, geki: int, katu: int, miss: int, mods: int = 0) -> str:
    acc = accuracy(mode, n300, n100, n50, geki, katu, miss)
    silver = bool(mods & (8 | 1024))
    if acc >= 1.0:
        return "SSH" if silver else "SS"
    if mode == 0:
        total = n300 + n100 + n50 + miss
        if not total:
            return "D"
        r300, r50 = n300 / total, n50 / total
        if r300 > 0.9 and r50 < 0.01 and miss == 0:
            return "SH" if silver else "S"
        if (r300 > 0.8 and miss == 0) or r300 > 0.9:
            return "A"
        if (r300 > 0.7 and miss == 0) or r300 > 0.8:
            return "B"
        return "C" if r300 > 0.6 else "D"
    # approximate for other modes, by accuracy
    for cut, g in ((0.95, "S"), (0.90, "A"), (0.80, "B"), (0.70, "C")):
        if acc >= cut:
            return ("SH" if silver else "S") if g == "S" else g
    return "D"
