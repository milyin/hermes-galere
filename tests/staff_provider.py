"""Loopback Chat Completions endpoint for the Hermes Staff integration probe."""

import json
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "fixture-agent"


@contextmanager
def provider(script):
    seen = []

    class Local(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_json(self, body):
            raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path not in {"/v1/models", "/api/v1/models"}:
                self.send_error(404)
                return
            self.send_json(dict(object="list", data=[dict(id=MODEL, object="model")]))

        def do_POST(self):
            if self.path != "/v1/chat/completions":
                self.send_error(404)
                return
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(request)
            event = script(request)
            call = isinstance(event, dict)
            content = {"role": "assistant", "content": None if call else event}
            if call:
                content["tool_calls"] = [
                    {
                        "id": "call_" + str(len(seen)),
                        "type": "function",
                        "function": {"name": "galere_staff", "arguments": json.dumps(event)},
                    }
                ]
            meta = dict(id="chatcmpl-fixture", model=MODEL, created=int(time.time()))
            stop = "tool_calls" if call else "stop"
            if not request.get("stream"):
                self.send_json(
                    dict(
                        **meta,
                        object="chat.completion",
                        choices=[dict(index=0, message=content, finish_reason=stop)],
                    )
                )
                return
            if call:
                content["tool_calls"][0]["index"] = 0
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for delta, reason in ((content, None), ({}, stop)):
                event = dict(
                    **meta,
                    object="chat.completion.chunk",
                    choices=[dict(index=0, delta=delta, finish_reason=reason)],
                )
                self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")

    with ThreadingHTTPServer(("127.0.0.1", 0), Local) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield (
                {
                    "provider": "custom",
                    "default": MODEL,
                    "context_length": 100000,
                    "base_url": f"http://127.0.0.1:{server.server_port}/v1",
                    "api_key": "local-test",
                },
                seen,
            )
        finally:
            server.shutdown()
            thread.join(timeout=3)
