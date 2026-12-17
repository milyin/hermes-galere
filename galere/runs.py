"""Atomic handshake between scheduler and an independently supervised invocation."""

from .prompts import signature
from .store import Error, encode


def claim(store, run_id, pid, born, *, owner_key=None):
    with store.transaction("supervisor") as tx:
        run = tx.run(run_id)
        if run["handled"] or run["state"] != "reserved" or run["cancel"]:
            return None
        if tx.one("SELECT 1 FROM completions WHERE request=?", run["request"]):
            return None
        tx.execute(
            """UPDATE runs SET state='running',start=?,heartbeat=?,owner=?,started_pid=?,owner_key=?
                 WHERE id=?""",
            tx.at,
            tx.at,
            pid,
            born,
            owner_key,
            run_id,
        )
        tx.event(
            "run.started",
            run["project"],
            card=run["card"],
            run=run_id,
            worker=run["worker"],
            session=run["session"],
        )
        return tx.run(run_id)


def identify(store, run, model, *, thread=None, turn=None):
    with store.transaction("supervisor") as tx:
        current = tx.run(run["id"])
        if current["handled"] or current["cancel"]:
            raise Error("This invocation has been cancelled")
        cfg = run["config"]
        cfg["model"] = model
        cfg["signature"] = signature(run)
        tx.execute(
            "UPDATE runs SET config=?,turn=coalesce(?,turn),heartbeat=? WHERE id=?",
            encode(cfg),
            turn,
            tx.at,
            run["id"],
        )
        if thread:
            tx.execute("UPDATE sessions SET thread=? WHERE id=?", thread, run["session"])


def heartbeat(store, run):
    with store.transaction("supervisor") as tx:
        status = tx.run(run)
        if status["handled"] or status["cancel"]:
            return False
        tx.execute("UPDATE runs SET heartbeat=? WHERE id=?", tx.at, run)
    return True
