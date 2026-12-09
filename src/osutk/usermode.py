"""Optional user mode: talk to the osu! API v2 with the USER's own OAuth client.

Status: implemented, unit-tested with a mocked HTTP layer, untested against the live API.

Rules enforced in code:
- Client id/secret come from the environment or a prompt at runtime. They are never written to disk.
- The access token lives in memory (or, only if you pass --keyring and the 'keyring' package is
  installed, in your OS keyring). Passwords are never asked for or stored.
- Only your own profile and your own recent/best scores can be requested (endpoint allowlist).
- A token bucket keeps requests at or below 30 per minute (osu! asks for at most 60).
- Responses are cached on disk with a TTL (no tokens in the cache), so repeated runs do not re-fetch.
- No loops over users or beatmaps, no pagination crawl, no proxying.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

AUTHORIZE_URL = "https://osu.ppy.sh/oauth/authorize"
TOKEN_URL = "https://osu.ppy.sh/oauth/token"
API_BASE = "https://osu.ppy.sh/api/v2"
DEFAULT_REDIRECT = "http://127.0.0.1:8728/callback"
SCOPES = "identify public"
USER_AGENT = "osu-toolkit/0.1 (local-first; user-initiated)"
MAX_PER_PAGE = 100
GAME_MODES = {"osu", "taiko", "fruits", "mania"}


class UserModeError(RuntimeError):
    pass


class RateLimited(UserModeError):
    pass


class TokenBucket:
    """Allows `capacity` requests at once, refilling at `rate` tokens per second."""

    def __init__(self, rate: float = 0.5, capacity: int = 2, clock=time.monotonic, sleep=time.sleep):
        self.rate, self.capacity = rate, capacity
        self.tokens = float(capacity)
        self.clock, self.sleep = clock, sleep
        self.last = clock()
        self.lock = threading.Lock()

    def acquire(self):
        with self.lock:
            while True:
                now = self.clock()
                self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.rate)
                self.last = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                self.sleep((1 - self.tokens) / self.rate)


class ResponseCache:
    def __init__(self, directory: Path, ttl: float = 600, clock=time.time):
        self.dir = Path(directory)
        self.ttl, self.clock = ttl, clock

    def _path(self, key: str) -> Path:
        return self.dir / (hashlib.sha256(key.encode()).hexdigest() + ".json")

    def get(self, key: str):
        p = self._path(key)
        try:
            obj = json.loads(p.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        if self.clock() - obj.get("t", 0) > self.ttl:
            return None
        return obj.get("data")

    def put(self, key: str, data):
        self.dir.mkdir(parents=True, exist_ok=True)
        self._path(key).write_text(json.dumps({"t": self.clock(), "url": key, "data": data}), "utf-8")


def default_cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or (os.environ.get("LOCALAPPDATA") if os.name == "nt" else None) \
        or str(Path.home() / ".cache")
    return Path(base) / "osutk" / "api"


class UrllibTransport:
    def request(self, method: str, url: str, headers: dict, data: bytes | None = None):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers or {}), e.read()


class OsuUserClient:
    def __init__(self, client_id: str, client_secret: str, transport=None, bucket: TokenBucket | None = None,
                 cache: ResponseCache | None = None, redirect_uri: str = DEFAULT_REDIRECT):
        if not client_id or not client_secret:
            raise UserModeError("your own osu! OAuth client id and secret are required")
        self._client_id, self._client_secret = str(client_id), client_secret
        self.transport = transport or UrllibTransport()
        self.bucket = bucket or TokenBucket()
        self.cache = cache or ResponseCache(default_cache_dir())
        self.redirect_uri = redirect_uri
        self._token: str | None = None
        self._expires = 0.0
        self.user_id: int | None = None
        self.state = secrets.token_urlsafe(24)

    def __repr__(self):  # never leak secrets in logs
        return f"<OsuUserClient client_id={self._client_id} token={'set' if self._token else 'none'}>"

    # ---- OAuth
    def authorize_url(self) -> str:
        return AUTHORIZE_URL + "?" + urllib.parse.urlencode({
            "client_id": self._client_id, "redirect_uri": self.redirect_uri, "response_type": "code",
            "scope": SCOPES, "state": self.state})

    def exchange_code(self, code: str, state: str):
        if not secrets.compare_digest(state or "", self.state):
            raise UserModeError("OAuth state mismatch; login aborted")
        self.bucket.acquire()
        body = urllib.parse.urlencode({"client_id": self._client_id, "client_secret": self._client_secret,
                                       "code": code, "grant_type": "authorization_code",
                                       "redirect_uri": self.redirect_uri}).encode()
        status, _h, raw = self.transport.request("POST", TOKEN_URL, {
            "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": USER_AGENT}, body)
        if status != 200:
            raise UserModeError(f"token exchange failed with HTTP {status}")
        tok = json.loads(raw)
        self.set_token(tok["access_token"], float(tok.get("expires_in", 3600)))
        # The refresh token is deliberately discarded: log in again next time.

    def set_token(self, token: str, expires_in: float):
        self._token = token
        self._expires = time.time() + expires_in

    def forget(self):
        self._token, self._expires = None, 0.0

    # ---- API
    def _allowed(self, path: str) -> bool:
        if re.fullmatch(r"/me(/(osu|taiko|fruits|mania))?", path):
            return True
        m = re.fullmatch(r"/users/(\d+)/scores/(recent|best)", path)
        return bool(m and self.user_id is not None and int(m.group(1)) == self.user_id)

    def get(self, path: str, params: dict | None = None, use_cache: bool = True):
        if not self._allowed(path):
            raise UserModeError(f"endpoint not allowed in user mode: {path}")
        if not self._token or time.time() >= self._expires:
            raise UserModeError("not logged in (or token expired); run 'osutk user sync' again")
        url = API_BASE + path + (("?" + urllib.parse.urlencode(sorted((params or {}).items()))) if params else "")
        cache_key = f"{self._client_id}:{url}"
        if use_cache:
            hit = self.cache.get(cache_key)
            if hit is not None:
                return hit
        self.bucket.acquire()
        status, headers, raw = self.transport.request("GET", url, {
            "Authorization": f"Bearer {self._token}", "Accept": "application/json",
            "x-api-version": "20240529", "User-Agent": USER_AGENT})
        if status == 429:
            raise RateLimited(f"osu! says slow down (Retry-After: {headers.get('Retry-After', '?')}s). Not retrying.")
        if status == 401:
            self.forget()
            raise UserModeError("token rejected; log in again")
        if status != 200:
            raise UserModeError(f"HTTP {status} for {path}")
        data = json.loads(raw)
        self.cache.put(cache_key, data)
        return data

    def me(self, mode: str | None = None) -> dict:
        if mode and mode not in GAME_MODES:
            raise UserModeError(f"unknown mode {mode}")
        data = self.get("/me" + (f"/{mode}" if mode else ""))
        self.user_id = int(data["id"])
        return data

    def _scores(self, kind: str, mode: str, limit: int, include_fails: bool):
        if self.user_id is None:
            self.me()
        limit = max(1, min(int(limit), MAX_PER_PAGE))  # one page only, never a crawl
        params = {"mode": mode, "limit": limit}
        if kind == "recent":
            params["include_fails"] = int(include_fails)
        return self.get(f"/users/{self.user_id}/scores/{kind}", params)

    def recent_scores(self, mode="osu", limit=50, include_fails=False):
        return self._scores("recent", mode, limit, include_fails)

    def best_scores(self, mode="osu", limit=50):
        return self._scores("best", mode, limit, False)


# ---- optional keyring (short-lived access token only)
def keyring_save(client: OsuUserClient) -> bool:
    try:
        import keyring  # type: ignore
    except ImportError:
        return False
    keyring.set_password("osutk", "access_token", json.dumps({"t": client._token, "e": client._expires}))
    return True


def keyring_load(client: OsuUserClient) -> bool:
    try:
        import keyring  # type: ignore
    except ImportError:
        return False
    raw = keyring.get_password("osutk", "access_token")
    if not raw:
        return False
    obj = json.loads(raw)
    if obj["e"] <= time.time() + 30:
        return False
    client._token, client._expires = obj["t"], obj["e"]
    return True


# ---- browser login with a one-shot loopback server
def wait_for_code(redirect_uri: str, timeout: float = 180) -> tuple[str, str]:
    u = urllib.parse.urlparse(redirect_uri)
    if u.hostname not in ("127.0.0.1", "localhost"):
        raise UserModeError("redirect URI must point at 127.0.0.1 or localhost")
    result: dict = {}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result["code"] = (qs.get("code") or [""])[0]
            result["state"] = (qs.get("state") or [""])[0]
            result["error"] = (qs.get("error") or [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"osu-toolkit: you can close this tab and return to the terminal.")

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", u.port or 80), H)
    srv.timeout = timeout
    try:
        srv.handle_request()
    finally:
        srv.server_close()
    if result.get("error") or not result.get("code"):
        raise UserModeError(f"login cancelled or failed: {result.get('error') or 'no code received'}")
    return result["code"], result["state"]


def store_scores(conn, kind: str, scores: list[dict]) -> int:
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    n = 0
    for s in scores:
        bm, bs = s.get("beatmap") or {}, s.get("beatmapset") or {}
        mods = s.get("mods") or []
        mods = "".join(m if isinstance(m, str) else m.get("acronym", "") for m in mods)
        conn.execute("INSERT OR REPLACE INTO api_scores VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (s.get("id"), kind, bm.get("id"), bs.get("title"), bm.get("version"), bm.get("difficulty_rating"),
                      s.get("accuracy"), s.get("pp"), s.get("rank"), s.get("max_combo"), mods or "NM",
                      s.get("ended_at") or s.get("created_at"), now))
        n += 1
    conn.commit()
    return n
