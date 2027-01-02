"""Short Hermes cron pulse and one restart-independent supervisor per invocation."""

from __future__ import annotations

import json
import os
import re
import select
import selectors
import shutil
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, nullcontext
from pathlib import Path
from threading import Event

import psutil

from . import (
    VERSION,
    activation,
    channel,
    codex,
    copilot,
    diagnostics,
    harness,
    host,
    logs,
    ollama,
    permission_notices,
    profiles,
    prompts,
    protocol,
    reassessment,
    reports,
    roadmap,
    runs,
    staff,
    staff_models,
    steps,
    usage,
    workspace,
)
from .config import settings
from .github import (
    Apps,
    GitHub,
    GitHubResponseError,
    Unavailable,
    canonical,
    cli_environment,
    manager_commands,
    reference,
)
from .manager import InvalidAgreement, Manager
from .projects import Projects
from .prompt_templates import diagnostic
from .quota import latest as latest_quota
from .scheduler import Scheduler, complete
from .store import Error


def worker_turn(store, run, checkout, log, check, duration, on_abort):
    name = run["config"]["harness"]
    adapter = {"codex": codex, "copilot": copilot, "ollama": ollama}.get(name)
    if not adapter:
        raise Error("Unsupported Worker CLI. Check Workflow → Team.")
    log.write("progress", f"Opening the {harness.NAMES[name]} session")
    attempt = {}
    try:
        options = {"supervisor_abort": on_abort} if adapter is ollama else {}
        return adapter.execute(store, run, checkout, log, check, duration, attempt, **options)
    finally:
        # A failed adapter cannot return its observations. Fold each attempt in
        # here, before validation or another turn can fail.
        usage.merge(run["metrics"], attempt)


def owner_key(pid):
    """Linux adjusts the wall-clock boot time even during a live turn.

    Pair the kernel's immutable process start ticks with this boot's UUID.
    Names in /proc/PID/stat can contain spaces and closing parentheses.
    """
    if not sys.platform.startswith("linux"):
        return None
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    fields = Path(f"/proc/{pid}/stat").read_bytes().rsplit(b")", 1)[1].split()
    return f"{boot}/{int(fields[19])}"


class Processes:
    def __init__(self, store):
        self.store = store

    def start(self, run):
        env = host.environment(host.home(self.store))
        argv = ["hermes", "-p", "default", host.PULSE, "--run", run["id"]]
        if sys.platform.startswith("linux") and shutil.which("systemd-run"):
            # A user scope prevents systemd's mixed kill mode from taking an
            # active turn down with its gateway. Foreground and launchd use a
            # fresh session. Do not silently downgrade a systemd service.
            if env.get("XDG_RUNTIME_DIR") and (
                os.path.exists(env["XDG_RUNTIME_DIR"] + "/bus") or env.get("DBUS_SESSION_BUS_ADDRESS")
            ):
                argv = [
                    "systemd-run",
                    "--user",
                    "--quiet",
                    "--scope",
                    "--collect",
                    "--unit=galere-" + run["id"],
                    "--",
                    *argv,
                ]
        subprocess.Popen(
            argv,
            cwd=self.store.root,
            env=env,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def owner(self, run):
        if not run["owner"]:
            return None
        try:
            proc = psutil.Process(run["owner"])
            if run.get("owner_key"):
                if owner_key(proc.pid) != run["owner_key"]:
                    return None
            elif proc.create_time() != run["started_pid"]:
                return None
            if proc.status() == psutil.STATUS_ZOMBIE:
                return None
            return proc
        except (psutil.NoSuchProcess, FileNotFoundError, ProcessLookupError):
            return None

    def observe(self, run):
        if run["state"] == "reserved":
            if run["cancel"] or self.store.now() - (run.get("heartbeat") or run["start"]) > 120:
                return "lost"
            return "starting"
        try:
            if not self.owner(run):
                if run.get("kind") == "worker" and run.get("project") == "":
                    # A different PID namespace may hide a healthy foreground CLI.
                    try:
                        with host.local_worker_lock(self.store, wait=False):
                            return "lost"
                    except BlockingIOError:
                        return "active"
                return "lost"
        except (psutil.AccessDenied, OSError):
            return "uncertain"
        if self.store.now() - run["heartbeat"] > 300:
            return "uncertain"
        return "active"

    def stop(self, run):
        try:
            owner = self.owner(run)
            if owner:
                children = owner.children(recursive=True)
                owner.terminate()
                for proc in reversed(children):
                    try:
                        proc.terminate()
                    except psutil.NoSuchProcess:
                        pass
                _, survivors = psutil.wait_procs([owner, *children], timeout=4)
                for proc in survivors:
                    try:
                        proc.kill()
                    except psutil.NoSuchProcess:
                        pass
                psutil.wait_procs(survivors, timeout=1)
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            return


def engine(store):
    return Scheduler(
        store, Processes(store), memory=Projects(store).remember, permission_build=activation.LOADED_BUILD
    )


def _staff_output(child, payload, store, run, log, check):
    """Stream tool names as they happen, without saving tool arguments or prompts."""
    final = None
    tail = bytearray()
    pending = bytearray()
    payload = memoryview(payload)
    with selectors.DefaultSelector() as selector:
        selector.register(child.stdin, selectors.EVENT_WRITE)
        selector.register(child.stdout, selectors.EVENT_READ)
        selector.register(child.stderr, selectors.EVENT_READ)
        while selector.get_map():
            check()
            for key, _ in selector.select(timeout=1):
                pipe = key.fileobj
                if pipe is child.stdin:
                    try:
                        payload = payload[os.write(key.fd, payload[: select.PIPE_BUF]) :]
                    except BrokenPipeError:
                        payload = b""
                    if not payload:
                        selector.unregister(pipe)
                        pipe.close()
                    continue
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    selector.unregister(pipe)
                    pipe.close()
                if pipe is child.stderr:
                    tail.extend(chunk)
                    del tail[:-2000]
                    continue
                pending.extend(chunk or b"\n")
                if len(pending) > 32000000:
                    raise Error("Oversized Hermes response")
                while b"\n" in pending:
                    line, _, pending = pending.partition(b"\n")
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(item, dict):
                        continue
                    if item.get("type") == "system":
                        runs.identify(
                            store, run, staff_models.identifier(item.get("model")) or run["config"]["model"]
                        )
                    elif item.get("type") == "tool_use":
                        name, arguments = item.get("name"), item.get("input")
                        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", name):
                            name = "tool"
                        if name == "galere_staff" and isinstance(arguments, dict):
                            action = arguments.get("action")
                            allowed = staff.COMMANDS.get(run["worker"], {})
                            if isinstance(action, str) and (action in staff.COMMON or action in allowed):
                                name += " " + action
                        log.write("tool", name)
                    elif item.get("type") == "result":
                        final = item
                        # Hermes emits one aggregate result. Save it before waiting
                        # for exit, which can still fail or be interrupted.
                        tokens = item.get("tokens")
                        if isinstance(tokens, dict):
                            run["metrics"].update(
                                usage.report(
                                    total=tokens.get("total"),
                                    input=tokens.get("input"),
                                    output=tokens.get("output"),
                                    ambiguous_zero=True,
                                )
                            )
    while child.poll() is None:
        check()
        try:
            child.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
    return final, tail


def _staff(store, run, log, check, *, github_commands=None):
    cfg = run["config"]
    with store.transaction(read=True) as tx:
        profile = tx.one(
            "SELECT * FROM profiles WHERE project=? AND role=? AND managed=1",
            run["project"],
            run["worker"],
        )
    if not profile:
        raise Error("Create project profiles in Workflow → Team and shared profiles in Settings → Services.")
    profiles.before_turn(store, profile, run, log)
    env = host.environment(host.home(store))
    env["GALERE_STAFF_RUN"] = run["id"]
    toolsets = "galere,terminal" if "merge" in run["context"] else "galere,memory,terminal"
    argv = [
        "hermes",
        "-p",
        profile["name"],
        "chat",
        "--query-file",
        "-",
        "--oneshot",
        "--format",
        "stream-json",
        "--toolsets",
        toolsets,
        "--reasoning",
        cfg["effort"],
    ]
    if cfg["model"]:
        argv += ["--model", cfg["model"]]
    if cfg["provider"]:
        argv += ["--provider", cfg["provider"]]
    # Record inherited IDs for the run log without turning them into CLI
    # overrides. Hermes reports its actual model in the stream's init event.
    if not cfg["provider"] or not cfg["model"]:
        current = staff_models.read_selection(host.home(store) / "profiles" / profile["name"])
        if current:
            for field in ("provider", "model"):
                cfg[field] = cfg[field] or current[field]
    work = store.root / "staff" / profile["name"]
    work.mkdir(parents=True, mode=0o700, exist_ok=True)
    child = subprocess.Popen(
        argv, env=env, cwd=work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    log.write("progress", "Opening the Hermes profile")
    prompt = prompts.staff(run, github_commands=github_commands)
    if "merge" not in run["context"]:
        log.prompt(prompt)
    try:
        final, err = _staff_output(child, prompt.encode(), store, run, log, check)
    finally:
        run["metrics"].setdefault("token_status", "missing")
        if child.poll() is None:
            harness.shutdown(child)
    if child.returncode or not final or final["exit_code"]:
        log.write("error", (final or {}).get("error") or err.decode(errors="replace")[-2000:])
        raise Error("Hermes Staff turn failed. Check this profile's model and credentials.")
    if "merge" in run["context"]:
        log.write("progress", "Proposal received. Review it in the YAML editor.")
    else:
        log.write("assistant", final["text"])
    return final["text"]


def _updates(manager, run, result):
    """Check optional per-source publications separately from the scheduler signal."""
    checked, plans = {}, {}
    for i, update in enumerate(result.get("updates", [])):
        try:
            source = canonical(manager.cfg, update["source"], "issues")
        except Error as exc:
            raise protocol.InvalidReply(f"/updates/{i}/source", str(exc), "evidence", code="update") from exc
        if source in checked:
            raise protocol.InvalidReply(f"/updates/{i}/source", "Duplicate objective.", code="objective")
        issue = manager.gh.issue(source)
        note = next((c for c in issue["comments_log"] if c["html_url"] == update["plan"]), None)
        if not note or not (note.get("body") or "").startswith(roadmap.marker(manager.cfg["label"]) + "\n"):
            raise protocol.InvalidReply(
                f"/updates/{i}/plan", "Signed plan missing from the objective.", "evidence", code="update"
            )
        try:
            reports._attribution(run, reference(manager.cfg, source, "issues")[0]["name"], note)
            plan = roadmap.parse(manager.cfg, source, issue, note)
        except Error as exc:
            raise protocol.InvalidReply(f"/updates/{i}/plan", str(exc), "evidence", code="update") from exc
        roadmap.outcomes(manager, plan)
        checked[source] = note["html_url"]
        plans[source] = plan
    return {"updates": checked, "published_lists": plans}


def _review_receipt(run, result, reviews):
    heads = {url: note["head"] for url, note in reviews.items()}
    receipt = {"reviewed_pulls": list(reviews), "reviewed_heads": heads, "review_evidence": reviews}
    if run["context"].get("scope_review"):
        receipt["renewed_scope"] = True
    conflict = run["context"].get("conflict")
    if not conflict:
        return receipt
    # A later workspace check may return this exact review for correction.
    receipt["conflict_retry"] = dict(
        run=conflict["run"],
        heads=conflict["heads"],
        pipeline=run["config"]["pipeline"],
        step=run["config"]["step"],
    )
    if not result.get("keep_approval") or conflict["heads"] != heads:
        return receipt
    previous = conflict["evidence"]
    pulls = {}
    for url, old in previous["pulls"].items():
        fresh = reviews[url]
        resolution = {key: fresh[key] for key in ("head", "review", "review_digest")}
        if (
            not fresh["published"]
            or not fresh["task_revision"]
            or fresh["task_revision"] != previous.get("task_revision")
            or old.get("author") != fresh["author"]
            or old.get("description") != fresh["description"]
            or not fresh["pushed_at"]
        ):
            return receipt
        if url != conflict["url"]:
            if old.get("pushed_at") != fresh["pushed_at"] or old["head"] != fresh["head"]:
                return receipt
        else:
            # Keep consent tied to the original push. Bind queue checks to the correction.
            if "approved_head" not in old and "pushed_at" in old:
                resolution["approved_pushed_at"] = old["pushed_at"]
            resolution["pushed_at"] = fresh["pushed_at"]
        record = dict(old, approved_head=old.get("approved_head", old["head"]), **resolution)
        if "review" in old:
            prior = {key: old[key] for key in ("head", "review", "review_digest")}
            record["prior_reviews"] = [*old.get("prior_reviews", []), prior]
        pulls[url] = record
    receipt["retained"] = dict(previous, pulls=pulls, conflict_run=conflict["run"], conflict_review=run["id"])
    return receipt


def _publication(manager, run, result, raw, output, original, check):
    """Authenticate the publication and capture administrative facts for the card."""
    ctx = run["context"]
    if output in {"delivery", "report"}:
        if ctx.get("source"):
            reports.check_developer(manager.gh, run, raw)
            if output == "delivery":
                refs = result["links"]
                for name, link in refs.items():
                    if re.fullmatch(r"delivery(?:-\d+)?", name):
                        canonical(manager.cfg, link, "pull")
                return manager.check_delivery(run, refs, result.get("delivery_heads"))
    elif output == "review":
        if ctx.get("source"):
            reviews = manager.check_review(run, result.get("links", ctx["links"]), original=original)
            if reviews:
                return _review_receipt(run, result, reviews)
    elif output in {"proposal", "plan"}:
        return {"report_proof": reports.verify_reply(manager, run, raw, original=original, check=check)}
    elif steps.duty(output) == "assessment":
        return {"assessment": roadmap.assessment(manager, run, result, original)}
    elif steps.duty(output) == "findings":
        return {"review": roadmap.verify_reply(manager, run, raw)}
    else:
        raise Error("Unsupported publication.")
    return {}


def verify_worker(manager, run, raw, *, original=None, check=lambda: None):
    """A Worker owns its conclusions. A valid reply follows one configured edge."""
    result = protocol.decode(raw, run)
    output = steps.publication(run["config"], result["status"])
    if output:
        protocol.check_report_source(output, run["context"].get("source"))
        try:
            extra = _publication(manager, run, result, raw, output, original, check)
        except (Unavailable, harness.Interrupted, InvalidAgreement, roadmap.Reassess, protocol.InvalidReply):
            raise
        except Error as exc:
            if isinstance(exc, GitHubResponseError) and exc.status != 404:
                raise
            raise protocol.InvalidReply(
                steps.field_path(output), str(exc), "evidence", code="signed_" + steps.duty(output)
            ) from exc
        return {"published": output, **extra}
    if result.get("updates"):
        return _updates(manager, run, result)
    return {}


def verify_available(verify, check, log):
    """Keep the original reply and identity while the provider recovers."""
    delay = 1
    while True:
        try:
            check()
        except harness.Interrupted as stopped:
            raise Unavailable("Verification interrupted after the Worker replied.") from stopped
        try:
            return verify()
        except (Unavailable, GitHubResponseError) as exc:
            if isinstance(exc, GitHubResponseError) and exc.status not in {408, 429} and exc.status < 500:
                raise
            if delay > 4:
                raise Unavailable(str(exc)) from exc
            log.write("provider", f"{exc} Retry the same evidence in {delay}s.")
            for _ in range(delay):
                try:
                    check()
                except harness.Interrupted as stopped:
                    raise Unavailable("Verification interrupted during an outage.") from stopped
                time.sleep(1)
            delay = min(delay * 2, 30)


@contextmanager
def _guard_shell_groups(on_abort, interrupted):
    """Stop reparented writers even if a provider call outlasts the scheduler's SIGTERM grace."""
    finished = Event()

    def watch():
        while not finished.wait(0.1):
            if interrupted():
                on_abort.close()
                return

    # Only the watcher touches the cleanup stack during verification. Join it
    # before the supervisor can register more commands, defer or accept a reply.
    with ThreadPoolExecutor(max_workers=1) as executor:
        watcher = executor.submit(watch)
        try:
            yield
        finally:
            finished.set()
            watcher.result()

    # Even a successful response can arrive after the turn deadline. Save the
    # original reply for rechecking instead of running the shell again.
    if interrupted():
        raise Unavailable("Verification interrupted after the Worker replied.")


def supervise(store, run_id, *, apps=None, prepare=workspace.prepare):
    """Claim once before any external write. A saved completion outlives this process."""
    run = runs.claim(
        store, run_id, os.getpid(), psutil.Process().create_time(), owner_key=owner_key(os.getpid())
    )
    if not run:
        return
    local = run["kind"] == "worker" and not run["project"] and run["config"]["harness"] == "ollama"
    if not local:
        apps = apps or Apps()
    report_stage = run["config"].get("report_stage")
    pending = run["context"].get("pending_check", {})
    raw, metrics, error = pending.get("raw"), run["metrics"], ""
    original = pending.get("original")
    deferred = False
    completed = False
    checkout = None
    access = ExitStack()
    log = logs.Log(store, run)
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    previous = signal.signal(signal.SIGTERM, stop)
    access.callback(signal.signal, signal.SIGTERM, previous)
    on_abort = access.enter_context(ExitStack())
    try:
        with store.transaction(read=True) as tx:
            duration = settings(tx)["run_minutes"] * 60
            retries = settings(tx)["retries"]
        deadline = time.monotonic() + duration
        last_beat = 0

        def check_stop():
            stamp = time.monotonic()
            if stopped or stamp > deadline:
                raise harness.Interrupted("Turn interrupted or timed out")
            return stamp

        shell = run["config"].get("ollama_shell")

        def check():
            nonlocal last_beat
            stamp = check_stop()
            if stamp >= last_beat + 2:
                if not runs.heartbeat(store, run_id, check_wait=check_stop if shell else None):
                    raise harness.Interrupted("Cancelled by operator or Technician")
                last_beat = stamp

        check()
        log.write("progress", f"Starting {run['worker']} · Galère {VERSION}")
        grants = {}
        if (run["kind"] == "worker" and not local) or run["worker"] == "GitHubManager":
            log.write("progress", "Requesting GitHub repository access")
            grants = apps.grants(run["context"]["project"], run["worker"])
            log = logs.Log(store, run, grants.values())
            auth = access.enter_context(cli_environment(grants, run["config"]["identity"]))
        if run["kind"] == "merge":
            from . import integration

            cfg = run["context"]["project"]
            grants = apps.grants(cfg, "MergeQueue")
            log = logs.Log(store, run, grants.values())
            manager = Manager(store, run["project"], GitHub(cfg, grants, apps.client), cfg, apps=apps)
            raw = ""
            metrics = integration.execute(manager, run, check, log, prepare)
        elif run["worker"] == "GitHubManager":
            gh = GitHub(run["context"]["project"], grants, apps.client)
            manager = Manager(store, run["project"], gh, run["context"]["project"], apps=apps)
            if "forum" not in run["context"]:
                manager.reconcile(check)
                check()
            with channel.serve(store, run, manager):
                raw = _staff(store, run, log, check, github_commands=manager_commands(*auth))
        elif run["kind"] == "staff":
            raw = _staff(store, run, log, check)
        elif pending:
            log.write("progress", "Rechecking the saved reply without starting another Worker turn")
        elif local:
            checkout = (None, {}, [])
            raw = worker_turn(store, run, checkout, log, check, duration, on_abort)
        else:
            log.write("progress", "Preparing local checkouts")
            checkout = prepare(store, run, auth)
            check()
            if (
                run["context"].get("source")
                and run["purpose"] != "dialogue"
                and steps.has(run["config"], "delivery", "review")
            ):
                cfg = run["context"]["project"]

                # A dedicated Reviewer only needs read access to pull requests.
                # Keep the Manager's write grant inside the supervisor.
                def draft_writer():
                    return GitHub(cfg, apps.grants(cfg, "GitHubManager"), apps.client)

                manager = Manager(store, run["project"], GitHub(cfg, grants, apps.client), cfg)
                manager.before_delivery(run, check, writer=draft_writer)
                check()
                if steps.has(run["config"], "review"):
                    original = manager.before_review(run)
                    check()
            if report_stage:
                log.write(
                    "progress",
                    "Checking the signed report"
                    + (" and current operator decision" if report_stage == "apply" else ""),
                )
                cfg = run["context"]["project"]
                manager = Manager(store, run["project"], GitHub(cfg, grants, apps.client), cfg)
                original = reports.before_turn(manager, run)
                check()
            if "assessment" in run["context"]:
                log.write(
                    "progress", "Recording the objective and integrated revisions for independent review"
                )
                cfg = run["context"]["project"]
                manager = Manager(store, run["project"], GitHub(cfg, grants, apps.client), cfg)
                original = roadmap.before_assessment(manager, run)
                check()
            raw = worker_turn(store, run, checkout, log, check, duration, on_abort)
        raw = logs.redact(raw, grants.values())
        if local:
            check()
            verify_worker(None, run, raw)
        elif run["kind"] == "worker" and run["purpose"] != "dialogue":
            cfg = run["context"].get("project")
            manager = (
                Manager(store, run["project"], GitHub(cfg, grants, apps.client), cfg)
                if run["context"].get("source") or "planning" in run["context"]
                else None
            )
            log.write("progress", "Validating the reply and its publications")
            while True:
                try:
                    guard = nullcontext()
                    if manager and shell and not pending:
                        guard = _guard_shell_groups(on_abort, lambda: stopped or time.monotonic() > deadline)
                    with guard:
                        verified = verify_available(
                            lambda: verify_worker(manager, run, raw, original=original, check=check),
                            check,
                            log,
                        )
                    metrics.update(verified)
                    break
                except (roadmap.Reassess, InvalidAgreement, harness.Interrupted, Unavailable):
                    raise
                except Error as exc:
                    fault = protocol.failure_facts(exc)
                    fault["attempt"] = run["config"].get("attempt", 1)
                    if run["card"] or run["config"].get("attempt", 1) > retries:
                        metrics["validation"] = fault
                        raise
                    from .scheduler import failure

                    with store.transaction("supervisor") as tx:
                        failure(tx, store, run, {"raw": raw, "metrics": {}}, fault, str(exc))
                    run["context"]["feedback"] = {"fault": fault}
                    run["config"]["attempt"] = run["config"].get("attempt", 1) + 1
                    run["purpose"] = "resend"
                    if checkout is None:
                        checkout = prepare(store, run, auth)
                    raw = worker_turn(store, run, checkout, log, check, duration, on_abort)
                    raw = logs.redact(raw, grants.values())
        if shell:
            check()
        log.write(
            "progress",
            "Merge check complete." if run["kind"] == "merge" else "Reply received for scheduler processing.",
        )
        if shell:
            # A Technician can cancel between heartbeats. Only release the groups
            # if the completion commits in the same transaction that checked cancel.
            completed = complete(
                store,
                run["request"],
                raw,
                metrics=metrics,
                unless_cancelled=True,
                check_wait=check_stop,
                shell_groups=run.get("shell_groups"),
            )
            if completed:
                on_abort.pop_all()
    except KeyboardInterrupt:
        error = "Interrupted by operator"
        if local:
            with store.transaction("operator") as tx:
                runs.cancel_local(tx, run)
        raise
    except codex.Rejected as exc:
        error = str(exc)
        metrics["provider_rejection"] = exc.code
        if (
            run["card"]
            and run["purpose"] != "dialogue"
            and run["context"].get("source")
            and steps.has(run["config"], "delivery")
        ):
            cfg = run["context"]["project"]
            try:
                manager = Manager(store, run["project"], GitHub(cfg, grants, apps.client), cfg)
                metrics["changed_heads"] = manager.changed_heads(run, check)
            except Exception:
                # Even a failed diagnostic must leave the rejection terminal.
                log.write("provider", "Could not compare the current PRs with the last Developer handoff.")
    except roadmap.Reassess as exc:
        metrics["reassess"] = True
        error = diagnostic(exc) or "The assessment is no longer current."
    except InvalidAgreement as exc:
        metrics["approval_invalidated"] = True
        error = diagnostic(exc) or "The recorded approval is no longer valid."
    except (Unavailable, GitHubResponseError) as exc:
        error = logs.redact(str(exc))
        if (
            (isinstance(exc, Unavailable) or exc.status in {408, 429} or exc.status >= 500)
            and raw is not None
            and run["kind"] == "worker"
            and run["purpose"] != "dialogue"
        ):
            # Deferral releases the slot immediately, before the finally block.
            on_abort.close()
            deferred = runs.defer_check(store, run, raw, metrics, original, reason=error)
    except Error as exc:
        error = logs.redact(str(exc))
    except Exception as exc:
        error = f"Invocation failed ({type(exc).__name__}). Check the harness and local checkouts."
    finally:
        access.close()
        if deferred:
            log.write(
                "provider",
                error + " Saved the reply for another verification pass. No Worker slot is occupied.",
            )
        elif error:
            log.write("error", error)
        if not deferred and not completed:
            # On cancellation, cleanup ran outside the write transaction and
            # the scheduler can now safely collect the result and free the slot.
            complete(store, run["request"], raw, error=error, metrics=metrics)
    if local and not error:
        return raw


def _scheduled_staff_routes(tx):
    # A project may use Copilot or Ollama for every Worker and still schedule
    # intake through a Codex profile. Disabled project jobs also support Run now.
    limits = settings(tx)
    if limits["technician"]["enabled"]:
        yield staff_models.quota_route(tx, "", "Technician", limits["staff"]["Technician"]["provider"])
    managers = tx.all("""
        SELECT id, json_extract(config,'$.staff.GitHubManager.provider') AS provider
        FROM projects WHERE removed IS NULL AND EXISTS (
            SELECT 1 FROM json_each(config,'$.schedules') j
            WHERE json_extract(j.value,'$.agent')='GitHubManager'
        )""")
    for row in managers:
        yield staff_models.quota_route(tx, row["id"], "GitHubManager", row["provider"])


def _codex_quota(store):
    # All Codex Workers share the gateway account. Never hold a transaction during CLI I/O.
    with store.transaction(read=True) as tx:
        configured = tx.one("""
            SELECT 1 FROM projects p, json_each(p.config, '$.workers') w
            WHERE p.removed IS NULL AND json_extract(w.value, '$.harness')='codex'
            UNION ALL
            SELECT 1 FROM workflows f JOIN projects p ON p.id=f.project, json_each(f.payload, '$.workers') w
            WHERE p.removed IS NULL AND json_extract(w.value, '$.harness')='codex' LIMIT 1
        """)
        routes = [] if configured else list(_scheduled_staff_routes(tx))
    if not configured and not any(map(staff_models.uses_codex, routes)):
        return None
    return codex.quota(store)


def _sample(scheduler):
    with scheduler.store.transaction(read=True) as tx:
        previous = latest_quota(tx)
        limits = settings(tx)
    started = scheduler.store.now()
    if previous and previous.started is not None and started < previous.schedule(limits)["next_check_at"]:
        # Keep the host timeline and non-Codex work on the normal pulse.
        scheduler.sample()
        return None
    diagnostics.step("Check Codex quota")
    report = _codex_quota(scheduler.store)
    scheduler.sample(quotas={"codex": report.windows} if report else {}, quota_started_at=started)
    return report


def pulse(store):
    if host.paused(store):
        return
    try:
        with host.lock(store.root / "pulse.lock", wait=False):
            with store.transaction() as tx:
                if not tx.option("cron", {}).get("enabled"):
                    return
                pace_codex = settings(tx)["codex_allowance_percent"]
                checked_at = tx.at
                tx.set_option("pulse", checked_at)
            with diagnostics.operation(store, "pulse", {}):
                scheduler = engine(store)
                diagnostics.step("Collect replies and clean released scratch directories")
                scheduler.reconcile()
                workspace.clean(store)
                scheduler.relieve_disk_pressure()
                diagnostics.step("Check local repairs against the installed Galère revision")
                if reassessment.observe(store) is False:
                    diagnostics.step("Installation in progress. Resume dispatch on the next check")
                    return
                profiles.refresh_idle(store)
                worker_quota = None
                if pace_codex:
                    diagnostics.step("Record machine readings before admission")
                    worker_quota = _sample(scheduler)
                diagnostics.step("Check machine limits, schedules and health")
                permission_notices.check(store, Apps(), activation.LOADED_BUILD)
                scheduler.start_work(checked_at=checked_at, worker_quota=worker_quota)
                if not pace_codex:
                    # Avoid delaying starts for optional network telemetry.
                    diagnostics.step("Record machine readings")
                    _sample(scheduler)
                logs.prune(store)
            with store.transaction(read=True) as tx:
                candidates = tx.all(
                    """SELECT id,config FROM projects WHERE removed IS NULL AND json_extract(config,'$.version')=3
                    AND (last_sync IS NULL OR last_sync<?) ORDER BY last_sync""",
                    tx.at - 600,
                )
            for project in candidates:
                if project["config"].get("backup"):
                    from .service import Service

                    with diagnostics.operation(store, "sync", {"project": project["id"]}) as op:
                        op.outcome(Service(store).sync(project["id"]))
                    break
    except BlockingIOError:
        # Another pulse owns this minute. Do not queue a second one.
        return
