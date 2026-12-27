"""Observe slow operations while they are running, including after a page reload."""

import json
import subprocess
import sys

from galere import api, diagnostics, host, logs, runtime, views
from galere.store import Error, Store

from .fake import Lab


def test_slow_action_visible_and_bounded(tmp_path, monkeypatch):
    store = Store(tmp_path / "store")
    monkeypatch.setattr(host, "installation", lambda: (store, None))
    get = lambda: api.view({"action": "diagnostics"})["value"]  # noqa: E731

    def slow(*args):
        (active,) = get()
        assert active["action"] == "profile" and active["state"] == "running"
        assert active["role"] == "Technician" and active["steps"][0]["name"].startswith("Prepare")
        raise Error("private diagnostic")

    monkeypatch.setattr(host, "provision", slow)
    trace = "ba0123456789abcdef01"
    result = api.action(
        {
            "build": api.LOADED_BUILD,
            "action": "profile",
            "trace": trace,
            "data": {"role": "Technician", "text": "private prompt"},
        }
    )
    assert not result["ok"]
    (row,) = get()
    assert row["state"] == "failed" and row["finish"] >= row["start"]
    assert row["error"] == "Error" and row["trace"] == trace
    assert "private" not in json.dumps(row)
    for i in range(12):
        with diagnostics.operation(store, "pulse", {}):
            diagnostics.step("Collect replies")
    assert len(get()) == 9
    for i in range(110):
        with diagnostics.operation(store, "verify", {}, trace="private input") as op:
            op.outcome([{"checks": {"label": {"status": "missing", "message": "private response"}}}])
    rows = get()
    assert rows[0]["state"] == "attention" and rows[0]["issues"] == ["label missing"]
    assert "private" not in json.dumps(rows)
    assert len(rows) == 108


def test_activity_links_the_exact_operation_until_the_log_expires(tmp_path):
    store = Store(tmp_path / "store")
    with diagnostics.operation(store, "pulse", {}) as pulse:
        with diagnostics.operation(store, "refresh_staff", {"role": "Technician"}) as child:
            with store.transaction() as tx:
                tx.event("profile.refreshed", role="Technician")
        with store.transaction() as tx:
            tx.event("schedule.skipped", reason="missed")
            tx.event("run.finished", run="has-session-log")
    with store.transaction() as tx:
        run, skipped, profile = views.activity(tx)
        assert not run["log_id"]
        assert skipped["log_id"] == pulse.item["id"] and skipped["log_action"] == "pulse"
        assert profile["log_id"] == child.item["id"] and profile["log_action"] == "refresh_staff"
        assert profile["details"] == {"role": "Technician"}
        tx.execute("DELETE FROM options WHERE name=?", child.key)
        assert not views.activity(tx)[-1]["log_id"]


def test_staff_reports_progress_before_result_even_with_full_pipes(tmp_path):
    lab = Lab(tmp_path)
    run = {"id": "test", "worker": "GitHubManager"}
    log = logs.Log(lab.store, run)
    signal = tmp_path / "seen"
    script = """
import json,sys,time,pathlib
sys.stderr.write('E' * 150000)
assert len(sys.stdin.buffer.read()) == 200000
print(json.dumps(dict(type="tool_use",name="galere_staff",input=dict(action="cards",body="private"))), flush=True)
print(json.dumps(dict(type="tool_use",name="galere_staff",input=dict(action="private"))), flush=True)
print(json.dumps(dict(type="tool_use",name="galere_staff",input=None)), flush=True)
until = time.monotonic()+7
while not pathlib.Path(sys.argv[1]).exists() and time.monotonic()<until:
    time.sleep(.025)
assert pathlib.Path(sys.argv[1]).exists()
sys.stdout.write(json.dumps(dict(type="result",text="ready",exit_code=0)))
"""

    def check():
        if log.path.exists():
            assert "private" not in log.path.read_text()
            assert "galere_staff cards" in log.path.read_text()
            signal.touch()

    with subprocess.Popen(
        [sys.executable, "-c", script, str(signal)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as child:
        final, stderr = runtime._staff_output(child, b"a" * 200000, lab.store, run, log, check)
    assert final["text"] == "ready" and child.returncode == 0
    assert "private" not in log.path.read_text()
    assert len(stderr) == 2000
