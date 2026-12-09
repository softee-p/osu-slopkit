"""Star ratings and pp in all four modes, with mods, via rosu-pp-py (MIT).

rosu-pp is a Rust port of osu!'s own difficulty and performance code. It needs the
.osu file. When rosu-pp is not installed, or no .osu file is available (for example a
dump row without the matching file), we fall back to osutk.pp's rough osu!standard
formula and say so in the result (`engine` and `approximate`).
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from . import pp as fallback

try:  # pragma: no cover - exercised through HAVE_ROSU
    import rosu_pp_py as rosu
    HAVE_ROSU = True
except Exception:  # ImportError or a broken wheel
    rosu = None
    HAVE_ROSU = False


def _engine() -> str | None:
    if not HAVE_ROSU:
        return None
    try:
        from importlib.metadata import version
        return f"rosu-pp-py {version('rosu-pp-py')}"
    except Exception:  # frozen builds may lack package metadata
        return "rosu-pp-py"


ENGINE = _engine()

FALLBACK_ENGINE = "fallback: approximate osu!standard formula"
MOD_BITS = {"NF": 1, "EZ": 2, "TD": 4, "HD": 8, "HR": 16, "SD": 32, "DT": 64, "RX": 128, "HT": 256,
            "NC": 512 | 64, "FL": 1024, "AT": 2048, "SO": 4096, "AP": 8192, "PF": 16384 | 32, "FI": 1 << 20,
            "MR": 1 << 30, "V2": 1 << 29, "TP": 1 << 23,
            "4K": 1 << 15, "5K": 1 << 16, "6K": 1 << 17, "7K": 1 << 18, "8K": 1 << 19, "9K": 1 << 24,
            "1K": 1 << 26, "2K": 1 << 28, "3K": 1 << 27}
MODE_IDS = {"osu": 0, "std": 0, "taiko": 1, "catch": 2, "fruits": 2, "ctb": 2, "mania": 3}


def parse_mods(v) -> int:
    """'HDDT', '+HD,DT', 'hd dt', 72 or None -> mod bitmask."""
    if v is None or v == "":
        return 0
    if isinstance(v, int):
        return v
    s = str(v).strip().upper().lstrip("+")
    if s.isdigit():
        return int(s)
    if s in ("NM", "NOMOD"):
        return 0
    bits = 0
    for part in re.split(r"[^A-Z0-9]+", s):
        if not part:
            continue
        if len(part) % 2:
            raise ValueError(f"cannot read mods '{v}'")
        for i in range(0, len(part), 2):
            m = part[i:i + 2]
            if m not in MOD_BITS:
                raise ValueError(f"unknown mod '{m}'")
            bits |= MOD_BITS[m]
    return bits


def mod_clock(mods: int) -> float:
    if mods & 64:
        return 1.5
    if mods & 256:
        return 0.75
    return 1.0


def adjusted_settings(ar, od, cs, hp, mods: int = 0, clock_rate: float | None = None) -> dict:
    """AR/OD/CS/HP after HR/EZ and speed changes (osu!standard formulas)."""
    mult = 1.4 if mods & 16 else (0.5 if mods & 2 else 1.0)
    cs_mult = 1.3 if mods & 16 else (0.5 if mods & 2 else 1.0)
    ar, od, hp = (min(10.0, x * mult) if x is not None else None for x in (ar, od, hp))
    cs = min(10.0, cs * cs_mult) if cs is not None else None
    rate = clock_rate or mod_clock(mods)
    if ar is not None and rate != 1.0:
        pre = (1800 - 120 * ar if ar < 5 else 1950 - 150 * ar) / rate
        ar = (1800 - pre) / 120 if pre > 1200 else (1950 - pre) / 150
    if od is not None and rate != 1.0:
        od = (80 - (80 - 6 * od) / rate) / 6
    r = lambda x: round(x, 2) if x is not None else None
    return {"ar": r(ar), "od": r(od), "cs": r(cs), "hp": r(hp), "clock_rate": rate}


@lru_cache(maxsize=512)
def _load(path: str, mtime_ns: int):
    return rosu.Beatmap(path=path)


def load_beatmap(path: str | Path):
    p = Path(path)
    return _load(str(p), p.stat().st_mtime_ns)


def calculate(source, mods=0, clock_rate: float | None = None, mode=None, acc: float | None = None,
              combo: int | None = None, misses: int | None = None, n300: int | None = None, n100: int | None = None,
              n50: int | None = None, n_geki: int | None = None, n_katu: int | None = None, lazer: bool = False,
              slider_end_hits: int | None = None, large_tick_hits: int | None = None,
              small_tick_hits: int | None = None) -> dict:
    """source: path to a .osu file, or its text/bytes. acc is 0-1 or 0-100. Returns a dict.
    mods: bitmask/acronyms, or lazer-style [{"acronym": "DT", "settings": {"speed_change": 1.2}}].
    lazer=True scores like osu!lazer (slider heads/ends count; pass slider_end_hits and tick hits when known)."""
    if not HAVE_ROSU:
        raise RuntimeError("rosu-pp-py is not installed")
    rosu_mods = None
    if isinstance(mods, (list, tuple)):
        rosu_mods = [dict(m) for m in mods]
        bits = 0
        for m in rosu_mods:
            bits |= MOD_BITS.get(str(m.get("acronym", "")).upper(), 0)
            sc = (m.get("settings") or {}).get("speed_change")
            if sc and clock_rate is None:
                clock_rate = float(sc)
        mods = bits
    mods = parse_mods(mods)
    is_file = isinstance(source, Path) or (isinstance(source, str) and "\n" not in source and Path(source).is_file())
    bm = load_beatmap(source) if is_file else rosu.Beatmap(content=source)
    if mode is not None and mode != "":
        mid = MODE_IDS.get(str(mode).lower(), mode)
        mid = int(mid)
        if mid != int(bm.mode):
            if int(bm.mode) != 0:
                raise ValueError("only osu!standard maps can be converted to other modes")
            bm = rosu.Beatmap(content=Path(source).read_bytes()) if is_file else rosu.Beatmap(content=source)  # cached copy stays unconverted
            bm.convert((rosu.GameMode.Osu, rosu.GameMode.Taiko, rosu.GameMode.Catch, rosu.GameMode.Mania)[mid], mods)
    kw = {"mods": rosu_mods if rosu_mods is not None else mods, "lazer": lazer}
    if clock_rate:
        kw["clock_rate"] = float(clock_rate)
    diff = rosu.Difficulty(**kw).calculate(bm)
    perf_kw = dict(kw)
    if acc is not None:
        perf_kw["accuracy"] = float(acc) * (100.0 if float(acc) <= 1.0 else 1.0)
    for k, v in (("combo", combo), ("misses", misses), ("n300", n300), ("n100", n100), ("n50", n50),
                 ("n_geki", n_geki), ("n_katu", n_katu), ("slider_end_hits", slider_end_hits),
                 ("large_tick_hits", large_tick_hits), ("small_tick_hits", small_tick_hits)):
        if v is not None and v != "":
            perf_kw[k] = int(v)
    perf = rosu.Performance(**perf_kw).calculate(diff)
    settings = adjusted_settings(bm.ar, bm.od, bm.cs, bm.hp, mods, clock_rate)
    r = lambda x: round(x, 3) if x is not None else None
    return {
        "engine": ENGINE, "approximate": False, "mode": int(diff.mode), "mods": mods, "lazer": bool(lazer),
        "stars": r(diff.stars), "max_combo": diff.max_combo, "pp": r(perf.pp),
        "pp_aim": r(perf.pp_aim), "pp_speed": r(perf.pp_speed), "pp_accuracy": r(perf.pp_accuracy),
        "pp_flashlight": r(perf.pp_flashlight), "pp_difficulty": r(perf.pp_difficulty),
        "effective_miss_count": r(perf.effective_miss_count), **settings,
        "bpm": r(bm.bpm * settings["clock_rate"]),
    }


def _fallback(row, mods, acc, misses, combo, reason) -> dict | None:
    g = row.get if hasattr(row, "get") else (lambda k: row[k] if k in row.keys() else None)
    est = fallback.pp_for_map({k: g(k) for k in ("stars", "mode", "od", "ar", "circles", "sliders", "spinners", "max_combo")},
                              acc=acc if acc is not None else 1.0, misses=misses or 0, combo=combo, mods=mods)
    if not est:
        return None
    return {"engine": FALLBACK_ENGINE, "approximate": True, "reason": reason, "mode": g("mode") or 0, "mods": mods,
            "stars": g("stars"), "max_combo": g("max_combo"), "pp": est["pp"], "pp_aim": est["aim"],
            "pp_speed": est["speed"], "pp_accuracy": est["accuracy"], "pp_flashlight": None, "pp_difficulty": None,
            "formula": fallback.FORMULA_LABEL}


def osu_file_for(row, osu_files_dir: str | None = None) -> str | None:
    g = row.get if hasattr(row, "get") else (lambda k: row[k] if k in row.keys() else None)
    p = g("path")
    if p and Path(p).is_file():
        return p
    if osu_files_dir and g("beatmap_id"):
        cand = Path(osu_files_dir) / f"{g('beatmap_id')}.osu"
        if cand.is_file():
            return str(cand)
    return None


def for_map(row, osu_files_dir: str | None = None, mods=0, acc: float | None = None, misses: int | None = None,
            combo: int | None = None, **kw) -> dict | None:
    """Best available numbers for a map row: rosu-pp with the .osu file, else the labelled fallback."""
    mods = parse_mods(mods)
    path = osu_file_for(row, osu_files_dir)
    if path and HAVE_ROSU:
        try:
            return calculate(path, mods=mods, acc=acc, misses=misses, combo=combo, **kw)
        except Exception as e:  # unusual maps: fall back, but say why
            return _fallback(row, mods, acc, misses, combo, f"rosu-pp could not read the map: {e}")
    reason = "rosu-pp-py is not installed" if not HAVE_ROSU else "no .osu file for this map"
    return _fallback(row, mods, acc, misses, combo, reason)
