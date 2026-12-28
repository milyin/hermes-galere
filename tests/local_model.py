"""A disposable Responses endpoint for real Codex process tests."""

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@contextmanager
def endpoint(respond, *, reports=None):
    calls = []

    class Local(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if self.path != "/v1/responses":
                self.send_error(404)
                return
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(body)
            index = len(calls)
            rid = f"resp_{index}"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()

            def event(kind, **kwargs):
                data = json.dumps(dict(type=kind, **kwargs))
                try:
                    self.wfile.write(f"event: {kind}\ndata: {data}\n\n".encode())
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    # The operator may deliberately cancel the active turn.
                    self.close_connection = True

            event("response.created", response=dict(id=rid, status="in_progress"))
            text = respond(body)
            msg = (
                dict(
                    id=f"msg_{index}",
                    type="message",
                    role="assistant",
                    status="completed",
                    content=[dict(type="output_text", text=text)],
                )
                if isinstance(text, str)
                else text
            )
            items = msg if isinstance(msg, list) else [msg]
            for i, item in enumerate(items):
                event("response.output_item.done", output_index=i, item=item)
            response = dict(id=rid, status="completed", output=items)
            counts = reports[index - 1] if reports is not None else (1, 1)
            if isinstance(counts, dict):
                response["usage"] = counts
            elif counts is not None:
                inputs, outputs = counts
                response["usage"] = dict(
                    input_tokens=inputs, output_tokens=outputs, total_tokens=inputs + outputs
                )
            event("response.completed", response=response)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Local)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port, calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def codex_home(folder, port):
    """Supply a model only. Galère must set its own per-session permissions."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "config.toml").write_text(f"""
model_provider = "sim"
model = "local-transport-only"
check_for_update_on_startup = false
[analytics]
enabled = false
[feedback]
enabled = false
[model_providers.sim]
name = "Galere test"
base_url = "http://127.0.0.1:{port}/v1"
wire_api = "responses"
""")
