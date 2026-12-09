import json

import pytest

from osutk import usermode


class FakeTransport:
    def __init__(self, responses=None):
        self.calls = []
        self.responses = responses or {}

    def request(self, method, url, headers, data=None):
        self.calls.append((method, url, headers, data))
        for key, resp in self.responses.items():
            if key in url:
                status, body = resp
                return status, {"Retry-After": "30"}, json.dumps(body).encode()
        return 404, {}, b"{}"


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


ME = {"id": 42, "username": "you", "statistics": {"pp": 1234.5}}


def make(tmp_path, responses=None, clock=None):
    clock = clock or Clock()
    t = FakeTransport({"/oauth/token": (200, {"access_token": "tok-123", "expires_in": 3600, "refresh_token": "r"}),
                       "/api/v2/me": (200, ME), **(responses or {})})
    c = usermode.OsuUserClient("1234", "s3cret", transport=t, bucket=usermode.TokenBucket(0.5, 2, clock, clock.sleep),
                               cache=usermode.ResponseCache(tmp_path / "cache", ttl=600, clock=clock))
    return c, t, clock


def login(c):
    c.exchange_code("abc", c.state)


def test_token_bucket_throttles():
    clock = Clock()
    b = usermode.TokenBucket(rate=0.5, capacity=2, clock=clock, sleep=clock.sleep)
    for _ in range(5):
        b.acquire()
    assert clock.slept and clock.t - 1000.0 == pytest.approx(6.0)  # 3 waits of 2 s: 30 per minute


def test_cache_ttl(tmp_path):
    clock = Clock()
    cache = usermode.ResponseCache(tmp_path, ttl=10, clock=clock)
    cache.put("k", {"a": 1})
    assert cache.get("k") == {"a": 1}
    clock.t += 11
    assert cache.get("k") is None


def test_authorize_url_has_state_and_scopes(tmp_path):
    c, _, _ = make(tmp_path)
    url = c.authorize_url()
    assert url.startswith(usermode.AUTHORIZE_URL) and "state=" in url and "scope=identify+public" in url
    assert "s3cret" not in url


def test_login_state_mismatch(tmp_path):
    c, t, _ = make(tmp_path)
    with pytest.raises(usermode.UserModeError):
        c.exchange_code("abc", "wrong")
    assert t.calls == []


def test_requires_login(tmp_path):
    c, _, _ = make(tmp_path)
    with pytest.raises(usermode.UserModeError):
        c.me()


def test_me_and_recent_with_cache(tmp_path):
    recent = [{"id": 9, "accuracy": 0.97, "pp": 101.5, "rank": "A", "mods": ["HD"], "beatmap": {"id": 5, "version": "X"},
               "beatmapset": {"title": "Song"}, "max_combo": 300, "ended_at": "2026-12-01T10:00:00Z"}]
    c, t, _ = make(tmp_path, {"/users/42/scores/recent": (200, recent)})
    login(c)
    assert c.me()["username"] == "you" and c.user_id == 42
    assert c.recent_scores(limit=500) == recent
    method, url, headers, _ = t.calls[-1]
    assert "limit=100" in url and headers["Authorization"] == "Bearer tok-123"
    n = len(t.calls)
    c.recent_scores(limit=500)
    c.me()
    assert len(t.calls) == n  # served from the on-disk cache
    for f in (tmp_path / "cache").iterdir():
        text = f.read_text()
        assert "tok-123" not in text and "s3cret" not in text
    assert "s3cret" not in repr(c) and "tok-123" not in repr(c)


def test_allowlist_blocks_other_users_and_bulk(tmp_path):
    c, t, _ = make(tmp_path)
    login(c)
    c.me()
    for path in ("/users/7/scores/best", "/beatmaps", "/rankings/osu/performance", "/users/42", "/me/../users/1"):
        with pytest.raises(usermode.UserModeError):
            c.get(path)


def test_rate_limited_is_not_retried(tmp_path):
    c, t, _ = make(tmp_path, {"/users/42/scores/best": (429, {})})
    login(c)
    c.me()
    n = len(t.calls)
    with pytest.raises(usermode.RateLimited):
        c.best_scores()
    assert len(t.calls) == n + 1


def test_unauthorized_forgets_token(tmp_path):
    c, t, _ = make(tmp_path, {"/api/v2/me": (401, {})})
    login(c)
    with pytest.raises(usermode.UserModeError):
        c.me()
    assert c._token is None


def test_store_scores(conn):
    n = usermode.store_scores(conn, "recent", [{"id": 1, "beatmap": {"id": 2, "difficulty_rating": 5.1}, "beatmapset": {"title": "S"},
                                                "accuracy": 0.99, "pp": 200, "rank": "S", "mods": [{"acronym": "DT"}]}])
    assert n == 1 and conn.execute("SELECT mods, pp FROM api_scores").fetchone()[:] == ("DT", 200)


def test_redirect_must_be_loopback():
    with pytest.raises(usermode.UserModeError):
        usermode.wait_for_code("http://example.com/cb", timeout=0.1)


def test_missing_credentials():
    with pytest.raises(usermode.UserModeError):
        usermode.OsuUserClient("", "")
