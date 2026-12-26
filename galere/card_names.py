"""Allocate human-readable card references under the store's write lock."""

import re

from .store import Error

BASE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def prefix(cfg):
    return cfg.get("card_prefix") or re.sub("[^A-Za-z0-9]", "", cfg["name"])[:4].upper() or "CARD"


def github_name(cfg, source):
    if source and (issue := re.fullmatch(r"https://github\.com/[^/]+/([^/]+)/issues/(\d+)", source)):
        name = issue[2]
        if cfg.get("github_card_name") == "repository-issue":
            repo = issue[1].strip("._-")[:32]
            if repo:
                name = repo + "-" + name
        # Older stores accepted issue URLs whose numbers cannot fit a card name.
        if BASE_NAME.fullmatch(name):
            return name
    return None


def allocate(conn, cfg, value, *, current=None, generated=False):
    """IDs are alphanumeric. The mandatory separator keeps the two namespaces distinct."""
    start = prefix(cfg) + "-"
    if not generated and isinstance(value, str) and value.lower().startswith(start.lower()):
        value = value[len(start) :]
    if not isinstance(value, str) or not BASE_NAME.fullmatch(value):
        raise Error("Start the card name with a letter or digit. Use up to 64 letters, digits, dots, _ or -.")
    base = candidate = start + value
    suffix = 0
    while match := conn.execute("SELECT id FROM cards WHERE name=?", (candidate,)).fetchone():
        if current:
            if match["id"] == current:
                break
            raise Error("That card name is already in use. Choose another name.")
        suffix += 1
        candidate = f"{base}_{suffix}"
    return candidate


def backfill(conn):
    # Match the defaults used when parsing old project YAML without rewriting project Git.
    conn.execute(
        "UPDATE projects SET config=json_insert(config,'$.card_prefix','','$.github_card_name','issue')"
    )
    for project in conn.execute("SELECT id,config FROM projects ORDER BY created,id"):
        cfg = project["config"]
        rows = conn.execute(
            "SELECT id,source FROM cards WHERE project=? ORDER BY created,id", (project["id"],)
        ).fetchall()
        for number, row in enumerate(rows, 1):
            base = github_name(cfg, row["source"]) or f"local-{number}"
            name = allocate(conn, cfg, base, generated=True)
            conn.execute("UPDATE cards SET name=? WHERE id=?", (name, row["id"]))
