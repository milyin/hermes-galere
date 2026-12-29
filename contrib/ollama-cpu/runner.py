#!/usr/bin/python3 -I
"""Optional stdin transport for the local Qwen2.5 Coder 7B Ollama package on Linux."""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path("/usr/share/ollama/.ollama/models")
TAG = "qwen2.5-coder:7b"
MANIFEST = ROOT / "manifests/registry.ollama.ai/library/qwen2.5-coder/7b"
TEMPLATE = "sha256:1e65450c30670713aa47fe23e8b9662bdf4065e81cc8e3cbfaa98924fcc0d320"


def blob(layer):
    if not re.fullmatch("sha256:[0-9a-f]{64}", layer["digest"]):
        raise ValueError
    path = ROOT / "blobs" / layer["digest"].replace(":", "-")
    if path.stat().st_size != layer["size"]:
        raise ValueError
    return path


def weights():
    package = json.loads(MANIFEST.read_bytes())
    config = json.loads(blob(package["config"]).read_bytes())
    if config.get("remote_host") or config.get("remote_model") or config["model_family"] != "qwen2":
        raise ValueError
    layers = {item["mediaType"].split(".")[-1]: item for item in package["layers"]}
    if layers["template"]["digest"] != TEMPLATE or config["model_format"] != "gguf":
        raise ValueError
    model = blob(layers["model"])
    with model.open("rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError
    return model


def chatml(request):
    """Render the Qwen2.5 template associated with the checked manifest."""
    parts = []
    for msg in request["messages"]:
        role = msg["role"]
        text = msg.get("content", "")
        if role not in {"system", "user", "assistant", "tool"}:
            raise ValueError
        text = text.replace("<|im_start|>", "[start]").replace("<|im_end|>", "[end]")
        if role == "assistant" and msg.get("tool_calls"):
            text = "\n".join(
                "<tool_call>\n" + json.dumps(call["function"]) + "\n</tool_call>"
                for call in msg["tool_calls"]
            )
        elif role == "tool":
            role, text = "user", "<tool_response>\n" + text + "\n</tool_response>"
        parts.append(f"<|im_start|>{role}\n{text}<|im_end|>\n")
    return "".join(parts) + "<|im_start|>assistant\n"


def infer(model, request):
    if request["model"] != TAG + ":local" or request["stream"] is not False:
        raise ValueError
    schema = json.dumps(request["format"]) if request.get("format") else ""
    prompt = schema + "\n" + chatml(request)
    result = subprocess.run(
        [Path(__file__).resolve().with_name("infer"), model, str(request["options"]["num_ctx"])],
        input=prompt.encode(),
        capture_output=True,
    )
    if result.returncode:
        raise SystemExit(result.returncode)
    counters = json.loads(result.stderr.splitlines()[-1])
    content = result.stdout.decode().strip()
    message = dict(role="assistant", content=content)
    return dict(model=request["model"], message=message, done=True, done_reason="stop", **counters)


def main():
    model = weights()
    if sys.argv[1:] == ["/api/tags"]:
        return {
            "models": [
                dict(name=TAG, model=TAG, size=model.stat().st_size, capabilities=["completion", "tools"])
            ]
        }
    if sys.argv[1:] == ["/api/chat"]:
        return infer(model, json.load(sys.stdin))
    raise ValueError


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError, IndexError):
        raise SystemExit(2) from None
