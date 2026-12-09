"""Desktop window around the local web UI, using pywebview (BSD-3).

`osutk desktop` starts the same 127.0.0.1 server on a free port in a background thread and
opens it in a native window. `--smoke N` loads the page, checks it rendered, prints a line
and closes after N seconds (used for headless checks under Xvfb).
"""
from __future__ import annotations

import os
import sys
import threading
import time


def run(db_path, port: int = 0, smoke: float | None = None, width: int = 1440, height: int = 900) -> int:
    try:
        import webview  # type: ignore
    except ImportError:
        print("The desktop window needs pywebview: pip install -e \".[desktop]\"", file=sys.stderr)
        return 2
    from .server import serve_in_thread

    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")
    srv, _t = serve_in_thread(db_path, port=port)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    win = webview.create_window("osu-toolkit", url, width=width, height=height, min_size=(960, 640),
                                background_color="#141415", text_select=True)
    result = {"ok": False}

    def on_loaded():
        if smoke is None:
            return
        # The page's CSP forbids eval, so pywebview's evaluate_js cannot be used. Instead wait for the
        # requests that only app.js makes once it runs: proof the window rendered and the script booted.
        need = {"/", "/static/app.js", "/static/app.css", "/api/summary"}
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not need <= srv.seen:
            time.sleep(0.1)
        result["ok"] = need <= srv.seen
        print(f"SMOKE {'OK' if result['ok'] else 'FAIL'} window loaded {url}; requests seen: {sorted(srv.seen)}", flush=True)
        threading.Timer(float(smoke), win.destroy).start()

    win.events.loaded += on_loaded
    print(f"osu-toolkit desktop: {url}", flush=True)
    try:
        webview.start(private_mode=True)
    finally:
        srv.shutdown()
        srv.server_close()
    return 0 if (smoke is None or result["ok"]) else 1
