#!/usr/bin/env python3
"""TEST-ONLY stand-in for llama-server (same CLI flags + HTTP protocol). Never used at runtime."""
import json, os, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODE = os.environ.get("FAKE_MODE", "ok")
args = sys.argv[1:]
print("ARGV:", " ".join(args), flush=True)
if MODE == "die":
    print("error: failed to load model (fake)", flush=True); sys.exit(1)
port = int(args[args.index("--port") + 1])
host = args[args.index("--host") + 1]
START = time.time()
PIECES = ['{"ans', 'wer": ', '"hi"}']
_REPLIES = [r for r in os.environ.get("FAKE_REPLIES", "").split("\x1e") if r]     # one reply per request, in order
_REPLY_FILE = os.environ.get("FAKE_REPLY_COUNTER")

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        loading = MODE == "load_delay" and time.time() - START < 1.0
        self.send_response(503 if loading else 200); self.end_headers()
        self.wfile.write(b'{"status":"loading"}' if loading else b'{"status":"ok"}')
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if MODE == "reject_schema" and "response_format" in body:
            self.send_response(400); self.end_headers(); self.wfile.write(b'{"error":"json_schema and grammar"}'); return
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        if MODE == "delay_first": time.sleep(3)
        pieces = PIECES if MODE != "slow" else ["x"] * 100
        if _REPLIES:
            n = int(open(_REPLY_FILE).read() or 0) if _REPLY_FILE and os.path.exists(_REPLY_FILE) else 0
            if _REPLY_FILE: open(_REPLY_FILE, "w").write(str(n + 1))
            text = _REPLIES[min(n, len(_REPLIES) - 1)]
            pieces = [text[i:i + 7] for i in range(0, len(text), 7)]
        try:
            for p in pieces:
                self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {"content": p}}]}) + "\n\n").encode())
                self.wfile.flush()
                if MODE == "slow": time.sleep(0.1)
            self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

ThreadingHTTPServer((host, port), H).serve_forever()
