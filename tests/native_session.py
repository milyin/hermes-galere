"""Drive the installed Hermes command and Worker TUI against the local Responses fixture."""

import json
import os
import shlex
import time

import pexpect


def interactive_reply(request):
    """Check access from inside the resumed Worker shell, without printing a credential."""
    if "Check the direct session" not in str(request["input"]):
        return "Developer session"  # Codex may also ask for a title.
    if any(item.get("call_id") == "ct_terminal" for item in request["input"]):
        return "DIRECTREPLY"
    probe = (
        'test -d demo--project/.git && test "$GH_TOKEN" = fixture-grant && '
        'test -z "$GALERE_GITHUB_KEYS" && printf WORKERACCESS'
    )
    copilot = any(tool.get("name") == "bash" for tool in request.get("tools", []))
    if copilot:
        probe = (
            'test -d demo--project/.git && test -z "$GH_TOKEN$GALERE_GITHUB_KEYS" && '
            "printf 'protocol=https\\nhost=github.com\\n\\n' | gh auth git-credential get | "
            "grep -qx 'password=fixture-grant' && printf WORKERACCESS"
        )
    return dict(
        type="function_call",
        id="fc_terminal",
        name="bash" if copilot else "exec_command",
        status="completed",
        call_id="ct_terminal",
        arguments=json.dumps(
            dict(command=probe, description="Check the Worker environment")
            if copilot
            else dict(cmd=probe, login=False)
        ),
    )


def wait_for(child, text):
    # A pseudo-terminal has no emulator to answer cursor, colour or keyboard probes.
    replies = {
        b"\x1b[6n": b"\x1b[1;1R",
        b"\x1b]10;?": b"\x1b]10;rgb:ffff/ffff/ffff\x1b\\",
        b"\x1b]11;?": b"\x1b]11;rgb:0000/0000/0000\x1b\\",
        b"\x1b[?u": b"\x1b[?0u",
    }
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        index = child.expect_exact([*replies, text, pexpect.EOF, pexpect.TIMEOUT], timeout=2)
        if index < len(replies):
            child.send(list(replies.values())[index])
        elif index == len(replies):
            return
        elif index == len(replies) + 1:
            break
    raise AssertionError(f"The CLI did not display {text!r}. Last screen {child.before[-400:]!r}")


def check_session(native, app, card, thread, calls):
    def details():
        return app.read("detail", {"card": card})

    before = details()
    saved = before["sessions"][0]
    argv = shlex.split(saved["command"])
    assert argv == ["hermes", "galere-session", "Developer", card, "--take"]
    name = argv[1:3] + [card[:7]]
    assert "reproduced the problem" in native.command(*name)
    assert not details()["card"]["hold"]
    count = len(calls)
    with pexpect.spawn(
        native.hermes,
        [*name, "--take"],
        env={**os.environ, "TERM": "xterm-256color"},
        cwd=str(native.root),
        dimensions=(50, 180),
        timeout=30,
    ) as child:
        wait_for(child, b"card held until")
        # The CLI can render spaces using cursor positioning. Check full messages below.
        wait_for(child, b"reproduced")
        held = details()
        assert held["terminal"] == "Developer" and held["card"]["hold"] == "controlled"
        assert not held["card"]["run"] and len(calls) == count
        child.send(b"Check the direct session")
        time.sleep(0.35)
        child.send(b"\r")
        wait_for(child, b"DIRECTREPLY")
        inputs = [request["input"] for request in calls[count:]]
        assert any(
            all(
                text in str(messages)
                for text in ("Explain your result", "reproduced the problem", "Check the direct session")
            )
            for messages in inputs
        )
        assert any(
            item.get("call_id") == "ct_terminal" and "WORKERACCESS" in item.get("output", "")
            for messages in inputs
            for item in messages
        )
        child.send(b"\x03")
        time.sleep(0.3)
        child.send(b"\x03")
        wait_for(child, b"--release")
        child.expect(pexpect.EOF)
        child.close()
        assert child.exitstatus == 0
    after = details()
    assert after["terminal"] is None and after["card"]["hold"] == "controlled"
    assert after["sessions"][0]["thread"] == thread and after["runs"] == before["runs"]
    assert "Returned card" in native.command(*name, "--release")
    assert not details()["card"]["hold"] and details()["card"]["phase"] == before["card"]["phase"]
    print(
        "PASS installed galere-session reused the Developer conversation in",
        saved["harness"],
        "and held until release",
    )
