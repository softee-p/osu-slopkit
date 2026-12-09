"""osu!lazer support, read-only and offline.

What works (see README "osu!lazer: what works"):
- lazer-format .osr replays (version 30000000+): header, frames and the extra lazer score JSON
  (mods with settings, full statistics, maximum statistics, client version).
- lazer accuracy and classic/standardised score from those statistics, and pp with rosu-pp's lazer flag.
- the files/ hash store: .osu files and replays are recognised by their content and indexed, and replays
  are matched to beatmaps by the beatmap MD5. Audio and backgrounds cannot be matched without client.realm.
- exports: .osr, .osz (imported into a library folder next to the toolkit database) and .osk (inspected).
What does not: client.realm itself. There is no maintained Python Realm reader (MongoDB deprecated the
Realm SDKs in 2024) and the file format is an undocumented binary tree, so we only read its header.
"""
from __future__ import annotations

import configparser
import io
import json
import struct
import zipfile
from pathlib import Path, PurePosixPath

from . import difficulty, local
from .replay import LAZER_FIRST_VERSION, parse_osr

# base score per hit result (osu.Game.Rulesets.Scoring.HitResult / ScoreProcessor.GetBaseScoreForResult)
BASE = {"small_tick_hit": 10, "large_tick_hit": 30, "slider_tail_hit": 150, "meh": 50, "ok": 100, "good": 200,
        "great": 300, "perfect": 300, "small_bonus": 10, "large_bonus": 50}
# results that do not count towards accuracy
NOT_ACC = {"small_bonus", "large_bonus", "ignore_hit", "ignore_miss", "legacy_combo_increase", "combo_break", "none"}
MISS_OF = {"small_tick_miss": "small_tick_hit", "large_tick_miss": "large_tick_hit"}


def _snake(k: str) -> str:
    out = []
    for i, ch in enumerate(k):
        if ch.isupper() and i:
            out.append("_")
        out.append(ch.lower())
    return "".join(out)


def norm_stats(d: dict | None) -> dict:
    return {_snake(k): int(v) for k, v in (d or {}).items() if v}


def base_score(result: str, mode: int) -> int:
    if result == "perfect" and mode == 3:
        return 305
    return BASE.get(result, 0)


def lazer_accuracy(stats: dict, max_stats: dict, mode: int = 0) -> float | None:
    """Accuracy as lazer shows it: sum of base scores you got / sum of base scores possible."""
    stats, max_stats = norm_stats(stats), norm_stats(max_stats)
    got = sum(base_score(k, mode) * v for k, v in stats.items() if k not in NOT_ACC)
    top = sum(base_score(k, mode) * v for k, v in max_stats.items() if k not in NOT_ACC)
    return got / top if top else None


def object_count(max_stats: dict) -> int:
    """Number of basic judgements (what classic scoring scales with)."""
    ms = norm_stats(max_stats)
    return sum(v for k, v in ms.items() if k in ("great", "perfect", "good", "ok", "meh", "miss"))


def classic_score(standardised: int, max_stats: dict, mode: int = 0) -> int:
    """lazer's 'classic' display score from the standardised (1,000,000 max) score."""
    n = object_count(max_stats)
    s = float(standardised)
    if mode == 0:
        return round((n * n * 32.57 + 100000) * s / 1_000_000)
    if mode == 1:
        return round((n * 1109 + 100000) * s / 1_000_000)
    if mode == 2:
        return round((s / 1_000_000 * n) ** 2 * 21.62 + s / 10)
    return round(s)


def rosu_args(stats: dict, mode: int) -> dict:
    """Map lazer statistics to rosu-pp Performance arguments."""
    st = norm_stats(stats)
    g = lambda k: st.get(k, 0)
    if mode == 0:
        return {"n300": g("great"), "n100": g("ok"), "n50": g("meh"), "misses": g("miss"),
                "slider_end_hits": g("slider_tail_hit"), "large_tick_hits": g("large_tick_hit"),
                "small_tick_hits": g("small_tick_hit")}
    if mode == 1:
        return {"n300": g("great"), "n100": g("ok"), "misses": g("miss")}
    if mode == 2:
        return {"n300": g("great"), "n100": g("large_tick_hit"), "n50": g("small_tick_hit"),
                "n_katu": g("small_tick_miss"), "misses": g("miss") + g("large_tick_miss")}
    return {"n_geki": g("perfect"), "n300": g("great"), "n_katu": g("good"), "n100": g("ok"), "n50": g("meh"),
            "misses": g("miss")}


def replay_score(rp, map_source=None) -> dict:
    """Score summary of a (lazer or stable) replay. With a map, pp is computed both ways."""
    info = rp.lazer_info() if rp.is_lazer else None
    out = {"lazer": rp.is_lazer, "version": rp.version, "player": rp.player, "mode": rp.mode,
           "score_header": rp.score, "info": info}
    if info:
        stats, mx = info.get("statistics") or {}, info.get("maximum_statistics") or {}
        out["statistics"], out["maximum_statistics"] = norm_stats(stats), norm_stats(mx)
        out["mods"] = info.get("mods") or []
        out["accuracy"] = lazer_accuracy(stats, mx, rp.mode)
        out["standardised_score"] = rp.score
        out["classic_score"] = classic_score(rp.score, mx, rp.mode)
        out["client_version"] = info.get("client_version")
        out["rank"] = info.get("rank")
    if map_source is not None and difficulty.HAVE_ROSU:
        mods = out.get("mods") or rp.mods
        args = rosu_args(out["statistics"], rp.mode) if info else \
            {"n300": rp.n300, "n100": rp.n100, "n50": rp.n50, "misses": rp.miss, "n_geki": rp.geki, "n_katu": rp.katu}
        common = dict(mods=mods, combo=rp.max_combo, mode=rp.mode)
        try:
            out["pp_lazer"] = difficulty.calculate(map_source, lazer=True, **common, **args)
            stable_args = {k: v for k, v in args.items() if k not in ("slider_end_hits", "large_tick_hits", "small_tick_hits")}
            out["pp_stable"] = difficulty.calculate(map_source, lazer=False, **common, **stable_args)
        except Exception as e:
            out["pp_error"] = str(e)
    return out


# ---------------------------------------------------------------- hash store
def sniff(path: Path) -> str:
    try:
        with open(path, "rb") as f:
            head = f.read(64)
    except OSError:
        return "unreadable"
    if head.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"osu file format"):
        return "beatmap"
    if len(head) >= 8 and head[0] <= 3:
        ver = struct.unpack_from("<i", head, 1)[0]
        if 20000000 <= ver <= 40000000 and head[5] == 0x0B:
            return "replay"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if head.startswith((b"RIFF", b"ID3", b"OggS", b"fLaC")) or head[:2] in (b"\xff\xfb", b"\xff\xf3"):
        return "audio"
    if head.startswith((b"\x89PNG", b"\xff\xd8\xff")):
        return "image"
    return "other"


def realm_info(path: Path) -> dict:
    """Read only the Realm file header (24 bytes): magic and file format version."""
    p = Path(path)
    if not p.is_file():
        return {"present": False}
    with open(p, "rb") as f:
        head = f.read(24)
    ok = len(head) >= 24 and head[16:20] == b"T-DB"
    return {"present": True, "path": str(p), "size": p.stat().st_size, "realm_header": ok,
            "file_format": [head[20], head[21]] if ok else None, "readable": False,
            "why": "client.realm is a Realm database. No maintained Python reader exists and the on-disk format is an "
                   "undocumented binary tree, so the toolkit reads only its header. Export from lazer instead "
                   "(replays as .osr, beatmaps as .osz, skins as .osk) or point the toolkit at the files/ folder."}


def find_lazer_dir(path) -> dict:
    p = Path(path).expanduser()
    return {"dir": str(p), "files": (p / "files").is_dir(), "exports": (p / "exports").is_dir(),
            "realm": (p / "client.realm").is_file()}


def scan_lazer(conn, lazer_dir, sniff_limit: int = 200_000) -> dict:
    """Index a lazer data folder: hash-store beatmaps and replays, and exports/*.osr. Nothing is written there."""
    root = Path(lazer_dir).expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"lazer folder not found: {root}")
    kinds: dict[str, int] = {}
    maps, replays = [], []
    store = root / "files"
    if store.is_dir():
        for i, f in enumerate(p for p in store.rglob("*") if p.is_file()):
            if i >= sniff_limit:
                break
            k = sniff(f)
            kinds[k] = kinds.get(k, 0) + 1
            if k == "beatmap":
                maps.append(f)
            elif k == "replay":
                replays.append(f)
    exports = root / "exports"
    if exports.is_dir():
        replays += sorted(exports.glob("*.osr"))
    out = {"dir": str(root), "store_files": kinds,
           "beatmaps": local.index_osu_files(conn, maps, scope=store, audio_known=False),
           "replays": local.scan_replays(conn, [], files=replays, scope=root),
           "realm": realm_info(root / "client.realm"),
           "exports": {"osz": [p.name for p in sorted(exports.glob("*.osz"))] if exports.is_dir() else [],
                       "osk": [p.name for p in sorted(exports.glob("*.osk"))] if exports.is_dir() else []}}
    local.rebuild_local_maps(conn)
    from .store import set_meta
    set_meta(conn, "lazer_dir", str(root))
    conn.commit()
    return out


def lazer_replays(conn) -> list[dict]:
    """Indexed replays that are lazer format, with lazer accuracy, both scores and pp when the map is known."""
    out, seen = [], set()
    for r in sorted(local.list_replays(conn), key=lambda r: "/exports/" in r["path"]):
        p = Path(r["path"])
        if not p.is_file() or r["replay_md5"] in seen:  # the same replay can sit in files/ and exports/
            continue
        try:
            rp = parse_osr(p.read_bytes())
        except Exception:
            continue
        if rp.version < LAZER_FIRST_VERSION:
            continue
        seen.add(r["replay_md5"])
        mp = r.get("map_path") if r.get("map_path") and Path(r["map_path"]).is_file() else None
        s = replay_score(rp, mp)
        s.pop("info", None)
        out.append({"id": r["id"], "path": r["path"], "title": r.get("title"), "version_name": r.get("version"),
                    "played_at": r["played_at"], "map_found": bool(mp), **s})
    return out


# ---------------------------------------------------------------- exports
def _safe_members(z: zipfile.ZipFile):
    for info in z.infolist():
        name = PurePosixPath(info.filename.replace("\\", "/"))
        if info.is_dir() or name.is_absolute() or ".." in name.parts or not name.parts:
            continue
        yield info, Path(*name.parts)


def import_osz(conn, osz, library: Path, max_bytes: int = 512 * 1024 * 1024) -> dict:
    """Unpack an .osz into `library/<name>/` (never into your osu! folders) and index its .osu files."""
    osz = Path(osz)
    library = Path(library)
    dest = library / osz.stem
    if dest.exists():
        raise FileExistsError(f"already imported: {dest}")
    total = 0
    with zipfile.ZipFile(osz) as z:
        members = list(_safe_members(z))
        total = sum(i.file_size for i, _ in members)
        if total > max_bytes:
            raise ValueError(f"{osz.name} would unpack to {total} bytes; limit is {max_bytes}")
        if not any(p.suffix.lower() == ".osu" for _, p in members):
            raise ValueError(f"{osz.name} has no .osu files")
        dest.mkdir(parents=True)
        for info, rel in members:
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "xb") as dst:
                dst.write(src.read())
    res = local.index_osu_files(conn, sorted(dest.rglob("*.osu")), scope=dest)
    local.rebuild_local_maps(conn)
    conn.commit()
    return {"dest": str(dest), "files": len(members), "bytes": total, **res}


def skin_info(osk) -> dict:
    """Name, author, version and element count of an .osk skin (nothing is installed)."""
    with zipfile.ZipFile(osk) as z:
        names = [p for _, p in _safe_members(z)]
        ini = next((n for n in z.namelist() if n.lower().rsplit("/", 1)[-1] == "skin.ini"), None)
        meta = {}
        if ini:
            text = z.read(ini).decode("utf-8-sig", "replace")
            cp = configparser.ConfigParser(strict=False, interpolation=None, delimiters=(":",), comment_prefixes=("//",))
            try:
                cp.read_file(io.StringIO(text))
                if cp.has_section("General"):
                    meta = {k: cp.get("General", k) for k in ("Name", "Author", "Version") if cp.has_option("General", k)}
            except configparser.Error:
                meta = {}
    kinds = {}
    for n in names:
        kinds[n.suffix.lower() or "(none)"] = kinds.get(n.suffix.lower() or "(none)", 0) + 1
    return {"file": Path(osk).name, "name": meta.get("Name"), "author": meta.get("Author"), "version": meta.get("Version"),
            "files": len(names), "by_type": kinds, "has_skin_ini": bool(ini)}


def status(conn) -> dict:
    from .store import get_meta
    d = get_meta(conn, "lazer_dir")
    out = {"lazer_dir": d, "replays": lazer_replays(conn)}
    if d and Path(d).is_dir():
        root = Path(d)
        out["realm"] = realm_info(root / "client.realm")
        exp = root / "exports"
        out["skins"] = [skin_info(p) for p in sorted(exp.glob("*.osk"))] if exp.is_dir() else []
        out["osz"] = [p.name for p in sorted(exp.glob("*.osz"))] if exp.is_dir() else []
    out["hash_store_maps"] = conn.execute("SELECT COUNT(*) FROM local_beatmaps WHERE file LIKE ?",
                                          (f"{d}/files/%",)).fetchone()[0] if d else 0
    out["works"] = ["lazer .osr replays (header, frames, lazer score data)", "lazer accuracy, standardised and classic score",
                    "pp with rosu-pp's lazer mode (slider ends and ticks counted) next to stable pp",
                    "beatmaps and replays in the files/ hash store, matched by beatmap MD5",
                    ".osz import into a separate library folder", ".osk skin inspection"]
    out["partial"] = ["hash-store beatmaps have no audio or background (their file names live in client.realm), "
                      "so rate-changed copies need an .osz export", "lazer scores that were never exported or saved "
                      "as replays are only in client.realm, which is not read"]
    return out
