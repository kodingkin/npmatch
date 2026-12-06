import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

calls = {"embeddings": 0, "chat": 0}

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/calls":
            self.send_error(404)
            return
        self.respond(json.dumps(calls).encode(), "application/json")

    def respond(self, body, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/embeddings" and body.get("input") == "orbit" and body.get("model") == "text-embedding-3-small":
            calls["embeddings"] += 1
            data = {"object": "list", "data": [{"object": "embedding", "index": 0, "embedding": [1, 0] + [0] * 1534}], "model": body["model"]}
            self.respond(json.dumps(data).encode(), "application/json")
        elif self.path == "/v1/chat/completions" and body.get("model") == "gpt-4o" and body.get("stream") is True:
            prompt = body["messages"][0]["content"]
            if not any(all(f"{prefix}-{name}" in prompt for name in ("orbit", "river", "stone")) for prefix in ("fixture", "fixture-b")):
                self.send_error(400, "missing candidates")
                return
            calls["chat"] += 1
            chunk = {"id": "fixture", "object": "chat.completion.chunk", "created": 0, "model": "gpt-4o", "choices": [{"index": 0, "delta": {"content": "Fixture explanation."}, "finish_reason": None}]}
            payload = f'data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n'.encode()
            self.respond(payload, "text/event-stream")
        else:
            self.send_error(400, "unexpected request")

ThreadingHTTPServer(("0.0.0.0", 9000), Handler).serve_forever()
