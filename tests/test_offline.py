from osutk import offline


def test_search_filters(loaded):
    c, _ = loaded
    r = offline.search(c, stars_min=3, stars_max=5, limit=100)
    assert r and all(3 <= m["stars"] <= 5 for m in r)
    assert [m["stars"] for m in r] == sorted(m["stars"] for m in r)
    assert all(m["mode"] == 3 for m in offline.search(c, mode="mania"))
    assert all(m["status"] == 4 for m in offline.search(c, status="loved"))
    assert {m["artist"] for m in offline.search(c, q_text="ångström")} == {"Ångström Collective"}
    assert offline.search(c, mapper="mapper_beta", bpm_min=0, limit=5)
    assert len(offline.search(c, limit=3)) == 3
    assert offline.search(c, sort="playcount", desc=True, limit=2)[0]["playcount"] >= offline.search(c, sort="playcount", desc=True, limit=2)[1]["playcount"]


def test_search_local(loaded):
    c, _ = loaded
    r = offline.search(c, "local", limit=100)
    assert {m["version"] for m in r} == {"Easy", "Hard", "Classic", "Keys", "Gone", "Analysis"}


def test_similar(loaded):
    c, _ = loaded
    r = offline.similar(c, "dump", 1011, 5)
    assert r and all(m["beatmap_id"] != 1011 for m in r)
    assert [m["distance"] for m in r] == sorted(m["distance"] for m in r)


def test_near_stars_and_pp(loaded):
    c, _ = loaded
    assert all(abs(m["stars"] - 4.2) <= 0.3 for m in offline.near_stars(c, "dump", 4.2, 0.3))
    r = offline.near_pp(c, "dump", 120, 0.98, 0.1)
    assert r and all(abs(m["pp_estimate"] - 120) <= 12 for m in r)


def test_recommend_for_user_excludes_played(loaded):
    c, _ = loaded
    res = offline.recommend_for_user(c, 7, limit=50)
    played = {r[0] for r in c.execute("SELECT beatmap_id FROM scores WHERE user_id = 7")}
    assert res["target_pp"] > 0 and not ({m["beatmap_id"] for m in res["maps"]} & played)


def test_stats(loaded):
    c, _ = loaded
    s = offline.stats(c, "dump")
    assert s["maps"] == 35 and sum(h["count"] for h in s["star_histogram"]) == 35
    assert s["top_users"][0]["pp"] >= s["top_users"][-1]["pp"]
    assert offline.stats(c, "local")["maps"] == 6
