import gzip
import io

import pytest

from osutk import offline
from osutk.sqldump import DumpParseError, iter_dump, unescape

SQL = r"""-- header
/*!40101 SET NAMES utf8mb4 */;
CREATE TABLE `t` (
  `id` int NOT NULL,
  `name` varchar(20) DEFAULT 'a,b',
  `score` float,
  PRIMARY KEY (`id`),
  KEY `x` (`name`(10))
) ENGINE=InnoDB;
INSERT INTO `t` VALUES (1,'it\'s; fine',1.5),(2,'back\\slash\nnew',-3),(3,NULL,1e3);
# comment line
INSERT IGNORE INTO `t` (`id`,`name`) VALUES (4,_binary 'bin'),(5,'O''Hara');
INSERT INTO t2 VALUES (0x4142,'ü');
DROP TABLE IF EXISTS `x`;
"""


def rows(sql, chunk=1 << 20):
    return list(iter_dump(io.StringIO(sql), chunk))


def test_parse_events():
    ev = rows(SQL)
    assert ev[0] == ("create", "t", [("id", "int"), ("name", "varchar"), ("score", "float")])
    data = [e[3] for e in ev if e[0] == "row"]
    assert data[0] == [1, "it's; fine", 1.5]
    assert data[1] == [2, "back\\slash\nnew", -3]
    assert data[2] == [3, None, 1000.0]
    assert data[3] == [4, "bin"] and ev[4][2] == ["id", "name"]
    assert data[4] == [5, "O'Hara"]
    assert data[5] == ["4142", "ü"]


@pytest.mark.parametrize("chunk", [1, 3, 7, 64])
def test_tiny_chunks_give_same_rows(chunk):
    assert rows(SQL, chunk) == rows(SQL)


def test_unterminated_string_raises():
    with pytest.raises(DumpParseError):
        rows("INSERT INTO t VALUES ('oops);")


def test_unescape():
    assert unescape(r"'a\tb\0\Z\%'") == "a\tb\x00\x1a\\%"


def test_import_fixture_dump(conn, fx):
    rep = offline.import_dumps(conn, [fx / "dump"])
    assert len(rep["files"]) == 5
    assert rep["normalized"]["beatmaps"] == 35  # 36 minus one deleted
    assert rep["normalized"]["scores"] > 20 and rep["normalized"]["user_stats"] == 6
    names = {r[0] for r in conn.execute("SELECT username FROM user_stats")}
    assert "fixture_alpha" in names
    b = conn.execute("SELECT * FROM beatmaps WHERE beatmap_id = 1020").fetchone()
    assert b["artist"] == "O'Brien & the Escapes" and b["title"] == "It's Fine" and b["mode"] == 0
    assert conn.execute("SELECT title FROM beatmaps WHERE beatmapset_id = 103").fetchone()[0] == "Path C:\\Songs"
    assert conn.execute("SELECT COUNT(*) FROM beatmaps WHERE beatmap_id = 1012").fetchone()[0] == 0


def test_import_is_incremental(conn, fx, tmp_path):
    import shutil
    d = tmp_path / "dump"
    shutil.copytree(fx / "dump", d)
    offline.import_dumps(conn, [d])
    again = offline.import_dumps(conn, [d])
    assert again["files"] == [] and len(again["skipped"]) == 5 and "normalized" not in again
    p = d / "sample_users.sql"
    p.write_text(p.read_text().replace("fixture_alpha", "renamed_alpha"))
    third = offline.import_dumps(conn, [d])
    assert [f["path"].endswith("sample_users.sql") for f in third["files"]] == [True]
    assert conn.execute("SELECT COUNT(*) FROM user_stats WHERE username='renamed_alpha'").fetchone()[0] == 1


def test_import_gzip(conn, fx, tmp_path):
    for name in ("osu_beatmaps.sql", "osu_beatmapsets.sql"):
        (tmp_path / (name + ".gz")).write_bytes(gzip.compress((fx / "dump" / name).read_bytes()))
    rep = offline.import_dumps(conn, [tmp_path])
    assert rep["normalized"]["beatmaps"] == 35


def test_insert_without_create_uses_column_list(conn, tmp_path):
    p = tmp_path / "mirror.sql"
    p.write_text("INSERT INTO osu_beatmaps (beatmap_id, version, difficultyrating, playmode) VALUES (1,'X',3.3,0),(2,'Y',4.4,0);")
    rep = offline.import_dumps(conn, [p])
    assert rep["normalized"]["beatmaps"] == 2
    assert offline.search(conn, stars_min=4)[0]["version"] == "Y"
