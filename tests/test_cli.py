from osutk.cli import main


def test_cli_end_to_end(tmp_path, fx, capsys):
    db = str(tmp_path / "cli.sqlite")
    out = tmp_path / "out"
    assert main(["--db", db, "import-dump", str(fx / "dump")]) == 0
    assert "35 beatmaps" in capsys.readouterr().out
    assert main(["--db", db, "import-dump", str(fx / "dump")]) == 0
    assert "unchanged, skipped" in capsys.readouterr().out
    assert main(["--db", db, "search", "--stars-min", "5", "--limit", "3"]) == 0
    assert main(["--db", db, "pp", "--stars", "6", "--acc", "98"]) == 0
    assert "Approximate" in capsys.readouterr().out
    assert main(["--db", db, "recommend", "--like", "1011"]) == 0
    assert main(["--db", db, "recommend", "--user", "7"]) == 0
    assert main(["--db", db, "stats"]) == 0
    assert main(["--db", db, "scan", str(fx / "osu_install")]) == 0
    assert main(["--db", db, "history"]) == 0
    assert main(["--db", db, "practice"]) == 0
    assert "Worth a retry" in capsys.readouterr().out
    assert main(["--db", db, "export", "report", str(out / "r.html")]) == 0
    assert main(["--db", db, "export", "playlist", str(out / "p.m3u"), "--collection", "Warmup"]) == 0
    assert main(["--db", db, "export", "collection", str(out / "collection.db"), "--name", "Hard ones", "--source", "local", "--stars-min", "4"]) == 0
    assert main(["--db", db, "export", "csv", str(out / "s.csv"), "--stars-min", "5"]) == 0
    assert main(["--db", db, "history", "--json", str(out / "h.json")]) == 0
    for f in ("r.html", "p.m3u", "collection.db", "s.csv", "h.json"):
        assert (out / f).stat().st_size > 0
    assert main(["--db", db, "pp", "--beatmap", "424242"]) == 1
    assert main(["--db", db, "recommend", "--like", "424242"]) == 1
