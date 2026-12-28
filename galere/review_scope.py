"""Exceptions to exact target checks agreed in an independently reviewed assessment."""

import re

from .store import Error


def parse(resources, note):
    """Only a card assessment can propose exceptions for independent review."""
    paths = {}
    for line in note["body"].splitlines():
        line = line.strip()
        if not line.startswith("Unrelated path:"):
            continue
        repo, _, path = line.removeprefix("Unrelated path:").strip().partition(" ")
        match = re.fullmatch(r"([\w./-]+)(?:#L([1-9]\d{0,8})-L([1-9]\d{0,8}))?", path)
        if (
            repo not in resources
            or not match
            or any(part in {"", ".", ".."} for part in match[1].removesuffix("/").split("/"))
            or (match[2] and (match[1].endswith("/") or int(match[2]) > int(match[3])))
        ):
            raise Error(
                "Give each Unrelated path field a configured owner/repo and one literal relative path."
            )
        paths.setdefault(repo, []).append(path)
    return paths


def _within_lines(change, span):
    """Require every complete diff hunk, including context, inside the original line range."""
    patch = change.get("patch")
    if change["status"] != "modified" or not isinstance(patch, str):
        return False
    first, last = map(int, span[1:].split("-L"))
    additions = deletions = old = new = 0
    for line in patch.split("\n"):
        if line.startswith("@@"):
            hunk = re.match(r"@@ -([0-9]{1,9})(?:,([0-9]{1,9}))? \+[0-9]+(?:,([0-9]{1,9}))? @@", line)
            if not hunk or old or new:
                return False
            start, old, new = int(hunk[1]), int(hunk[2] or 1), int(hunk[3] or 1)
            if not old or start < first or start + old - 1 > last:
                return False
        elif line.startswith("+"):
            additions += 1
            new -= 1
        elif line.startswith("-"):
            deletions += 1
            old -= 1
        elif line.startswith(" "):
            old -= 1
            new -= 1
        else:
            return False
    return (
        old == new == 0
        and additions + deletions > 0
        and additions == change.get("additions")
        and deletions == change.get("deletions")
    )


def _unrelated_file(change, paths):
    if not isinstance(change, dict) or change.get("status") not in ("added", "modified", "removed"):
        return False
    name = change.get("filename")
    if not isinstance(name, str) or "previous_filename" in change:
        return False
    for path in paths:
        filename, _, span = path.partition("#")
        if span:
            if name == filename and _within_lines(change, span):
                return True
        elif name == path or (path.endswith("/") and name.startswith(path)):
            return True
    return False


def unrelated_advance(gh, repo, base, head, paths):
    if not paths:
        return False
    comparison = gh.comparison(repo, base, head)
    files = comparison.get("files")
    # GitHub caps the file list at 300, even when commits are paginated.
    return (
        comparison.get("status") == "ahead"
        and isinstance(files, list)
        and 0 < len(files) < 300
        and all(_unrelated_file(change, paths) for change in files)
    )
