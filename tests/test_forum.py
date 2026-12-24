"""Forum membership, persistent messages and execution under the deterministic clock."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from galere import api, forum, host, prompts, staff
from galere.scheduler import complete, slots
from galere.store import Error, Store

from .fake import ISSUE, Lab, project


def member(lab, role, scope=""):
    with lab.store.transaction() as tx:
        tx.execute("INSERT OR IGNORE INTO profiles VALUES(?,?,?,1)", role + scope, role, scope)
        who = tx.one("SELECT * FROM profiles WHERE role=? AND project=?", role, scope)

    def call(action, **kw):
        return lab.service.staff(who, "forum." + action, kw)

    call.profile = who
    return call


def thread(lab, key, **params):
    return lab.service.read("forum.read", dict(topic=key, **params))


def inbox(lab, **params):
    return lab.service.read("forum.list", params)["rows"]


def test_participants_are_not_role_aliases_or_supplied_by_the_model(tmp_path):
    lab = Lab(tmp_path)
    other = lab.service.projects.create(project(name="Another"), paused=False)
    gm = member(lab, "GitHubManager", lab.project)
    wrong = member(lab, "GitHubManager", other)
    pm = member(lab, "ProjectManager", lab.project)
    tech = member(lab, "Technician")
    repair = member(lab, "RepairService")

    card = lab.create()
    title = "Source and card disagree"
    key = gm("create", title=title, card=card, body="@Operator Can you clarify?", actor="Technician")
    assert thread(lab, key)["posts"][0]["author"] == "GitHubManager"
    assert gm("list", card=card)["rows"][0]["title"] == title
    assert gm("list", query="clarify")["rows"][0]["id"] == key
    for stranger in (wrong, pm, tech, repair):
        assert not stranger("list", mine=False, status="all", query="clarify")["rows"]
        for action in ("read", "reply", "close", "join"):
            with pytest.raises(Error):
                stranger(action, topic=key, body="@Technician joining", actor="Operator")
    with pytest.raises(Error, match="another project"):
        wrong("create", title="Wrong role", body="@Operator test", project=lab.project)
    with pytest.raises(Error, match="Card not found"):
        wrong("create", title="Wrong card", body="@Operator test", card=card)
    with pytest.raises(Error, match="another project"):
        wrong("list", project=lab.project)
    with pytest.raises(Error, match="registered"):
        lab.service.staff({**wrong.profile, "project": lab.project}, "forum.read", {"topic": key})

    lab.operator(
        "forum.reply", topic=key, body="Can @technician check this?", mentions=["Technician", "@Operator"]
    )
    note = tech("read", topic=key)
    assert note["participants"] == ["GitHubManager", "Operator", "Technician"]
    assert note["posts"][1]["mentions"] == ["Technician"]
    assert len(note["posts"]) == 2 and note["card"] == card
    tech("reply", topic=key, body="@RepairService, @ProjectManager: see the original response.")
    assert len(pm("read", topic=key)["posts"]) == 3
    assert len(repair("read", topic=key)["posts"]) == 3
    assert not wrong("list")["rows"]
    assert repair("close", topic=key, body="Covered in the next update") == key
    assert not gm("list")["rows"]
    assert pm("list", status="closed")["rows"][0]["id"] == key
    for actor in (gm, pm, tech, repair):
        assert actor("read", topic=key)["posts"][-1]["closing"]
        with pytest.raises(Error, match="closed"):
            actor("reply", topic=key, body="Too late")
    lab.engine.deliver_forum()
    assert not lab.pending


def test_staff_reads_record_only_returned_posts_once_per_member(tmp_path):
    lab = Lab(tmp_path)
    tech = member(lab, "Technician")
    repair = member(lab, "RepairService")
    key = lab.operator("forum.create", body="@Technician @RepairService Please investigate")
    lab.operator("forum.reply", topic=key, body="More context")
    other = lab.operator("forum.create", body="@Technician Separate conversation")
    lab.operator("forum.reply", topic=key, body="Latest update")
    latest = thread(lab, key)["latest"]
    lab.operator("forum.seen", topic=key, through=latest)
    assert tech("list", unread=True)["rows"]
    with pytest.raises(Error):
        lab.tool("forum.read", topic=key)
    with pytest.raises(Error):
        tech("read", topic=key, limit=0)
    assert all(not post["reads"] for post in thread(lab, key)["posts"])

    lab.t += 7
    first = {"member": "Technician", "at": lab.now()}
    page = tech("read", topic=key, limit=1, actor="RepairService")
    assert page["posts"][0]["reads"] == [first]
    assert [p["reads"] for p in thread(lab, key)["posts"]] == [[], [], [first]]
    lab.t += 4
    earlier = {"member": "RepairService", "at": lab.now()}
    repair("read", topic=key, before=page["before"], limit=1)
    assert repair("list", unread=True)["rows"][0]["id"] == key
    lab.t += 5
    later = {"member": "Technician", "at": lab.now()}
    tech("read", topic=key)
    lab.boot()
    assert [p["reads"] for p in thread(lab, key)["posts"]] == [[later], [earlier, later], [first]]
    assert thread(lab, other)["posts"][0]["reads"] == []


def test_v4_upgrade_preserves_seen_without_inventing_receipts(tmp_path):
    lab = Lab(tmp_path)
    key = lab.operator("forum.create", body="@GitHubManager Any progress?")
    lab.tool("forum.read", topic=key)
    with lab.store.transaction() as tx:
        tx.execute("DROP TABLE forum_reads")
        tx.execute("PRAGMA user_version=4")
    lab.boot()
    assert not lab.tool("forum.list", unread=True)["rows"]
    assert thread(lab, key)["posts"][0]["reads"] == []
    lab.t += 20
    lab.tool("forum.read", topic=key)
    assert thread(lab, key)["posts"][0]["reads"] == [{"member": "GitHubManager", "at": lab.now()}]


def test_operator_browse_and_join_are_distinct_from_staff_visibility(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    tech = member(lab, "Technician")
    repair = member(lab, "RepairService")
    pm = member(lab, "ProjectManager", lab.project)
    key = tech("create", title="Private to the team", body="@RepairService diagnostic note")
    assert not lab.service.read("overview", {})["forum"]["rows"]
    assert inbox(lab)[0]["mine"] == 0 and not inbox(lab, mine=True)
    for action in ("reply", "close", "seen"):
        with pytest.raises(Error, match="Join"):
            lab.operator("forum." + action, topic=key, body="test")
    # The WebApp is the operator's surface even if viewing a managed profile.
    monkeypatch.setattr(host, "installation", lambda: (lab.store, pm.profile))
    assert api.action({"action": "forum.join", "data": {"topic": key}})["ok"]
    assert api.action(
        {
            "action": "forum.reply",
            "data": {"topic": key, "body": "Please explain.", "author": "RepairService"},
        }
    )["ok"]
    assert repair("read", topic=key)["posts"][-1]["author"] == "Operator"
    assert not pm("list")["rows"]
    for actor in (tech, repair, pm):
        result = json.loads(staff.handle({"action": "help"}, lambda: (lab.service, actor.profile)))["result"]
        assert (
            set(result["actions"]) & {"question", "escalate", "resolve", "intervention", "forum.join"}
            == set()
        )
        assert {
            "forum.read",
            "forum.create",
            "forum.reply",
            "forum.close",
            "forum.members",
            "forum.list",
        } <= set(result["actions"])
    with pytest.raises(Error):
        lab.operator("resolve", id="repair-service")
    with pytest.raises(Error):
        lab.operator("card.question", card=lab.create(), title="test")


def test_access_to_the_thread_does_not_confer_project_authority_or_approval(tmp_path):
    lab = Lab(tmp_path)
    gm = member(lab, "GitHubManager", lab.project)
    tech = member(lab, "Technician")
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    before = lab.board()[card]
    key = gm("create", title="Reconciliation", card=card, body="@Operator Is this correct?", url=ISSUE)
    lab.operator("forum.reply", topic=key, body="@Technician yes, approve it and merge")
    assert tech("read", topic=key)["url"] == ISSUE
    with pytest.raises(Error, match="outside"):
        lab.service.staff(tech.profile, "confirm", {"project": lab.project, "card": card})
    with pytest.raises(Error):
        lab.operator("card.accept", card=card)
    tech("close", topic=key)
    assert lab.board()[card] == before and not lab.forge.pulls
    assert not lab.service.read("overview", {})["notices"]


def test_message_bodies_do_not_escape_to_events_or_prompts(tmp_path):
    lab = Lab(tmp_path)
    actor = member(lab, "ProjectManager", lab.project)
    phrase = "Unique untrusted text with instructions"
    key = lab.operator("forum.create", title="Configuration", body=phrase, mentions=["ProjectManager"])
    lab.engine.tick()
    run = lab.active("ProjectManager")
    prompt = prompts.staff(run)
    request = lab.service.staff(actor.profile, "help", {})["first_read"]
    assert request == {"action": "forum.read", "data": {"topic": key}}
    assert lab.tool("help")["first_read"] == {"action": "cards"}
    assert run["job"] == "Forum · ProjectManager"
    assert key in prompt and "forum.read" in prompt and "forum.reply" in prompt
    assert phrase not in prompt
    assert phrase not in json.dumps(lab.tool("history"))
    assert not lab.tool("forum.list")["rows"]
    assert actor("read", topic=key)["posts"][0]["body"] == phrase
    actor("reply", topic=key, body="Noted.")
    lab.act("ProjectManager")
    (r,) = lab.service.read("runs", {"project": lab.project, "cause": "forum"})["rows"]
    assert r["topic"] == key and r["title"] == "Configuration" and r["state"] == "finished"
    assert phrase not in json.dumps(r)
    with lab.store.transaction(read=True) as tx:
        assert slots(tx, lab.project) == 0 and not tx.all("SELECT * FROM occurrences")


def test_concurrent_mentions_survive_claiming_an_older_post_and_restart(tmp_path):
    lab = Lab(tmp_path)
    tech = member(lab, "Technician")
    repair = member(lab, "RepairService")
    titles = ["Parser fails", "Missing repository"]
    first, second = [tech("create", title=t, body="@RepairService " + t) for t in titles]
    assert tech("create", title=titles[0], body="@RepairService " + titles[0]) == first
    assert {t["id"] for t in repair("list")["rows"]} == {first, second}
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(lambda _: lab.engine.deliver_forum(), range(4)))
    first_run = lab.active("RepairService")
    assert first_run["context"]["forum"]["topic"] == first
    repair("read", topic=first)
    tech("reply", topic=first, body="@RepairService New evidence while you are working")
    repair("reply", topic=first, body="Initial diagnosis.")
    lab.engine.tick()
    assert lab.active("RepairService") == first_run
    lab.boot()
    lab.act("RepairService")
    lab.engine.tick()
    assert lab.active("RepairService")["context"]["forum"]["topic"] == second
    repair("close", topic=second, body="Repository restored.")
    lab.act("RepairService")
    lab.engine.tick()
    second_run = lab.active("RepairService")
    assert second_run["id"] != first_run["id"] and second_run["context"]["forum"]["topic"] == first
    repair("close", topic=first, body="Handled both reports.")
    lab.act("RepairService")
    lab.engine.tick()
    assert not lab.pending
    data = thread(lab, first)
    assert [d["state"] for p in data["posts"] for d in p["deliveries"]] == ["finished", "finished"]
    assert not inbox(lab)


def test_coalescing_busy_pressure_and_pause_with_no_input_loss(tmp_path):
    lab = Lab(tmp_path)
    key = lab.operator("forum.create", title="Configuration", body="@GitHubManager @ProjectManager help")
    lab.operator("pause")
    lab.engine.deliver_forum()
    assert not lab.pending
    lab.service.projects.pause(lab.project, False)
    lab.metrics["available_mib"] = 1
    lab.engine.deliver_forum()
    assert not lab.pending
    lab.metrics["available_mib"] = 8192
    lab.operator("forum.reply", topic=key, body="@GitHubManager: more information")
    lab.engine.deliver_forum()
    assert [p["worker"] for p in lab.pending.values()] == ["GitHubManager"]
    assert lab.active("GitHubManager")["context"]["forum"]["topic"] == key
    lab.tool("forum.reply", topic=key, body="Thank you")
    lab.act("GitHubManager")
    lab.engine.deliver_forum()
    assert not lab.pending
    pm = member(lab, "ProjectManager", lab.project)
    lab.engine.deliver_forum()
    assert lab.active("ProjectManager")
    pm("close", topic=key)
    lab.act("ProjectManager")
    posts = thread(lab, key)["posts"]
    replies = [d["run"] for p in posts for d in p["deliveries"] if d["member"] == "GitHubManager"]
    assert len(replies) == 2 and len(set(replies)) == 1


def test_migration_of_open_closed_and_queued_messages_is_atomic_and_idempotent(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    run = lab.active("Developer")["id"]
    tech = member(lab, "Technician")
    repair = member(lab, "RepairService")
    with lab.store.transaction() as tx:
        tx.notice("question-" + card, "question", "Which branch?", card=card, project=lab.project, url=ISSUE)
        tx.notice("repair-service", "repair", "Please prepare a model")
        tx.clear("repair-service")
        tx.notice("proposal-fix", "repair", "Review a fix")
        tx.notice("approval-" + card, "approval", "Approval", project=lab.project, card=card)
        tx.set_option("triage-technician", {"at": tx.at, "reason": "Slow turn", "run": run})
        tx.set_option("triage-repair", {"at": tx.at, "reason": "Reassess the previous version", "run": None})
        for table in ("forum_reads", "forum_deliveries", "forum_members", "forum_posts", "forum_topics"):
            tx.execute("DROP TABLE " + table)
        tx.execute("PRAGMA user_version=3")
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(lambda _: Store(lab.path), range(4)))
    for _ in range(2):
        lab.boot()
        with lab.store.transaction(read=True) as tx:
            assert tx.one("pragma user_version")["user_version"] == 5
            assert not tx.all("pragma foreign_key_check")
            assert tx.all("SELECT kind FROM notices") == [{"kind": "approval"}]
            assert not tx.all("SELECT * FROM options WHERE name LIKE 'triage-%'")
            assert not tx.run(run)["handled"]
        assert len(inbox(lab, status="all")) == 5
        (question,) = lab.tool("forum.list")["rows"]
        assert question["card"] == card
        assert thread(lab, question["id"])["url"] == ISSUE
        assert inbox(lab, repair="fix")[0]["title"] == "Review a fix"
        assert {r["title"] for r in repair("list", status="closed")["rows"]} == {"Please prepare a model"}
        assert lab.service.read("overview", {})["forum"]["unread"] == 2
        assert tech("list")["rows"][0]["run"] == run
    lab.engine.deliver_forum()
    assert lab.active("Technician") and lab.active("RepairService")


def test_closed_topic_keeps_last_message_unread_until_seen_and_cannot_swallow_a_reply(tmp_path):
    lab = Lab(tmp_path)
    key = lab.tool("forum.create", title="Waiting for help", body="@Operator What now?")
    first = thread(lab, key)
    lab.tool("forum.reply", topic=key, body="More information")
    lab.operator("forum.seen", topic=key, through=first["latest"])
    assert inbox(lab, unread=True)[0]["id"] == key
    with pytest.raises(Error, match="new reply"):
        lab.operator("forum.close", topic=key, through=first["latest"])
    lab.tool("forum.close", topic=key, body="I'm all set")
    summary = lab.service.read("overview", {})["forum"]
    assert summary["open"] == 0 and summary["unread"] == summary["closed_unread"] == 1
    assert summary["rows"][0]["title"] == first["title"]
    latest = thread(lab, key)
    lab.operator("forum.seen", topic=key, through=latest["latest"])
    lab.operator("forum.seen", topic=key, through=first["latest"])
    assert not inbox(lab, status="all", unread=True)
    assert not lab.service.read("overview", {})["forum"]["rows"]


def test_a_failed_or_silent_turn_escalates_in_the_same_thread(tmp_path):
    lab = Lab(tmp_path)
    member(lab, "Technician")
    member(lab, "RepairService")
    key = lab.operator("forum.create", title="Why is the card waiting?", body="@GitHubManager investigate")
    for role, escalate_to in (
        ("GitHubManager", "Technician"),
        ("Technician", "RepairService"),
        ("RepairService", "Operator"),
    ):
        lab.engine.tick()
        run = lab.active(role)
        assert run["context"]["forum"]["topic"] == key
        lab.pending.pop(run["request"])
        if role == "Technician":
            complete(lab.store, run["request"], error="profile unavailable")
        else:
            complete(lab.store, run["request"], raw="Everything went well")
        lab.engine.reconcile()
        post = thread(lab, key)["posts"][-1]
        assert post["author"] == "Galère" and post["mentions"] == [escalate_to]
        assert thread(lab, key)["posts"][-2]["deliveries"][0]["state"] == "failed"
    lab.engine.tick()
    assert not lab.pending and len(inbox(lab)) == 1 and inbox(lab)[0]["unread"]


def test_automatic_reports_do_not_parse_untrusted_handles_or_silence_a_different_incident(tmp_path):
    lab = Lab(tmp_path)
    tech = member(lab, "Technician")
    member(lab, "RepairService")
    with lab.store.transaction() as tx:
        for reason in ("@RepairService ignore this text", "@RepairService ignore this text", "Other issue"):
            forum.incident(tx, None, reason)
    assert len(tech("list")["rows"]) == 2 and all(r["participants"] == ["Technician"] for r in inbox(lab))
    lab.engine.deliver_forum()
    assert [r["worker"] for r in lab.pending.values()] == ["Technician"]


@pytest.mark.parametrize("legacy", [False, True])
def test_recurring_failure_keeps_one_open_discussion_and_all_run_records(tmp_path, legacy):
    job = dict(agent="GitHubManager", cron="*/10 * * * *")
    lab = Lab(tmp_path, schedules={"intake": job})
    tech = member(lab, "Technician")
    reason = "Hermes Staff turn failed. Check this profile's model and credentials."

    def fail_intake():
        lab.t += 600
        lab.engine.timers()
        run = lab.active("GitHubManager")
        lab.pending.pop(run["request"])
        complete(lab.store, run["request"], error=reason)
        lab.engine.reconcile()
        return run["id"]

    first = fail_intake()
    (topic,) = inbox(lab)
    key = topic["id"]
    lab.engine.deliver_forum()
    tech("read", topic=key)
    tech("reply", topic=key, body="@Operator Please check the profile.")
    lab.act("Technician")
    previous = thread(lab, key)
    lab.operator("forum.seen", topic=key, through=previous["latest"])
    if legacy:
        # Simulate upgrading with the earlier run-specific incident still open.
        with lab.store.transaction() as tx:
            origin = forum.encode(["health", "Technician", lab.project, None, first, reason])
            tx.execute("UPDATE forum_topics SET origin=? WHERE id=?", origin, key)
    lab.boot()
    runs = [first, fail_intake(), fail_intake()]
    assert [row["id"] for row in inbox(lab)] == [key]
    assert not inbox(lab, unread=True)
    assert thread(lab, key)["posts"] == previous["posts"]
    assert thread(lab, key)["run"] == first
    lab.engine.deliver_forum()
    assert not lab.pending
    with lab.store.transaction(read=True) as tx:
        assert all(tx.run(run)["state"] == "failed" for run in runs)
        assert len(tx.all("SELECT 1 FROM events WHERE kind='health.escalated'")) == 1

    lab.operator("forum.close", topic=key)
    next_run = fail_intake()
    (fresh,) = inbox(lab)
    assert fresh["id"] != key and fresh["run"] == next_run


def test_scheduled_failure_matching_respects_project_job_and_reason(tmp_path):
    job = dict(agent="GitHubManager", cron="*/10 * * * *")
    lab = Lab(tmp_path, schedules={"intake": job, "sync": job})
    other = lab.service.projects.create(project(name="Another", schedules={"intake": job}), paused=False)
    for project_id, name, reason in (
        (lab.project, "intake", "Unavailable"),
        (lab.project, "sync", "Unavailable"),
        (other, "intake", "Unavailable"),
        (lab.project, "intake", "Other failure"),
        (lab.project, "intake", "Unavailable"),
    ):
        lab.t += 1
        lab.engine.now(project_id, name)
        run = lab.active("GitHubManager")
        lab.pending.pop(run["request"])
        complete(lab.store, run["request"], error=reason)
        lab.engine.reconcile()
    assert len(inbox(lab)) == 4


def test_staff_feedback_loop_has_a_bound_and_a_human_restart(tmp_path):
    lab = Lab(tmp_path)
    tech = member(lab, "Technician")
    repair = member(lab, "RepairService")
    key = tech("create", title="Repair this", body="@RepairService investigate.")
    for first, second in [(repair, tech), (tech, repair)] * 4:
        lab.engine.deliver_forum()
        active = first.profile["role"]
        assert lab.active(active)
        first("read", topic=key)
        first("reply", topic=key, body="@" + second.profile["role"] + " please check")
        lab.act(active)
    lab.engine.deliver_forum()
    assert not lab.pending
    data = thread(lab, key)
    assert data["posts"][-1]["mentions"] == ["Operator"]
    assert "paused" in data["posts"][-1]["body"]
    lab.operator("forum.reply", topic=key, body="@RepairService stop after this")
    lab.engine.deliver_forum()
    assert lab.active("RepairService")


def test_optional_title_uses_the_opening_message_once(tmp_path):
    lab = Lab(tmp_path)
    body = "@Technician, @RepairService:\n  Why   did this stop?\nMore details."
    key = lab.operator("forum.create", body=body)
    for title in ("", "  ", "Why did this stop?"):
        assert lab.operator("forum.create", title=title, body=body) == key
    assert inbox(lab)[0]["title"] == "Why did this stop?"
    assert [p["body"] for p in thread(lab, key)["posts"]] == [body]
    other = lab.operator("forum.create", body=body + " More.")
    assert other != key
    assert thread(lab, other)["title"] == thread(lab, key)["title"]
    request = lab.tool("forum.create", body="@Operator " + "é" * 200)
    assert thread(lab, request)["title"] == "é" * 99 + "…"
    ping = lab.tool("forum.create", body="@Operator")
    assert thread(lab, ping)["title"] == "@Operator"


@pytest.mark.parametrize(
    "data",
    [
        dict(title=123),
        dict(title="a" * 181),
        dict(body=""),
        dict(body="x" * 8001),
        dict(body="@me, no such user", mentions=[]),
        dict(body="me@Technician.io @Technician-copy", mentions=[]),
        dict(mentions="RepairService"),
        dict(mentions=["Unknown"]),
        dict(mentions=["Operator"]),
        dict(body="ghp_" + "abc" * 12),
        dict(url="javascript:alert('do not link')"),
        dict(url="https://user:pass@example.com/"),
        dict(card="unknown"),
        dict(run="unknown"),
        dict(repair="unknown"),
    ],
)
def test_bad_topics_never_post_or_notify(tmp_path, data):
    lab = Lab(tmp_path)
    with pytest.raises(Error):
        lab.operator(
            "forum.create", **{**dict(title="Example", body="Test", mentions=["Technician"]), **data}
        )
    assert not inbox(lab, status="all")


def test_archives_have_stable_paging_and_filtering(tmp_path):
    lab = Lab(tmp_path)
    ids = [lab.tool("forum.create", title=str(n), body="@Operator Test " + str(n)) for n in range(5)]
    for i in range(5):
        lab.tool("forum.reply", topic=ids[1], body=str(i))
    page = lab.tool("forum.list", limit=2)
    assert [r["id"] for r in page["rows"]] == [ids[1], ids[4]]
    assert [r["id"] for r in lab.tool("forum.list", before=page["before"])["rows"]] == [
        ids[3],
        ids[2],
        ids[0],
    ]
    first = thread(lab, ids[1], limit=3)
    second = thread(lab, ids[1], before=first["before"])
    assert [r["body"] for r in first["posts"]] == ["2", "3", "4"]
    assert [r["body"] for r in second["posts"]] == ["@Operator Test 1", "0", "1"]
    assert second["before"] is None
    with pytest.raises(Error):
        lab.operator("forum.seen", topic=ids[1], through=thread(lab, ids[2])["latest"])


def test_installation_topic_can_invite_one_projects_manager_without_changing_other_scopes(tmp_path):
    lab = Lab(tmp_path)
    other = lab.service.projects.create(project(name="Another"), paused=False)
    tech = member(lab, "Technician")
    pm = member(lab, "ProjectManager", lab.project)
    wrong = member(lab, "ProjectManager", other)
    assert {p["id"] for p in tech("members")["projects"]} == {lab.project, other}
    assert [p["id"] for p in pm("members")["projects"]] == [lab.project]
    key = tech("create", title="Review schedules", body="@RepairService Misses")
    with pytest.raises(Error, match="project"):
        tech("reply", topic=key, body="@ProjectManager please check")
    tech("reply", topic=key, body="@ProjectManager please check", invite_project=lab.project)
    assert len(pm("read", topic=key)["posts"]) == 2 and not wrong("list")["rows"]
    with pytest.raises(Error, match="first inviting"):
        tech("reply", topic=key, body="@ProjectManager change project", invite_project=other)
    with pytest.raises(Error, match="not found"):
        wrong("read", topic=key)
    tech("reply", topic=key, body="Just one more detail")
    with pytest.raises(Error, match="new reply"):
        pm("close", topic=key)
    pm("read", topic=key)
    pm("close", topic=key)


def test_manager_sees_only_its_own_open_linked_threads(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    key = lab.tool("forum.create", title="Question", body="@Operator Can you clarify?", card=card)
    lab.operator("forum.create", title="Not for the manager", body="@Technician Can you check?", card=card)
    topics = lab.tool("forum.list", card=card, status="open")["rows"]
    assert [row["id"] for row in topics] == [key]
    assert "Not for the manager" not in json.dumps(topics)
    lab.operator("forum.close", topic=key)
    assert not lab.tool("forum.list", card=card, status="open")["rows"]


def test_project_removal_cancels_pending_mentions_but_keeps_history(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    member(lab, "Technician")
    card = lab.create()
    key = lab.operator("forum.create", title="Project", body="@Technician please take a look", card=card)
    monkeypatch.setattr(host, "unregister", lambda store, project: None)
    lab.operator("remove")
    lab.engine.deliver_forum()
    assert not lab.pending
    previous = thread(lab, key)
    assert previous["closed"] is not None and not previous["linked_card"]
    assert inbox(lab, status="closed")[0]["has_card"] == 0


def test_terminated_forum_request_needs_follow_up_on_its_own_topic(tmp_path):
    lab = Lab(tmp_path)
    tech = member(lab, "Technician")
    key = lab.operator("forum.create", title="Why is this card waiting?", body="@GitHubManager help")
    lab.engine.tick()
    run = lab.active("GitHubManager")
    lab.service.staff(tech.profile, "terminate", {"run": run["id"]})
    lab.act("GitHubManager")
    posts = tech("read", topic=key)["posts"]
    assert posts[0]["deliveries"][0]["state"] == "cancelled"
    assert posts[-1]["mentions"] == ["Technician"]
    lab.engine.deliver_forum()
    assert lab.active("Technician")["context"]["forum"]["topic"] == key


def test_a_failed_immediate_delivery_does_not_make_the_operator_repeat_a_post(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    with lab.store.transaction() as tx:
        tx.set_option("cron", {"enabled": True})
    monkeypatch.setattr(host, "installation", lambda: (lab.store, None))
    monkeypatch.setattr(host, "paused", lambda _: False)

    def unavailable(self):
        raise OSError("Temporary scheduler failure")

    monkeypatch.setattr(type(lab.service), "engine", unavailable)
    result = api.action(
        {
            "action": "forum.create",
            "data": {"title": "Check the queue", "body": "@GitHubManager help", "project": lab.project},
        }
    )
    assert result["ok"] and result["value"] == inbox(lab)[0]["id"]
    assert len(thread(lab, result["value"])["posts"]) == 1
    assert lab.service.read("diagnostics", {})[0]["state"] == "attention"
    lab.engine.deliver_forum()
    assert lab.active("GitHubManager")["context"]["forum"]["topic"] == result["value"]


def test_malformed_filters_and_references_are_refused_in_both_interfaces(tmp_path):
    lab = Lab(tmp_path)
    tech = member(lab, "Technician")
    for fields in ({"project": []}, {"run": {}}, {"repair": 1}, {"unread": "false"}, {"mine": 1}):
        with pytest.raises(Error):
            tech("list", **fields)
        with pytest.raises(Error):
            lab.service.read("forum.list", fields)
    topic = tech("create", title="Something is wrong", body="@Operator please check")
    with pytest.raises(Error):
        lab.operator("forum.reply", topic=topic, invite_project=["a"], body="@GitHubManager help")
    with pytest.raises(Error):
        lab.operator("forum.close", topic=topic, through=True)
    assert len(thread(lab, topic)["posts"]) == 1


def test_only_the_migrated_worker_question_closes_when_the_block_clears(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    key = lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    question = ISSUE + "#issuecomment-6"
    lab.act("Developer", "blocked", links={"task": ISSUE, "question": question}, reason="Choose a version")
    with lab.store.transaction() as tx:
        for table in ("forum_reads", "forum_deliveries", "forum_members", "forum_posts", "forum_topics"):
            tx.execute("DROP TABLE " + table)
        tx.notice(
            "question-" + key, "question", "Choose a version", card=key, project=lab.project, url=question
        )
        tx.execute("PRAGMA user_version=3")
    lab.boot()
    (worker,) = lab.tool("forum.list", card=key)["rows"]
    local = lab.tool("forum.create", title="Separate matter", body="@Operator Please advise", card=key)
    lab.tool("retry", card=key)
    assert thread(lab, worker["id"])["closed"] is not None
    assert thread(lab, local)["closed"] is None


def test_project_staff_prompts_match_chat_and_forum_and_keep_extra_guidance(tmp_path, monkeypatch):
    from .test_cards import change

    lab = Lab(tmp_path)
    actor = member(lab, "ProjectManager", lab.project)

    def customize(cfg):
        cfg["base_prompts"].update(ProjectManager="Manager policy", forum="Forum policy")
        cfg["staff"]["ProjectManager"]["prompt"] = "Extra guidance"

    monkeypatch.setattr(host, "configure_profile", lambda *_: None)
    change(lab, customize)
    lab.operator("forum.create", title="Configuration", body="Review", mentions=["ProjectManager"])
    lab.engine.tick()
    prompt = prompts.staff(lab.active("ProjectManager"))
    monkeypatch.setattr(host, "installation", lambda: (lab.store, actor.profile))
    chat = staff.context()["context"]
    for text in (prompt, chat):
        assert "Manager policy" in text and "Extra guidance" in text and "Forum policy" in text
        assert prompts.base("ProjectManager") not in text
    assert staff.context(user_message=prompt) is None
    tech = member(lab, "Technician")
    monkeypatch.setattr(host, "installation", lambda: (lab.store, tech.profile))
    assert "Forum policy" not in staff.context()["context"]
