"""Bounded local detail, separate from permanent administrative history."""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

from .store import Error, encode


def _encoded_prefix(kind):
    """Match PEM in the Hermes secret editor, including LF and CRLF variants."""
    header = f"-----BEGIN {kind}-----".encode()
    # Keep only complete base64 triples to avoid including any payload bytes.
    return re.escape(base64.b64encode(header[: len(header) // 3 * 3]).decode())


ENCODED_KEY = re.compile(
    "(?:"
    + "|".join(
        _encoded_prefix(kind + "PRIVATE KEY") for kind in ("", "RSA ", "EC ", "OPENSSH ", "ENCRYPTED ")
    )
    + ")[A-Za-z0-9+/=]*"
)
CREDENTIAL = re.compile(
    r"(?i)(?:gh[pousr]_|github_pat_|(?<![a-z0-9])sk-)[A-Za-z0-9._-]{8,}|"
    r"(?:(?:bearer|basic)\s+|(?:token|secret|password|api_key)\s*[=:]\s*)[^\s,;]+|"
    r"-----BEGIN [\w ]*PRIVATE KEY-----[\s\S]*?(?:-----END [\w ]*PRIVATE KEY-----|$)"
)


def redact(text, secrets=()):
    for value in secrets:
        if value:
            text = text.replace(value, "[redacted]")
    return CREDENTIAL.sub("[redacted]", ENCODED_KEY.sub("[redacted]", text))


def location(store, run):
    return store.root / "detail" / (run["id"] + ".jsonl")


class Log:
    def __init__(self, store, run, secrets=()):
        self.store = store
        self.path = location(store, run)
        self.secrets = tuple(set(secrets))
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)

    def prompt(self, text):
        """Redact before splitting so no credential can span two records."""
        filtered = redact(text, self.secrets)
        for start in range(0, len(filtered), 15000):
            self.write("prompt", filtered[start : start + 15000])

    def write(self, kind, text):
        value = redact(str(text), self.secrets)[:16000]
        with self.path.open("a", encoding="utf-8") as file:
            file.write(encode(dict(at=self.store.now(), kind=kind, text=value)) + "\n")
        self.path.chmod(0o600)


def transcript(store, run, offset=0):
    path = location(store, run)
    if type(offset) is not int or offset < 0:
        raise Error("Invalid transcript position")
    items = []
    end = offset
    try:
        with path.open("rb") as file:
            file.seek(offset)
            for raw in file:
                if not raw.endswith(b"\n"):
                    break
                items.append(json.loads(raw))
                end += len(raw)
                if end - offset >= 128000:
                    break
    except FileNotFoundError:
        pass
    return dict(
        items=items,
        offset=end,
        done=bool(run["handled"]),
        state=run["state"],
        result=run["result"],
        message=run["message"],
    )


def prune(store):
    """Oldest first across all projects, counting fine samples and run logs together."""
    from .config import settings

    with store.transaction(read=True) as tx:
        limits = settings(tx)
        expiry = tx.at - 86400 * limits["detail_days"]
        rows = tx.all("SELECT at,length(metrics) AS bytes FROM samples ORDER BY at")
        active = {r["id"] for r in tx.all("SELECT id FROM runs WHERE handled=0")}
    items = [(r["at"], r["bytes"], None) for r in rows]
    for path in (store.root / "detail").glob("*.jsonl"):
        if path.is_file() and not path.is_symlink() and path.stem not in active:
            stat = path.stat()
            items.append((stat.st_mtime, stat.st_size, path))
    total = sum(size for _, size, _ in items)
    budget = limits["detail_mib"] * 1048576
    cutoff = None
    for at, size, path in sorted(items, key=lambda x: x[0]):
        if at >= expiry and total <= budget:
            break
        if isinstance(path, Path):
            path.unlink(missing_ok=True)
        else:
            cutoff = at
        total -= size
    if cutoff is not None:
        with store.transaction() as tx:
            tx.execute("DELETE FROM samples WHERE at<=?", cutoff)
