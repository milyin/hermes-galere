"""One-off local text assignments through the Galère Worker supervisor."""

from __future__ import annotations

import sys

from . import host, ollama, protocol
from .store import Error, encode


def local_parser(parser):
    parser.description = (
        "Run one Ollama Worker without a project, shell, GitHub access or a hosted model. "
        "Pass a task as one quoted argument or pipe it on stdin. Galère keeps a redacted local log."
    )
    parser.add_argument("task", nargs="?", help="Task text. Omit or use - to read standard input.")
    parser.add_argument("--list", action="store_true", help="List installed local model tags without inference")
    parser.add_argument("--model", default="", help="Exact local tag, for example qwen2.5-coder:7b")
    parser.add_argument("--json", action="store_true", help="Include the run ID, model and token counts")
    parser.add_argument("--http-only", action="store_true", help="Require the native API on 127.0.0.1:11434")
    parser.set_defaults(func=local_command)


def run_task(store, task, model="", *, http_only=False):
    from . import runtime

    if host.paused(store):
        raise Error("Hermes is paused. Resume it before starting a Worker.")
    scheduler = runtime.engine(store)
    run = scheduler.reserve_local(task, model, http_only=http_only)
    try:
        raw = runtime.supervise(store, run["id"])
    finally:
        scheduler.collect(run["request"])
    with store.transaction(read=True) as tx:
        saved = tx.run(run["id"])
    if saved["state"] != "finished" or raw is None:
        raise Error(saved["message"] or "Local task did not finish. Check Galère’s run log.")
    result = protocol.decode(raw, run)
    return dict(
        run=run["id"], model=saved["config"]["model"], status=saved["result"],
        answer=result["reason"], metrics=saved["metrics"],
    )


def local_command(args):
    try:
        store, staff = host.installation()
        if staff:
            raise Error("Use the default Hermes profile to run a local Worker.")
        if args.list:
            if args.task is not None or args.model:
                raise Error("Use --list on its own or with --json and --http-only.")
            catalog = ollama.check_access(store, http_only=args.http_only)
            if args.json:
                print(encode(catalog))
            else:
                print(f"Local Ollama ({catalog['backend']})")
                for name in sorted(catalog["models"]):
                    print(name + (" (default)" if name == catalog["model"] else ""))
            return
        text = args.task
        if text in {None, "-"}:
            if sys.stdin.isatty():
                raise Error("Provide a quoted task or pipe text to hermes galere-local.")
            text = sys.stdin.read(32001)
        result = run_task(store, text, args.model, http_only=args.http_only)
        if args.json:
            print(encode(result))
        else:
            print("".join(c for c in result["answer"] if c.isprintable() or c in "\n\t"))
        if result["status"] != "ready":
            raise SystemExit(2)
    except Error as exc:
        if args.json:
            print(encode(dict(status="error", error=str(exc))))
            raise SystemExit(1) from None
        raise SystemExit(str(exc)) from None
