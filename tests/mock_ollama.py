"""A fake Ollama on 127.0.0.1 for tests: /api/tags and /api/generate (stream false)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class MockOllama:
    def __init__(self, models=("llama3.2:latest",), reply="Mock coach: work on accuracy first."):
        self.models, self.reply, self.requests = list(models), reply, []
        mock = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                mock.requests.append(("GET", self.path, None))
                if self.path == "/api/tags":
                    return self._send(200, {"models": [{"name": m} for m in mock.models]})
                self._send(404, {"error": "not found"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                mock.requests.append(("POST", self.path, body))
                if self.path == "/api/generate":
                    if body.get("model") not in [m.split(":")[0] for m in mock.models] + mock.models:
                        return self._send(404, {"error": f"model '{body.get('model')}' not found"})
                    return self._send(200, {"model": body["model"], "response": mock.reply, "done": True})
                self._send(404, {"error": "not found"})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def __enter__(self):
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *a):
        self.srv.shutdown()
        self.srv.server_close()
