"""Optional Discord Rich Presence through the local Discord app (pypresence, local IPC only).

Off by default. You need your OWN Discord application id (discord.com/developers -> New Application);
no id is shipped. Updates at most every 15 seconds, as Discord asks.
"""
from __future__ import annotations

import os
import threading
import time

MIN_INTERVAL = 15.0


def client_id_from(arg=None) -> str:
    cid = arg or os.environ.get("OSUTK_DISCORD_CLIENT_ID")
    if not cid or not str(cid).isdigit():
        raise ValueError("Discord presence needs your own application id: --client-id 123... or OSUTK_DISCORD_CLIENT_ID "
                         "(create one at discord.com/developers/applications)")
    return str(cid)


def activity(latest: dict | None, live: dict | None = None, session: dict | None = None) -> dict:
    """What to show. Live tosu data while playing wins; otherwise the last saved play and the session."""
    if live and live.get("state") in (2, "play") or (live and live.get("state_name") == "play"):
        m, p = live["map"], live["play"]
        details = f"{m.get('artist') or ''} - {m.get('title') or ''} [{m.get('version') or ''}]".strip(" -")
        state = f"{p.get('accuracy') or 0:.2f}% · {p.get('combo') or 0}x · {p.get('misses') or 0} miss"
        return {"details": details[:128], "state": state[:128], "large_text": f"{m.get('stars') or 0:.2f} stars"}
    if latest:
        details = f"{latest.get('artist') or 'Unknown'} - {latest.get('title') or ''} [{latest.get('version') or ''}]"
        state = f"Last play {latest.get('accuracy', 0) * 100:.2f}% {latest.get('grade') or ''}".strip()
        if session:
            state += f" · {session.get('plays')} plays this session"
        out = {"details": details[:128], "state": state[:128]}
        if latest.get("stars"):
            out["large_text"] = f"{latest['stars']:.2f} stars"
        return out
    return {"details": "osu-toolkit", "state": "Between maps"}


class PresenceBridge:
    """Background thread: reads the latest local play (and tosu, if given) and updates Discord when it changes."""

    def __init__(self, client_id: str, db_path, tosu=None, interval: float = MIN_INTERVAL, presence_cls=None):
        self.client_id = client_id_from(client_id)
        self.db_path, self.tosu = db_path, tosu
        self.interval = max(MIN_INTERVAL, float(interval))
        if presence_cls is None:
            try:
                from pypresence import Presence as presence_cls
            except ImportError:
                raise RuntimeError("Discord presence needs pypresence: pip install \"osu-toolkit[discord]\"") from None
        self._cls = presence_cls
        self.rpc, self.started = None, None
        self.status, self.error, self.last, self.updates = "starting", None, None, 0
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="discord-presence")

    def current(self) -> dict:
        from . import local
        from .store import connect
        conn = connect(self.db_path)
        try:
            d = local.overlay(conn)
        finally:
            conn.close()
        live = (self.tosu.snapshot() or {}).get("live") if self.tosu else None
        return activity(d.get("latest"), live, d.get("session"))

    def tick(self) -> bool:
        if self.rpc is None:
            self.rpc = self._cls(self.client_id)
            self.rpc.connect()
            self.status, self.error = "connected", None
        act = self.current()
        if act != self.last:
            self.started = self.started or int(time.time())
            self.rpc.update(**act, start=self.started)
            self.last, self.updates = act, self.updates + 1
            return True
        return False

    def _run(self):
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as e:  # Discord not running, IPC pipe closed, ...
                self.status, self.error, self.rpc = "waiting for Discord", str(e), None
            self._stop.wait(self.interval)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self.rpc is not None:
            for f in ("clear", "close"):
                try:
                    getattr(self.rpc, f)()
                except Exception:
                    pass

    def snapshot(self) -> dict:
        return {"enabled": True, "status": self.status, "error": self.error, "updates": self.updates, "showing": self.last}
