"""Streaming parser for MySQL .sql dumps (data.ppy.sh style mysqldump output).

No MySQL needed. Reads the file in 1 MiB chunks and yields:
  ("create", table, [(column, type), ...])
  ("row", table, columns_or_None, [values...])
Handles extended INSERTs, quoted strings with backslash escapes, NULL, numbers,
hex literals, charset introducers (_binary '...'), and /* */, -- and # comments.
.gz, .bz2 and .xz files are decompressed on the fly.
"""
from __future__ import annotations

import bz2
import gzip
import io
import lzma
import re
from typing import Iterator, TextIO

CHUNK = 1 << 20

TOKEN_RE = re.compile(r"""
 (?P<ws>\s+)
|(?P<lc>(?:--(?=\s)|\#)[^\n]*\n)
|(?P<bc>/\*.*?\*/)
|(?P<sq>'(?:[^'\\]|\\.|'')*')
|(?P<dq>"(?:[^"\\]|\\.|"")*")
|(?P<bq>`(?:[^`]|``)*`)
|(?P<p>[(),;])
|(?P<w>[^\s(),;'"`]+)
""", re.S | re.X)

_ESC = {"0": "\x00", "b": "\b", "n": "\n", "r": "\r", "t": "\t", "Z": "\x1a", "%": "\\%", "_": "\\_"}
_ESC_RE = re.compile(r"\\(.)|''|\"\"", re.S)
_SKIP_KINDS = ("ws", "lc", "bc")
_NONCOL = {"PRIMARY", "KEY", "UNIQUE", "INDEX", "CONSTRAINT", "FULLTEXT", "SPATIAL", "FOREIGN", "CHECK"}


class DumpParseError(ValueError):
    pass


def open_dump(path) -> TextIO:
    p = str(path)
    if p.endswith(".gz"):
        raw = gzip.open(p, "rb")
    elif p.endswith(".bz2"):
        raw = bz2.open(p, "rb")
    elif p.endswith(".xz"):
        raw = lzma.open(p, "rb")
    else:
        raw = open(p, "rb")
    return io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")


def tokenize(f: TextIO, chunk: int = CHUNK) -> Iterator[tuple[str, str]]:
    buf = ""
    eof = False
    while True:
        if not eof:
            data = f.read(chunk)
            if data:
                buf += data
            else:
                eof = True
        pos, n = 0, len(buf)
        while pos < n:
            if not eof:  # never split a comment across chunks
                c = buf[pos]
                if (c == "#" or buf.startswith("--", pos)) and buf.find("\n", pos) == -1:
                    break
                if buf.startswith("/*", pos) and buf.find("*/", pos + 2) == -1:
                    break
                if pos == n - 1 and c in "-/":
                    break
            m = TOKEN_RE.match(buf, pos)
            if m is None or (m.end() == n and not eof):
                break
            # a quoted string followed by the same quote may continue ('O''Hara') once more data arrives
            if not eof and m.lastgroup in ("sq", "dq") and buf[m.end():m.end() + 1] == m.group()[0]:
                break
            pos = m.end()
            yield m.lastgroup, m.group()
        buf = buf[pos:]
        if eof:
            if buf.strip():
                if buf.lstrip().startswith(("--", "#")):  # trailing comment without newline
                    return
                raise DumpParseError(f"unterminated token near: {buf[:60]!r}")
            return


def unescape(tok: str) -> str:
    inner = tok[1:-1]

    def rep(m):
        g = m.group(1)
        if g is None:
            return m.group()[0]
        return _ESC.get(g, g)

    return _ESC_RE.sub(rep, inner)


def convert(kind: str, tok: str):
    if kind in ("sq", "dq"):
        return unescape(tok)
    u = tok.upper()
    if u == "NULL":
        return None
    if u in ("TRUE", "FALSE"):
        return 1 if u == "TRUE" else 0
    if u.startswith("0X"):
        return tok[2:].lower()
    try:
        return int(tok)
    except ValueError:
        pass
    try:
        return float(tok)
    except ValueError:
        return tok


def ident(kind: str, tok: str) -> str:
    if kind == "bq":
        return tok[1:-1].replace("``", "`")
    if kind in ("sq", "dq"):
        return unescape(tok)
    return tok.split(".")[-1].strip("`")


def _parse_create(toks: list[tuple[str, str]]):
    # toks: everything after CREATE up to (not incl.) ';'
    i = 0
    while i < len(toks) and not (toks[i][0] == "w" and toks[i][1].upper() == "TABLE"):
        i += 1
    if i >= len(toks):
        return None
    i += 1
    while i < len(toks) and toks[i][0] == "w" and toks[i][1].upper() in ("IF", "NOT", "EXISTS"):
        i += 1
    if i >= len(toks):
        return None
    k, t = toks[i]
    table = ident(k, t)
    if "." in t and k == "bq":
        table = table.split(".")[-1]
    i += 1
    # handle `db`.`table`
    if i < len(toks) and toks[i][0] == "w" and toks[i][1].startswith("."):
        table = toks[i][1].lstrip(".").strip("`")
        i += 1
    if i >= len(toks) or toks[i] != ("p", "("):
        return table, []
    depth, seg, segs = 0, [], []
    for k, t in toks[i + 1:]:
        if k == "p" and t == "(":
            depth += 1
        elif k == "p" and t == ")":
            if depth == 0:
                segs.append(seg)
                break
            depth -= 1
        elif k == "p" and t == "," and depth == 0:
            segs.append(seg)
            seg = []
            continue
        seg.append((k, t))
    cols = []
    for s in segs:
        if not s:
            continue
        k, t = s[0]
        if k == "w" and t.upper() in _NONCOL:
            continue
        typ = s[1][1] if len(s) > 1 else ""
        cols.append((ident(k, t), typ))
    return table, cols


def parse_tokens(tokens: Iterator[tuple[str, str]]):
    it = (kt for kt in tokens if kt[0] not in _SKIP_KINDS)

    def skip_to_semicolon():
        for k, t in it:
            if k == "p" and t == ";":
                return

    for k, t in it:
        up = t.upper() if k == "w" else ""
        if up in ("INSERT", "REPLACE"):
            k, t = next(it)
            while k == "w" and t.upper() in ("IGNORE", "INTO", "LOW_PRIORITY", "DELAYED", "HIGH_PRIORITY"):
                k, t = next(it)
            table = ident(k, t)
            k, t = next(it)
            cols = None
            if (k, t) == ("p", "("):
                cols = []
                for k, t in it:
                    if k == "p" and t == ")":
                        break
                    if k != "p":
                        cols.append(ident(k, t))
                k, t = next(it)
            if not (k == "w" and t.upper() in ("VALUES", "VALUE")):
                if (k, t) != ("p", ";"):
                    skip_to_semicolon()
                continue
            while True:
                k, t = next(it)
                if (k, t) != ("p", "("):
                    raise DumpParseError(f"expected '(' in INSERT for {table}, got {t!r}")
                row = []
                for k, t in it:
                    if k == "p":
                        if t == ")":
                            break
                        if t == ",":
                            continue
                        raise DumpParseError(f"unexpected {t!r} inside VALUES of {table}")
                    if k == "w" and t.startswith("_") and not t[1:2].isdigit():
                        continue  # charset introducer like _binary / _utf8mb4
                    row.append(convert(k, t))
                yield ("row", table, cols, row)
                k, t = next(it)
                if (k, t) == ("p", ","):
                    continue
                if (k, t) != ("p", ";"):
                    skip_to_semicolon()  # e.g. ON DUPLICATE KEY UPDATE ...
                break
        elif up == "CREATE":
            body = []
            for k2, t2 in it:
                if k2 == "p" and t2 == ";":
                    break
                body.append((k2, t2))
            res = _parse_create(body)
            if res and res[1]:
                yield ("create", res[0], res[1])
        elif (k, t) == ("p", ";"):
            continue
        else:
            skip_to_semicolon()


def iter_dump(path_or_file, chunk: int = CHUNK):
    if hasattr(path_or_file, "read"):
        yield from parse_tokens(tokenize(path_or_file, chunk))
        return
    with open_dump(path_or_file) as f:
        yield from parse_tokens(tokenize(f, chunk))


def sqlite_affinity(mysql_type: str) -> str:
    t = mysql_type.lower()
    if "int" in t:
        return "INTEGER"
    if any(x in t for x in ("float", "double", "decimal", "real", "numeric")):
        return "REAL"
    return "TEXT"
