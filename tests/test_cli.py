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


def test_cli_pp_and_replay(tmp_path, fx, capsys):
    db = str(tmp_path / "r.sqlite")
    songs = fx / "osu_install" / "Songs"
    osu = next(songs.rglob("*[[]Hard[]].osu"))
    assert main(["--db", db, "pp", "--file", str(osu), "--mods", "HDDT", "--acc", "98"]) == 0
    out = capsys.readouterr().out
    assert "rosu-pp-py" in out and "+HDDT" in out and "x1.5" in out
    assert main(["--db", db, "pp", "--file", str(osu), "--mode", "taiko"]) == 0
    assert main(["--db", db, "scan", str(fx / "osu_install")]) == 0
    assert "Replays: 3 read" in capsys.readouterr().out
    reps = fx / "osu_install" / "Replays"
    a = str(next(reps.glob("fixture_player*Osu.osr")))
    b = str(next(reps.glob("fixture_rival*Osu.osr")))
    assert main(["--db", db, "replay", "analyze", a]) in (0, None)
    out = capsys.readouterr().out
    assert "unstable rate 114.63" in out and "1 aim, 2 tap" in out
    assert main(["--db", db, "replay", "compare", a, b, "-o", str(tmp_path / "c.svg")]) in (0, None)
    assert "only in A: [20, 41, 52]" in capsys.readouterr().out and (tmp_path / "c.svg").exists()
    assert main(["--db", db, "replay", "heatmap", a, "-o", str(tmp_path / "h.svg")]) in (0, None)
    assert (tmp_path / "h.svg").read_text().startswith("<svg")
    jf = tmp_path / "a.json"
    assert main(["--db", str(tmp_path / "empty.sqlite"), "replay", "analyze", a, "--map",
                 str(next(songs.rglob("*[[]Analysis[]].osu"))), "--json", str(jf)]) in (0, None)
    assert jf.exists()
    assert main(["--db", str(tmp_path / "empty2.sqlite"), "replay", "analyze", a]) == 1
    (tmp_path / "files").mkdir()
    assert main(["--db", db, "osu-files", str(tmp_path / "files")]) in (0, None)


def test_desktop_without_pywebview(tmp_path, monkeypatch, capsys):
    import builtins
    real = builtins.__import__

    def fake(name, *a, **k):
        if name == "webview":
            raise ImportError("no webview")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake)
    from osutk.desktop import run
    assert run(tmp_path / "d.sqlite", smoke=1) == 2
    assert "pywebview" in capsys.readouterr().err
