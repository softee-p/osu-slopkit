"""Optional local coach: explains weaknesses in plain words from local scores, replays, the radar and drills.

Off by default. Without Ollama it writes rule-based text. With `--ollama` it asks a model on YOUR computer
(http://127.0.0.1:11434, Ollama's local API) to rewrite the same facts in friendlier words. Nothing else is sent anywhere:
only loopback addresses are accepted, and Ollama cloud models (names ending in "cloud") are refused.
"""
from __future__ import annotations

import http.client
import json
from urllib.parse import urlsplit

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "llama3.2"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}

PROMPT_TEMPLATE = """You are a friendly, honest osu! coach. Explain this player's weaknesses in plain words and give
three concrete things to practise this week. Use only the facts below; do not invent numbers. Keep it under 200 words,
no lists longer than three items, no hype.

Facts (from the player's own local scores and replays, computed by osu-toolkit):
{facts}

Rule-based notes already written by osu-toolkit (you may rephrase them):
{notes}
"""


class CoachError(ValueError):
    pass


def check_url(url: str) -> tuple[str, int]:
    u = urlsplit(url)
    if u.scheme != "http" or (u.hostname or "") not in LOOPBACK:
        raise CoachError(f"Ollama must run on this computer (http://127.0.0.1:11434); refusing {url!r}")
    return u.hostname, u.port or 11434


def check_model(model: str) -> str:
    if not model or "cloud" in model.lower():
        raise CoachError(f"refusing model {model!r}: only local models (Ollama cloud models would send your data out)")
    return model


# ---------------------------------------------------------------- facts
def gather(conn) -> dict:
    from . import progress
    d = progress.dashboard(conn)
    facts = {"plays": d["plays"], "radar": d["radar"]["axes"], "radar_notes": d["radar"]["notes"],
             "streak_days": d["streaks"]["current"], "sessions": len(d["sessions"])}
    if d["sessions"]:
        s = d["sessions"][0]
        facts["last_session"] = {"plays": s["plays"], "minutes": s["minutes"], "avg_accuracy": s["avg_accuracy"],
                                 "tilt": [t["text"] for t in s["tilt"]]}
    facts["tilted_sessions"] = sum(1 for s in d["sessions"] if s["tilt"])
    facts["recent_pbs"] = [{"title": a["title"], "version": a["version"], "value": round(a["value"], 2), "metric": a["metric"]}
                           for a in d["pbs"]["alerts"][:5]]
    try:
        from .drills import gather_weakness
        w = gather_weakness(conn)
        if w.get("by_band"):
            top = w["by_band"][0]
            facts["weakest_pattern"] = {"kind": top["kind"], "bpm": f"{top['band']}-{top['band'] + 19}",
                                        "miss_rate": round(top["miss_rate"], 4), "aim_misses": top["aim"], "tap_misses": top["tap"]}
        facts["analysed_replays"] = w.get("replays", 0)
    except Exception:
        pass
    try:
        from . import local, share
        reps = [r for r in local.list_replays(conn) if r.get("map_path")]
        if reps:
            res, _ = share.replay_analysis(conn, reps[0]["id"])
            facts["latest_replay"] = {"unstable_rate": round(res["unstable_rate"], 1) if res.get("unstable_rate") else None,
                                      "mean_error_ms": round(res["mean_error"], 1) if res.get("mean_error") is not None else None,
                                      "aim_misses": res.get("aim_misses"), "tap_misses": res.get("tap_misses")}
    except Exception:
        pass
    try:
        from . import insights
        p = insights.profile(conn)
        facts["style"] = {"group": p["label"], "source": p["source"]}
        n = insights.next_pb(conn)
        facts["next_pb"] = {"probability_next_20_plays": n["probability"], "best_pp": n["best_pp"]}
    except Exception:
        pass
    return facts


def rule_based(f: dict) -> list[str]:
    """Plain-words notes from fixed rules. Always available."""
    if not f.get("plays"):
        return ["No local plays yet. Run `osutk scan <your osu! folder>` and play a few maps, then ask again."]
    out = []
    axes = {k: v for k, v in (f.get("radar") or {}).items() if v is not None}
    if axes:
        low = min(axes, key=axes.get)
        high = max(axes, key=axes.get)
        out.append(f"Your strongest area right now is {high} ({axes[high]:.0f} of 100) and the weakest is {low} "
                   f"({axes[low]:.0f}). {f['radar_notes'].get(low, '')}".strip())
    w = f.get("weakest_pattern")
    if w:
        kind = "jumps" if w["kind"] == "jump" else "streams"
        side = "aim (your cursor wasn't on the note)" if w["aim_misses"] >= w["tap_misses"] else "timing (you were there but didn't press in time)"
        out.append(f"Most of your misses are on {kind} around {w['bpm']} BPM ({w['miss_rate']:.1%} of those notes), and most of "
                   f"them are {side}. The Drills page cuts these sections into short practice maps; play them at 0.9x first.")
    r = f.get("latest_replay")
    if r and r.get("unstable_rate"):
        ur = r["unstable_rate"]
        me = r.get("mean_error_ms")
        tone = "steady" if ur < 100 else "a bit loose" if ur < 150 else "loose"
        early = f" You hit {abs(me):.0f} ms {'early' if me < 0 else 'late'} on average, so try a {'+' if me < 0 else '-'}{min(15, abs(round(me))):.0f} ms offset." if me is not None and abs(me) >= 6 else ""
        out.append(f"In your latest replay your unstable rate was {ur:.0f}, which is {tone}.{early}")
    s = f.get("last_session")
    if s and s.get("tilt"):
        out.append("Last session showed signs of tilt: " + s["tilt"][0] + " Short breaks between attempts help more than one more retry.")
    elif f.get("tilted_sessions"):
        out.append(f"{f['tilted_sessions']} of your {f['sessions']} sessions had a tilt warning. Ending a session after a clear drop keeps practice useful.")
    if f.get("style"):
        out.append(f"Your top plays look most like the \"{f['style']['group']}\" group of players"
                   + (" (model trained on generated data, treat as a rough guide)." if "generated" in (f["style"].get("source") or "") else "."))
    if f.get("next_pb"):
        p = f["next_pb"]["probability_next_20_plays"]
        out.append(f"Chance of a new top play in your next 20 plays: about {p:.0%}.")
    if not out:
        out.append("Not enough data for specific advice yet; save replays (F2 on the results screen) so misses can be analysed.")
    return out


def build_prompt(f: dict, notes: list[str]) -> str:
    facts = json.dumps({k: v for k, v in f.items() if k != "radar_notes"}, indent=1, default=str)
    return PROMPT_TEMPLATE.format(facts=facts, notes="\n".join(f"- {n}" for n in notes))


# ---------------------------------------------------------------- ollama (local only)
def _request(url, method, path, body=None, timeout=60):
    host, port = check_url(url)
    c = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        c.request(method, path, body=json.dumps(body) if body is not None else None,
                  headers={"Content-Type": "application/json"} if body is not None else {})
        r = c.getresponse()
        data = r.read()
        if r.status != 200:
            raise CoachError(f"Ollama answered {r.status}: {data[:200].decode(errors='replace')}")
        return json.loads(data)
    except (OSError, http.client.HTTPException) as e:
        raise CoachError(f"Ollama is not reachable at {url} ({e})") from None
    finally:
        c.close()


def ollama_status(url=DEFAULT_URL) -> dict:
    try:
        d = _request(url, "GET", "/api/tags", timeout=3)
        return {"running": True, "url": url, "models": [m.get("name") for m in d.get("models", [])
                                                        if "cloud" not in (m.get("name") or "").lower()]}
    except CoachError as e:
        return {"running": False, "url": url, "error": str(e), "models": []}


def ask_ollama(prompt: str, url=DEFAULT_URL, model=DEFAULT_MODEL, timeout=120) -> str:
    check_model(model)
    d = _request(url, "POST", "/api/generate", {"model": model, "prompt": prompt, "stream": False,
                                                 "options": {"temperature": 0.3}}, timeout=timeout)
    text = (d.get("response") or "").strip()
    if not text:
        raise CoachError("Ollama returned an empty answer")
    return text


def coach(conn, use_ollama=False, url=DEFAULT_URL, model=DEFAULT_MODEL) -> dict:
    f = gather(conn)
    notes = rule_based(f)
    prompt = build_prompt(f, notes)
    out = {"notes": notes, "facts": f, "source": "rules", "text": "\n\n".join(notes), "prompt": prompt}
    if use_ollama:
        check_url(url)  # refuse remote hosts and cloud models loudly, before any fallback
        check_model(model)
        try:
            out["text"] = ask_ollama(prompt, url, model)
            out["source"] = f"ollama:{model}"
        except (CoachError, ValueError) as e:
            out["fallback_reason"] = str(e)
    return out
