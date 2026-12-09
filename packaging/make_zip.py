"""Build the shareable source zip. Leaves out virtualenvs, build output, caches, databases, generated maps
and anything that looks like a secret. Usage: python packaging/make_zip.py OUT.zip"""
import fnmatch
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {"osutk-models", ".venv", "venv", "build", "dist", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git",
             ".cache", "node_modules", "generated", "library"}
SKIP_DIR_GLOBS = ["*.egg-info", "osutk generated*"]
SKIP_FILES = ["*.sqlite", "*.sqlite-*", "*.sqlite3", "*.db-journal", "*.pyc", "*.spec", ".env", ".env.*", "*.env",
              "*secret*", "*token*", "*.pem", "*.key", "*.mp3", ".DS_Store"]
KEEP = {"fixtures/osu_install/osu!.db", "fixtures/osu_install/scores.db", "fixtures/osu_install/collection.db",
        "fixtures/osu_season/scores.db"}


def wanted(rel: Path) -> bool:
    if any(p in SKIP_DIRS or any(fnmatch.fnmatch(p, g) for g in SKIP_DIR_GLOBS) for p in rel.parts[:-1]):
        return False
    if rel.as_posix() in KEEP:
        return True
    return not any(fnmatch.fnmatch(rel.name.lower(), g) for g in SKIP_FILES)


def main(out: str) -> int:
    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and wanted(p.relative_to(ROOT)))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, Path("osu-toolkit") / p.relative_to(ROOT))
    print(f"wrote {out}: {len(files)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "osu-toolkit.zip"))
