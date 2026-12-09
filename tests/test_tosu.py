import time

import pytest

from osutk import tosu
from mock_tosu import MockTosu, v2_message


def test_only_loopback_ws_urls():
    assert tosu.check_url("ws://127.0.0.1:24050/websocket/v2") == ("127.0.0.1", 24050, "/websocket/v2")
    assert tosu.check_url("ws://localhost:24050/ws")[0] == "localhost"
    for bad in ("ws://192.168.1.5:24050/websocket/v2", "wss://127.0.0.1/websocket/v2", "http://127.0.0.1:24050/json/v2",
                "ws://tosu.example.com/websocket/v2", "ws://127.0.0.1.evil.example/ws"):
        with pytest.raises(ValueError):
            tosu.check_url(bad)


def test_normalize_v2_and_v1():
    n = tosu.normalize(v2_message())
    assert n["source"] == "tosu v2" and n["state"] == 2 and n["state_name"] == "play"
    assert n["map"]["title"] == "Alpha" and n["map"]["stars"] == 5.25 and n["map"]["md5"].startswith("b5959a5f")
    assert n["play"]["accuracy"] == 97.5 and n["play"]["combo"] == 321 and n["play"]["misses"] == 2 and n["play"]["mods"] == "HD"
    v1 = {"menu": {"state": 2, "bm": {"md5": "x", "metadata": {"artist": "A", "title": "T", "difficulty": "D", "mapper": "M"},
                                       "stats": {"SR": 5.5, "fullSR": 6.0}}, "mods": {"str": "DT"}},
          "gameplay": {"name": "p", "accuracy": 98.1, "combo": {"current": 50, "max": 60}, "pp": {"current": 100, "fc": 150},
                       "hits": {"0": 1, "unstableRate": 90.0}, "score": 5}}
    n = tosu.normalize(v1)
    assert n["source"] == "tosu v1" and n["map"]["title"] == "T" and n["play"]["misses"] == 1 and n["play"]["ur"] == 90.0
    assert tosu.normalize({})["map"]["title"] is None


def test_client_reads_fragmented_frames_and_answers_ping():
    m = MockTosu()
    try:
        c = tosu.TosuClient(m.url, timeout=3).connect()
        a = tosu.normalize(c.recv_json())  # first message arrives in two fragments after a ping
        b = tosu.normalize(c.recv_json())
        c.close()
        assert a["play"]["combo"] == 321 and b["play"]["combo"] == 400
        time.sleep(0.2)
        assert m.pongs >= 1
        assert m.requests[0].startswith("GET /websocket/v2 ")
    finally:
        m.close()


def test_client_errors_cleanly():
    with pytest.raises(tosu.TosuError, match="not running"):
        tosu.TosuClient("ws://127.0.0.1:9/websocket/v2", timeout=1).connect()
    m = MockTosu(path="/websocket/v2")
    try:
        with pytest.raises(tosu.TosuError, match="refused"):
            tosu.TosuClient(f"ws://127.0.0.1:{m.port}/nope", timeout=2).connect()
    finally:
        m.close()


def test_bridge_waits_then_connects():
    absent = tosu.TosuBridge("ws://127.0.0.1:9/websocket/v2", retry=0.1).start()
    time.sleep(0.3)
    s = absent.snapshot()
    absent.stop()
    assert s["enabled"] and not s["connected"] and "not running" in s["error"] and s["live"] is None
    m = MockTosu(forever=True)
    try:
        b = tosu.TosuBridge(m.url, retry=0.1).start()
        for _ in range(50):
            if b.snapshot()["messages"] >= 2:
                break
            time.sleep(0.05)
        s = b.snapshot()
        b.stop()
        assert s["connected"] and s["live"]["map"]["title"] == "Alpha" and s["age_s"] < 5
    finally:
        m.close()
