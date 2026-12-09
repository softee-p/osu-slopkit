"""Practice map generator (osu-trainer style), working on the .osu text itself.

- rate change: every time in the file is divided by the rate (objects, timing points, breaks,
  spinner and hold ends, preview point) and uninherited beat lengths are divided too, so the map
  plays faster at 1.0x in osu!. Audio is rendered with ffmpeg: `atempo` (or `rubberband`) keeps
  the pitch, `asetrate` changes it like Nightcore.
- AR/OD/CS/HP: set directly, or `scale_ar`/`scale_od` to keep the *feel* a DT-like speed-up would
  give (the approach time and hit windows shrink with the rate, so the number goes up).
- cut: keep only the objects that start inside a time range (times stay where they are, so the
  original audio still lines up).

Generated files are new difficulties with BeatmapID 0, BeatmapSetID -1, an "osutk" version name
that is unique in the target folder (so a unique MD5), and the tag osutk-generated. They go into a
separate folder; nothing existing is ever overwritten.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .osufile import parse_osu

SECTION_RE = re.compile(r"^\[(\w+)\]\s*$")
GEN_TAG = "osutk-generated"


# ------------------------------------------------------------------ AR / OD maths
def ar_to_ms(ar: float) -> float:
    return 1200 + 600 * (5 - ar) / 5 if ar < 5 else 1200 - 750 * (ar - 5) / 5


def ms_to_ar(ms: float) -> float:
    return 5 - (ms - 1200) / 120 if ms > 1200 else 5 + (1200 - ms) / 150


def od_to_ms(od: float) -> float:  # osu!standard 300 window
    return 80 - 6 * od


def ms_to_od(ms: float) -> float:
    return (80 - ms) / 6


def scaled_ar(ar: float, rate: float) -> float:
    """The AR a map needs at 1.0x to feel like `ar` played at `rate` (what DT does to AR)."""
    return round(min(11.0, ms_to_ar(ar_to_ms(ar) / rate)), 2)


def scaled_od(od: float, rate: float) -> float:
    return round(min(11.11, ms_to_od(od_to_ms(od) / rate)), 2)


# ------------------------------------------------------------------ text helpers
def split_sections(text: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    head, sections, cur = [], [], None
    for line in text.replace("\r\n", "\n").split("\n"):
        m = SECTION_RE.match(line.strip())
        if m:
            cur = (m.group(1), [])
            sections.append(cur)
        elif cur is None:
            head.append(line)
        else:
            cur[1].append(line)
    return head, sections


def join_sections(head, sections) -> str:
    out = list(head)
    for name, lines in sections:
        out.append(f"[{name}]")
        out.extend(lines)
    return "\r\n".join(out).rstrip("\r\n") + "\r\n"


def _kv(lines: list[str]) -> dict:
    d = {}
    for ln in lines:
        if ":" in ln and not ln.startswith("//"):
            k, v = ln.split(":", 1)
            d[k.strip()] = v.strip()
    return d


def _set_kv(lines: list[str], key: str, value, sep=":") -> list[str]:
    out, done = [], False
    for ln in lines:
        if ":" in ln and ln.split(":", 1)[0].strip() == key:
            if not done:
                out.append(f"{key}{sep}{value}")
                done = True
            continue
        out.append(ln)
    if not done:
        # insert before trailing blank lines
        i = len(out)
        while i > 0 and not out[i - 1].strip():
            i -= 1
        out.insert(i, f"{key}{sep}{value}")
    return out


def _num(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".") if v != int(v) else str(int(v))


def fmt_time(ms: float) -> str:
    ms = max(0, int(ms))
    return f"{ms // 60000}:{ms // 1000 % 60:02d}"


def parse_range(s: str) -> tuple[int, int]:
    """'1:02-1:20', '62000-80000' (ms) or '62.5s-80s' -> (start_ms, end_ms)."""
    def one(p: str) -> int:
        p = p.strip()
        if ":" in p:
            m, sec = p.split(":", 1)
            return int(round((int(m) * 60 + float(sec)) * 1000))
        if p.endswith("s"):
            return int(round(float(p[:-1]) * 1000))
        return int(float(p))
    a, b = s.split("-", 1)
    lo, hi = one(a), one(b)
    if hi <= lo:
        raise ValueError("the end of the range must be after the start")
    return lo, hi


# ------------------------------------------------------------------ the transform
def transform(text: str, rate: float = 1.0, ar=None, od=None, cs=None, hp=None, scale_ar=False, scale_od=False,
              cut: tuple[int, int] | None = None, audio_filename: str | None = None, version: str | None = None) -> str:
    """Return a new .osu text. Does not touch the input."""
    if not 0.25 <= rate <= 4:
        raise ValueError("rate must be between 0.25 and 4")
    head, sections = split_sections(text)
    names = {n for n, _ in sections}
    for need in ("General", "Metadata", "Difficulty", "HitObjects"):
        if need not in names:
            sections.append((need, [""]))
    bm = parse_osu(text)
    mode = bm.mode
    T = (lambda t: int(round(float(t) / rate)))
    out = []
    for name, lines in sections:
        if name == "General":
            kv = _kv(lines)
            if audio_filename:
                lines = _set_kv(lines, "AudioFilename", f" {audio_filename}")
            if "PreviewTime" in kv or cut:
                pv = cut[0] if cut else float(kv.get("PreviewTime", -1))
                lines = _set_kv(lines, "PreviewTime", f" {T(pv) if pv >= 0 else -1}")
        elif name == "Editor":
            lines = [ln for ln in lines if not ln.startswith("Bookmarks")]
        elif name == "Metadata":
            kv = _kv(lines)
            lines = _set_kv(lines, "Version", version or kv.get("Version", "Normal"))
            lines = _set_kv(lines, "BeatmapID", 0)
            lines = _set_kv(lines, "BeatmapSetID", -1)
            tags = kv.get("Tags", "")
            if GEN_TAG not in tags.split():
                lines = _set_kv(lines, "Tags", (tags + " " + GEN_TAG).strip())
        elif name == "Difficulty":
            kv = _kv(lines)
            cur_od = float(kv.get("OverallDifficulty", 5))
            cur_ar = float(kv.get("ApproachRate", cur_od))
            new_ar = ar if ar is not None else (scaled_ar(cur_ar, rate) if scale_ar else cur_ar)
            new_od = od if od is not None else (scaled_od(cur_od, rate) if scale_od else cur_od)
            if mode != 3:
                lines = _set_kv(lines, "ApproachRate", _num(max(0, min(11, new_ar))))
            lines = _set_kv(lines, "OverallDifficulty", _num(max(0, min(11.11, new_od))))
            if cs is not None:
                if mode == 3:
                    raise ValueError("CS is the key count in osu!mania and cannot be changed")
                lines = _set_kv(lines, "CircleSize", _num(max(0, min(10, cs))))
            if hp is not None:
                lines = _set_kv(lines, "HPDrainRate", _num(max(0, min(10, hp))))
        elif name == "Events":
            kept = []
            for ln in lines:
                s = ln.strip()
                if not s or s.startswith("//"):
                    kept.append(ln)
                    continue
                if ln[:1] in (" ", "_"):
                    continue  # storyboard command lines
                parts = s.split(",")
                kind = parts[0]
                if kind in ("0",):  # background
                    kept.append(ln)
                elif kind in ("2", "Break") and len(parts) >= 3:
                    a, b = float(parts[1]), float(parts[2])
                    if cut and (b < cut[0] or a > cut[1]):
                        continue
                    kept.append(f"{kind},{T(a)},{T(b)}")
                # videos, samples and storyboard sprites are dropped: they are not copied with the map
            lines = kept
        elif name == "TimingPoints":
            new = []
            for ln in lines:
                parts = ln.strip().split(",")
                if len(parts) < 2 or not parts[0].strip():
                    new.append(ln)
                    continue
                t, bl = float(parts[0]), float(parts[1])
                unin = parts[6].strip() != "0" if len(parts) > 6 else True
                parts[0] = str(T(t))
                if unin and bl > 0:
                    parts[1] = repr(round(bl / rate, 12))
                new.append(",".join(parts))
            lines = new
        elif name == "HitObjects":
            new, first = [], True
            for ln in lines:
                parts = ln.strip().split(",")
                if len(parts) < 4:
                    if ln.strip():
                        continue
                    new.append(ln)
                    continue
                t, typ = int(float(parts[2])), int(parts[3])
                if cut and not (cut[0] <= t <= cut[1]):
                    continue
                parts[2] = str(T(t))
                if typ & 8 and len(parts) > 5:  # spinner end
                    parts[5] = str(T(parts[5]))
                if typ & 128 and len(parts) > 5:  # mania hold "end:sample"
                    end, _, rest = parts[5].partition(":")
                    parts[5] = str(T(end)) + (":" + rest if rest or _ else "")
                if first and cut and not typ & 8:
                    parts[3] = str(typ | 4)  # start a new combo at the cut
                first = False
                new.append(",".join(parts))
            if cut and not any(l.strip() for l in new):
                raise ValueError("no objects in that time range")
            lines = new
        out.append((name, lines))
    return join_sections(head, out)


# ------------------------------------------------------------------ audio
def ffmpeg_path() -> str | None:
    return shutil.which("ffmpeg")


def has_rubberband(ffmpeg: str | None = None) -> bool:
    ffmpeg = ffmpeg or ffmpeg_path()
    if not ffmpeg:
        return False
    try:
        out = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return False
    return " rubberband " in out


def _sample_rate(src: Path) -> int:
    probe = shutil.which("ffprobe")
    if probe:
        try:
            out = subprocess.run([probe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate",
                                  "-of", "default=nw=1:nk=1", str(src)], capture_output=True, text=True, timeout=30)
            return int(out.stdout.strip().splitlines()[0])
        except Exception:
            pass
    return 44100


def audio_filter(rate: float, keep_pitch: bool, sample_rate: int = 44100, engine: str = "atempo") -> str:
    if abs(rate - 1) < 1e-9:
        return "anull"
    if keep_pitch:
        if engine == "rubberband":
            return f"rubberband=tempo={rate:.6g}"
        chain, r = [], rate
        while r > 2.0:
            chain.append("atempo=2.0")
            r /= 2.0
        while r < 0.5:
            chain.append("atempo=0.5")
            r /= 0.5
        chain.append(f"atempo={r:.6g}")
        return ",".join(chain)
    return f"asetrate={int(round(sample_rate * rate))},aresample={sample_rate}"


def render_audio(src: Path, dst: Path, rate: float, keep_pitch: bool = True, engine: str = "atempo",
                 ffmpeg: str | None = None) -> list[str]:
    ffmpeg = ffmpeg or ffmpeg_path()
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed; it is needed to change the audio speed")
    if engine == "rubberband" and not has_rubberband(ffmpeg):
        engine = "atempo"
    flt = audio_filter(rate, keep_pitch, _sample_rate(src), engine)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(src), "-vn", "-map", "0:a:0",
           "-af", flt, "-c:a", "libmp3lame", "-q:a", "2", str(dst)]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {res.stderr.strip()[:400]}")
    return cmd


# ------------------------------------------------------------------ writing a generated difficulty
def describe(rate=1.0, ar=None, od=None, cs=None, hp=None, scale_ar=False, scale_od=False, cut=None, keep_pitch=True,
             label=None) -> str:
    bits = []
    if label:
        bits.append(label)
    if abs(rate - 1) > 1e-9:
        bits.append(f"{rate:.2f}x" + ("" if keep_pitch else " NC"))
    for k, v in (("AR", ar), ("OD", od), ("CS", cs), ("HP", hp)):
        if v is not None:
            bits.append(f"{k}{_num(v)}")
    if scale_ar and ar is None:
        bits.append("AR~")
    if scale_od and od is None:
        bits.append("OD~")
    if cut:
        bits.append(f"{fmt_time(cut[0])}-{fmt_time(cut[1])}")
    return " ".join(bits) or "copy"


def _safe(s: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "_", s).strip()[:120]


def generate(src_osu: Path, out_root: Path, rate: float = 1.0, ar=None, od=None, cs=None, hp=None, scale_ar=False,
             scale_od=False, cut=None, keep_pitch=True, engine="atempo", label=None, dry_run=False,
             audio_src: Path | None = None) -> dict:
    """Write one generated difficulty into `<out_root>/osutk generated - <artist> - <title>/`.

    Returns paths, the new MD5 and the parameters. Raises if the audio is needed but missing."""
    src_osu = Path(src_osu)
    text = src_osu.read_bytes().decode("utf-8-sig", "replace")
    bm = parse_osu(text)
    meta = bm.metadata
    artist, title = meta.get("Artist", "Unknown"), meta.get("Title", "Unknown")
    folder = Path(out_root) / _safe(f"osutk generated - {artist} - {title}")
    tag = describe(rate, ar, od, cs, hp, scale_ar, scale_od, cut, keep_pitch, label)
    base_version = f"{meta.get('Version', 'Normal')} ({tag}) osutk"
    version, n = base_version, 1
    existing = {p.name for p in folder.glob("*.osu")} if folder.is_dir() else set()
    while _safe(f"{artist} - {title} (osutk) [{version}].osu") in existing:
        n += 1
        version = f"{base_version} #{n}"
    audio_name = bm.general.get("AudioFilename", "").strip()
    audio_src = Path(audio_src) if audio_src else (src_osu.parent / audio_name if audio_name else None)
    new_audio = None
    if abs(rate - 1) > 1e-9:
        if not audio_src or not audio_src.is_file():
            raise FileNotFoundError(f"the map's audio file was not found ({audio_name or 'none'}); a rate change needs it")
        new_audio = f"audio {rate:.2f}x{'' if keep_pitch else ' nc'}.mp3"
    elif audio_src and audio_src.is_file():
        new_audio = audio_src.name
    new_text = transform(text, rate, ar, od, cs, hp, scale_ar, scale_od, cut, new_audio, version)
    data = new_text.encode("utf-8")
    md5 = hashlib.md5(data).hexdigest()
    osu_path = folder / _safe(f"{artist} - {title} (osutk) [{version}].osu")
    out = {"path": str(osu_path), "folder": str(folder), "version": version, "md5": md5, "source": str(src_osu),
           "source_md5": hashlib.md5(src_osu.read_bytes()).hexdigest(), "audio": None,
           "params": {"rate": rate, "ar": ar, "od": od, "cs": cs, "hp": hp, "scale_ar": scale_ar, "scale_od": scale_od,
                      "cut": list(cut) if cut else None, "keep_pitch": keep_pitch, "engine": engine, "label": label}}
    new_bm = parse_osu(new_text)
    out["summary"] = {k: new_bm.summary()[k] for k in ("ar", "od", "cs", "hp", "bpm", "length_s", "circles", "sliders")}
    if dry_run:
        out["text"] = new_text
        return out
    folder.mkdir(parents=True, exist_ok=True)
    if osu_path.exists():  # never overwrite
        raise FileExistsError(osu_path)
    if new_audio:
        dst = folder / new_audio
        if not dst.exists():
            if abs(rate - 1) > 1e-9:
                out["ffmpeg"] = render_audio(audio_src, dst, rate, keep_pitch, engine)
            else:
                shutil.copy2(audio_src, dst)
        out["audio"] = str(dst)
    bg = _background(text)
    if bg and (src_osu.parent / bg).is_file() and not (folder / bg).exists():
        (folder / bg).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_osu.parent / bg, folder / bg)
    osu_path.write_bytes(data)
    return out


def _background(text: str) -> str | None:
    _, sections = split_sections(text)
    for name, lines in sections:
        if name == "Events":
            for ln in lines:
                p = ln.strip().split(",")
                if len(p) >= 3 and p[0] == "0":
                    return p[2].strip().strip('"')
    return None


def record(conn, res: dict):
    conn.execute("INSERT OR REPLACE INTO generated VALUES (?,?,?,?,?,?)",
                 (res["path"], res["source_md5"], res["md5"], res["version"], json.dumps(res["params"]),
                  datetime.now(timezone.utc).isoformat(timespec="seconds")))


def list_generated(conn) -> list[dict]:
    rows = [dict(r) for r in conn.execute("SELECT * FROM generated ORDER BY created_at DESC")]
    for r in rows:
        r["params"] = json.loads(r["params"] or "{}")
        r["exists"] = Path(r["path"]).is_file()
    return rows


# ------------------------------------------------------------------ automatic sections
def densest_section(bm, length_ms: int = 20000) -> tuple[int, int]:
    """Time window of `length_ms` with the most objects (ties: earliest)."""
    times = [h.time for h in bm.hit_objects]
    if not times:
        raise ValueError("the map has no objects")
    best, j, best_start = 0, 0, times[0]
    for i, t in enumerate(times):
        while times[j] < t - length_ms:
            j += 1
        if i - j + 1 > best:
            best, best_start = i - j + 1, times[j]
    return int(best_start) - 1000, int(best_start + length_ms)


def miss_section(bm, miss_times: list[int], length_ms: int = 20000) -> tuple[int, int]:
    """Window with the most misses; ties go to the one with more objects."""
    if not miss_times:
        return densest_section(bm, length_ms)
    obj = sorted(h.time for h in bm.hit_objects)
    miss_times = sorted(miss_times)
    best = None
    for m in miss_times:
        start = m - length_ms // 3
        end = start + length_ms
        nm = sum(1 for x in miss_times if start <= x <= end)
        no = sum(1 for x in obj if start <= x <= end)
        key = (nm, no)
        if best is None or key > best[0]:
            best = (key, start, end)
    return max(0, int(best[1]) - 1000), int(best[2])
