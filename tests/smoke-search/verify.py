import json
import sys
import time
import urllib.error
import urllib.request


def frames(chunks):
    pending = b""
    for chunk in chunks:
        pending += chunk
        while b"\n\n" in pending:
            frame, pending = pending.split(b"\n\n", 1)
            lines = frame.decode("utf-8").splitlines()
            event = "message"
            data = []
            for line in lines:
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    data.append(line[5:].lstrip())
                elif line and not line.startswith(":"):
                    raise AssertionError(f"unexpected SSE line: {line}")
            if data:
                yield event, "\n".join(data)
    if pending:
        raise AssertionError("incomplete SSE frame at EOF")


def main():
    deadline = time.monotonic() + 120
    while True:
        try:
            urllib.request.urlopen("http://frontend:3000/api/search/health", timeout=2).read()
            break
        except (OSError, urllib.error.URLError):
            if time.monotonic() >= deadline:
                raise RuntimeError("frontend/backend did not become ready within 120 seconds")
            time.sleep(1)
    req = urllib.request.Request("http://frontend:3000/api/search", data=json.dumps({"query": "orbit"}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as response:
        assert response.status == 200
        assert response.headers.get_content_type() == "text/event-stream"
        events = list(frames(iter(lambda: response.read(7), b"")))
    assert len(events) == 3, events
    assert events[0][0] == "packages", events
    packages = json.loads(events[0][1])
    version = sys.argv[1] if len(sys.argv) > 1 else "1"
    prefix = "fixture-b" if version == "2" else "fixture"
    assert [(p["name"], p["version"], p["npm_url"]) for p in packages] == [
        (f"{prefix}-orbit", f"{version}.0.0", f"https://www.npmjs.com/package/{prefix}-orbit"),
        (f"{prefix}-river", f"{version}.0.1", f"https://www.npmjs.com/package/{prefix}-river"),
        (f"{prefix}-stone", f"{version}.0.2", f"https://www.npmjs.com/package/{prefix}-stone"),
    ], packages
    assert events[1] == ("message", "Fixture explanation."), events
    assert events[2] == ("done", "[DONE]"), events
    with urllib.request.urlopen("http://provider:9000/calls", timeout=5) as response:
        calls = json.load(response)
        assert calls["chat"] >= 1 and calls["embeddings"] == calls["chat"] + 1
    print("Packages:", ", ".join(f"{p['name']}@{p['version']}" for p in packages))
    print("Explanation:", events[1][1])
    print("PASS: ordered packages, explanation and terminal SSE event")

if __name__ == "__main__":
    main()
