"""Bound repeated automatic visits without charging retries or human decisions."""

import hashlib
import json


def reset(tx, card):
    tx.execute("DELETE FROM options WHERE name=?", "visits-" + card)


def decision(tx, row, evidence):
    """Re-reading the same operator approval is not another human decision."""
    if not row["source"]:
        reset(tx, row["id"])
        return
    identity = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    state = read(tx, row)
    if state.get("decision") != identity:
        state.update(counts={}, path=[], decision=identity)
        tx.set_option("visits-" + row["id"], state)


def record(tx, row, run, status):
    if row["phase"] in {"closed", "blocked"}:
        reset(tx, row["id"])
        return
    config = run["config"]
    # A supervisor finishing a pre-graph reply has no placement to count.
    if not config.get("pipeline") or not config.get("step"):
        return
    state = read(tx, row)
    pos = config["pipeline"] + "/" + config["step"]
    state["counts"][pos] = state["counts"].get(pos, 0) + 1
    state["path"] = state["path"][-23:] + [{"at": pos, "choice": status}]
    state["run"] = run["id"]
    tx.set_option("visits-" + row["id"], state)


def read(tx, row):
    snapshot = row["snapshot"] or {}
    identity = [row["generation"], snapshot.get("revision")]
    data = tx.option("visits-" + row["id"])
    if data and data.get("identity") == identity:
        return data
    return {"identity": identity, "counts": {}, "path": []}


def repeated(tx, row):
    """Count complete laps ending at this placement. Varying the intermediate
    choices or handing off to another pipeline cannot evade the ceiling.
    """
    snap = row["snapshot"]
    if not snap or row["purpose"] == "resend":
        return None
    state = read(tx, row)
    key = snap["active"] + "/" + snap["state"]
    limit = snap.get("loop_limit", 3)
    if state["counts"].get(key, 0) < limit:
        return None
    state["paused"] = key
    tx.set_option("visits-" + row["id"], state)
    path = state["path"]
    last = next((i for i in reversed(range(len(path))) if path[i]["at"] == key), None)
    trail = [s["at"] + " (" + s["choice"] + ")" for s in path[last:]] if last is not None else ["…"]
    message = (
        f"Loop paused after {limit} visits to {key}. "
        + " → ".join([*trail, key])
        + ". Inspect the replies and routes before retrying."
    )
    tx.event(
        "pipeline.loop",
        row["project"],
        card=row["id"],
        run=state["run"],
        generation=row["generation"],
        pipeline=snap["active"],
        step=snap["state"],
        limit=limit,
        path=path,
    )
    return message, state["run"]
