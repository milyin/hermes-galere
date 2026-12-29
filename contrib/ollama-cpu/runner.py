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
        if role == "system" and request.get("tools"):
            text += (
                "\n\n# Tools\n\nYou may call one or more functions to assist with the user query."
                "\n\nYou are provided with function signatures within <tools></tools>:\n<tools>\n"
                + "\n".join(json.dumps(tool, ensure_ascii=False) for tool in request["tools"])
                + "\n</tools>\n\nFor each function call, return a json object with function name and arguments "
                "within <tool_call></tool_call> with NO other text. Do not include any backticks or "
                "```json.\n<tool_call>\n"
                '{"name": <function-name>, "arguments": <args-json-object>}\n</tool_call>'
            )
        elif role == "assistant" and msg.get("tool_calls"):
            text = "\n".join(
                "<tool_call>\n" + json.dumps(call["function"]) + "\n</tool_call>"
                for call in msg["tool_calls"]
            )
        elif role == "tool":
            role, text = "user", "<tool_response>\n" + text + "\n</tool_response>"
        parts.append(f"<|im_start|>{role}\n{text}<|im_end|>\n")
    return "".join(parts) + "<|im_start|>assistant\n"


def encode(response):
    return json.dumps(response, ensure_ascii=False).encode("utf-8")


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
    # Only normal completion and the output limit finish the native counter report.
    if result.returncode not in (0, 10):
        raise SystemExit(result.returncode)
    report = json.loads(result.stderr.splitlines()[-1])
    if not isinstance(report, dict):
        raise ValueError
    counters = {
        key: value
        for key, value in report.items()
        if key in ("prompt_eval_count", "eval_count", "prompt_eval_duration", "eval_duration")
        and type(value) is int
        and value >= 0
    }
    # Deliver errors as complete responses without generated text or tool calls.
    if result.returncode == 10:
        return encode(dict(error="CPU output limit reached", **counters))
    try:
        # JSON escapes can decode to unpaired surrogates. Encode before writing any bytes.
        return encode(reply(request, result, counters))
    except (ValueError, RecursionError):
        return encode(dict(error="Invalid CPU reply", **counters))


def reply(request, result, counters):
    content = result.stdout.decode().strip()
    message = dict(role="assistant", content=content)
    if request.get("tools") and content.startswith("<tool_call>"):
        call = re.fullmatch(r"<tool_call>\s*(\{.*\})\s*</tool_call>", content, re.DOTALL)
        if not call:
            raise ValueError
        message.update(content="", tool_calls=[dict(function=json.loads(call[1]))])
    return dict(model=request["model"], message=message, done=True, done_reason="stop", **counters)


def main():
    model = weights()
    if sys.argv[1:] == ["/api/tags"]:
        info = dict(name=TAG, model=TAG, size=model.stat().st_size, capabilities=["completion", "tools"])
        return encode({"models": [info]})
    if sys.argv[1:] == ["/api/chat"]:
        return infer(model, json.load(sys.stdin))
    raise ValueError


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(main() + b"\n")
    except (ValueError, KeyError, TypeError, OSError, IndexError, RecursionError):
        raise SystemExit(2) from None
