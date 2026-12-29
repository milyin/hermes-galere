"""Atomic handshake between scheduler and an independently supervised invocation."""

from . import protocol
from .prompts import signature
from .store import Error, encode


def previous_attempt(tx, card, generation, worker, config, context):
    """Recover only classified facts for the same step, never a previous diagnostic."""
    previous = tx.one(
        """SELECT config,metrics,state FROM runs WHERE card=? AND generation=? AND worker=?
             AND handled=1 AND purpose!='dialogue' ORDER BY rowid DESC LIMIT 1""",
        card,
        generation,
        worker,
    )
    if (
        previous
        and previous["state"] == "failed"
        and "fault" not in context["feedback"]
        and all(
            k in config and previous["config"].get(k) == config[k]
            for k in ("pipeline", "step", "graph_revision")
        )
        and (fault := previous["metrics"].get("validation"))
    ):
        context["feedback"]["fault"] = {"field": fault["field"], "category": fault["category"]}
    return previous


def claim(store, run_id, pid, born, *, owner_key=None):
    with store.transaction("supervisor") as tx:
        run = tx.run(run_id)
        if run["handled"] or run["state"] != "reserved" or run["cancel"]:
            return None
        if tx.one("SELECT 1 FROM completions WHERE request=?", run["request"]):
            return None
        # An older scheduler may already have reserved the resend before upgrade.
        context = run["context"]
        if run["purpose"] == "resend" and "feedback" not in context and run["config"].get("attempt", 1) > 1:
            context["feedback"] = protocol.turn_feedback(context)
            previous_attempt(tx, run["card"], run["generation"], run["worker"], run["config"], context)
            tx.execute("UPDATE runs SET context=? WHERE id=?", encode(context), run_id)
        tx.execute(
            """UPDATE runs SET state='running',start=?,heartbeat=?,owner=?,started_pid=?,owner_key=?
                 WHERE id=?""",
            run["start"] if run["context"].get("pending_check") else tx.at,
            tx.at,
            pid,
            born,
            owner_key,
            run_id,
        )
        tx.event(
            "verification.resumed" if run["context"].get("pending_check") else "run.started",
            run["project"],
            card=run["card"],
            run=run_id,
            worker=run["worker"],
            session=run["session"],
        )
        return tx.run(run_id)


def defer_check(store, run, raw, metrics, original=None, *, lost=False, reason=""):
    """Release the Worker slot, keeping a redacted answer until its evidence is available."""
    with store.transaction("supervisor") as tx:
        current = tx.run(run["id"])
        if current["handled"] or current["cancel"] or current["state"] not in {"running", "reserved"}:
            return False
        if any(run[k] != current[k] for k in ("state", "owner", "request")):
            return False
        if lost and (
            current["heartbeat"] != run["heartbeat"]
            or tx.one("SELECT 1 FROM completions WHERE request=?", current["request"])
        ):
            return False
        if current["card"] and tx.card(current["card"])["hold"]:
            return False
        prior = current["context"].get("pending_check", {})
        attempt = prior.get("attempt", 0) + 1
        metrics.setdefault("worker_finished", tx.at)
        after = tx.at + min(60 * 2 ** min(5, attempt - 1), 900)
        current["context"]["pending_check"] = dict(
            raw=raw,
            metrics=metrics,
            original=original,
            attempt=attempt,
            after=after,
        )
        tx.execute(
            """UPDATE runs SET state='verifying',context=?,heartbeat=?,metrics=?,
                    owner=NULL,started_pid=NULL,owner_key=NULL WHERE id=?""",
            encode(current["context"]),
            tx.at,
            encode(metrics),
            run["id"],
        )
        tx.event(
            "verification.pending",
            run["project"],
            card=run["card"],
            run=run["id"],
            worker=run["worker"],
            attempt=attempt,
            after=after,
            reason=reason,
        )
        return True


def retry_lost_check(store, run):
    """A supervisor may die while retrying. Keep the saved reply in that case too."""
    saved = run["context"].get("pending_check")
    return bool(
        saved
        and defer_check(
            store,
            run,
            saved["raw"],
            saved["metrics"],
            saved.get("original"),
            lost=True,
            reason="The verification process stopped.",
        )
    )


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


def cancel(tx, run, reason):
    """Check for a terminal result and record cancellation in the same write transaction."""
    if tx.one("SELECT 1 FROM completions WHERE request=?", run["request"]):
        raise Error("The result is already saved. Wait for the scheduler to collect it.")
    tx.execute("UPDATE runs SET cancel=? WHERE id=?", reason, run["id"])


def cancel_local(tx, run):
    """Cancel only this standalone invocation, once, before its reply is collected."""
    cursor = tx.execute(
        """UPDATE runs SET cancel='terminate'
           WHERE id=? AND project='' AND kind='worker' AND handled=0 AND cancel=''""",
        run["id"],
    )
    if cursor.rowcount:
        tx.event("run.cancel_requested", "", run=run["id"], worker=run["worker"])


def heartbeat(store, run, *, check_wait=None):
    with store.transaction("supervisor", check_wait=check_wait) as tx:
        status = tx.run(run)
        if status["handled"] or status["cancel"]:
            return False
        tx.execute("UPDATE runs SET heartbeat=? WHERE id=?", tx.at, run)
    return True
