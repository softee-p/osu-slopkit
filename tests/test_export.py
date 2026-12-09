import json
import re

from osutk import export, legacydb, offline


def test_report_is_self_contained(loaded):
    c, _ = loaded
    html = export.report_html(c)
    assert html.startswith("<!doctype html>") and "<svg" in html and "<style>" in html
    assert "Weekly accuracy" in html and "Maps by star rating" in html
    assert not re.search(r"(src|href)=[\"']?https?://", html)
    assert "<script" not in html


def test_report_empty(conn):
    assert "No data yet" in export.report_html(conn)


def test_playlist(loaded):
    c, _ = loaded
    text, missing = export.playlist_m3u(export.collection_rows(c, "Warmup"))
    lines = text.splitlines()
    assert lines[0] == "#EXTM3U" and len([l for l in lines if l.endswith("audio.wav")]) == 1  # same audio deduped
    assert missing == []
    text2, missing2 = export.playlist_m3u(offline.search(c, "local", q_text="Ghost"))
    assert missing2 == [] or all("missing.mp3" in m for m in missing2)


def test_collection_db_roundtrip_and_merge(loaded, fx):
    c, _ = loaded
    md5s = [r["md5"] for r in offline.search(c, "local", stars_min=2)]
    data = export.collection_db("High stars", md5s + md5s[:1])
    v, cols = legacydb.read_collections(data)
    assert cols[0].name == "High stars" and cols[0].md5s == md5s
    existing = (fx / "osu_install" / "collection.db").read_bytes()
    merged = legacydb.read_collections(export.collection_db("Warmup", ["e" * 32], existing))[1]
    assert [x.name for x in merged] == ["Warmup", "Practice: consistency"]
    assert merged[0].md5s[-1] == "e" * 32 and len(merged[0].md5s) == 3


def test_csv_json(loaded):
    c, _ = loaded
    rows = offline.search(c, limit=3)
    csv_text = export.to_csv(rows)
    assert csv_text.splitlines()[0].startswith("beatmap_id,") and len(csv_text.splitlines()) == 4
    assert len(json.loads(export.to_json(rows))) == 3


def test_star_color():
    assert export.star_color(0.05) == "#4290fb" and export.star_color(20) == "#000000"
    assert export.star_color(None) == "#85858b"
