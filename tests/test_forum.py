"""Forum membership, persistent messages and execution under the deterministic clock."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest.mock import Mock

import pytest

from galere import api, channel, documents, forum, host, owner, prompt_templates, prompts, staff
from galere.config import settings
from galere.manager import Manager
from galere.scheduler import complete, slots
from galere.store import Error

from .fake import ISSUE, Lab, project
from .test_cards import change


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
    assert api.action({"build": api.LOADED_BUILD, "action": "forum.join", "data": {"topic": key}})["ok"]
    assert api.action(
        {
            "build": api.LOADED_BUILD,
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


def test_overview_scopes_operator_topics_before_counting_and_limiting(tmp_path):
    lab = Lab(tmp_path)
    other = lab.service.projects.create(project(name="Handbook"), paused=False)
    tech = member(lab, "Technician")
    port = lab.operator("forum.create", body="@Technician Release checklist", card=lab.create())
    guides = [tech("create", project=other, body=f"@Operator Chapter {n}") for n in range(4)]
    shared = tech("create", body="@Operator Installation")
    tech("create", project=lab.project, body="@RepairService Staff only")

    def overview(scope):
        return lab.service.read("overview", {"project": scope})

    def ids(summary):
        return [row["id"] for row in summary["rows"]]

    data = overview(lab.project)
    assert ids(data["forum"]) == [shared, *reversed(guides)]
    assert data["forum"]["open"] == 6 and data["forum"]["unread"] == 5
    local = data["project_forum"]
    assert ids(local) == [port] and local["open"] == 1 and local["unread"] == 0
    assert ids(overview(other)["project_forum"]) == guides[::-1]

    tech("close", topic=port, body="Done")
    local = overview(lab.project)["project_forum"]
    assert ids(local) == [port] and local["open"] == 0
    assert local["closed_unread"] == local["unread"] == 1
    lab.operator("forum.seen", topic=port, through=thread(lab, port)["latest"])
    assert not ids(overview(lab.project)["project_forum"])

    guides.extend(tech("create", project=other, body=f"@Operator Chapter {n}") for n in (4, 5))
    data = overview(other)
    local = data["project_forum"]
    assert local["open"] == local["unread"] == 6 and local["closed_unread"] == 0
    assert ids(local) == guides[::-1][:5]
    assert data["forum"]["unread"] == 7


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


def test_recurring_failure_keeps_one_open_discussion_and_all_run_records(tmp_path):
    job = dict(agent="GitHubManager", cron="*/10 * * * *")
    lab = Lab(tmp_path, schedules={"intake": job})
    tech = member(lab, "Technician")
    reason = "Hermes Staff turn failed. Check this profile's model and credentials."

    def fail_intake():
        lab.t += 600
        lab.engine.start_work()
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
            "build": api.LOADED_BUILD,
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


def test_project_staff_prompts_match_chat_and_forum_and_keep_extra_guidance(tmp_path, monkeypatch):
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
        assert documents.defaults("workflow")["base_prompts"]["ProjectManager"] not in text
    assert staff.context(user_message=prompt) is None
    tech = member(lab, "Technician")
    monkeypatch.setattr(host, "installation", lambda: (lab.store, tech.profile))
    assert "Forum policy" not in staff.context()["context"]


def install_overrides(lab, **edits):
    path = lab.store.root / prompt_templates.STAFF_FILE
    path.write_text(json.dumps(edits))


def manager_text(version):
    return dict(
        staff_assignment=version + " scope {{name}} @{{operator}}",
        staff_chat=version + " chat",
        staff_summary=version + " summary",
        staff_mention=version + " topic {{topic}}",
        staff_project=version + " facts {{project}}",
        github_commands=version + " commands {{commands}}",
        github_query=version + " query {{label}}",
        github_help_intake=version + " intake",
        project_help_label=version + " label",
    )


@pytest.mark.parametrize("role,action", [("ProjectManager", "label"), ("GitHubManager", "intake")])
def test_two_projects_chat_mention_and_help(tmp_path, monkeypatch, role, action):
    lab = Lab(tmp_path)
    monkeypatch.setattr(host, "configure_profile", Mock())

    def customize(cfg, version):
        cfg["base_prompts"].update({role: version + " policy", "forum": version + " Forum"})
        cfg["staff"][role]["prompt"] = version + " addition"
        cfg["prompt_templates"].update(manager_text(version))

    change(lab, lambda cfg: customize(cfg, "First"))
    second = project(name="Another", **documents.seed())
    customize(second, "Second")
    other = lab.service.projects.create(second, paused=False)
    first = member(lab, role, lab.project).profile
    second = member(lab, role, other).profile
    install_overrides(lab, staff_chat="Service chat", help_cards="Shared before")
    topic = lab.operator("forum.create", title="Question", body="Private request", mentions=[role])
    lab.engine.tick()
    ident = lab.active(role)["id"]
    change(lab, lambda cfg: customize(cfg, "Revised"))
    install_overrides(lab, staff_chat="Revised service", help_cards="Shared after")
    lab.boot()
    with lab.store.transaction(read=True) as tx:
        run = tx.run(ident)
    commands = {"demo/project": "gh {{label}}"} if role == "GitHubManager" else None
    text = prompts.staff(run, github_commands=commands)
    for part in ("policy", "Forum", "addition", "topic " + topic, "summary", "facts"):
        assert text.count("First " + part) == 1
    assert "First query" not in text and "First chat" not in text and "Private request" not in text
    assert "Second" not in text and "Revised" not in text
    if commands:
        assert "First commands demo/project  gh {{label}}" in text
    monkeypatch.setattr(host, "installation", lambda: (lab.store, first))
    assert staff.context(user_message=text) is None
    monkeypatch.setenv("GALERE_STAFF_RUN", ident)
    assert staff.context() is None
    help = lab.service.staff(first, "help", {})
    assert help["first_read"] == {"action": "forum.read", "data": {"topic": topic}}
    assert help["actions"][action] == "First " + action
    assert help["actions"]["cards"] == "Shared before"
    assert lab.service.staff(second, "help", {})["actions"][action] == "Second " + action
    monkeypatch.delenv("GALERE_STAFF_RUN")
    for profile, version, name in [(first, "Revised", "Test"), (second, "Second", "Another")]:
        monkeypatch.setattr(host, "installation", lambda: (lab.store, profile))
        chat = staff.context(user_message=text if profile == second else "New question")["context"]
        for part in ("policy", "Forum", "addition", "chat", "scope " + name + " @operator"):
            assert chat.count(version + " " + part) == 1
        assert "summary" not in chat and "service" not in chat and "First" not in chat
        actions = lab.service.staff(profile, "help", {})["actions"]
        assert actions[action] == version + " " + action and actions["cards"] == "Shared after"
        assert "prepare" not in actions


@pytest.mark.parametrize("role", ["Technician", "RepairService"])
def test_installation_chat_mention_and_registered_tool(tmp_path, monkeypatch, role):
    lab = Lab(tmp_path)
    profile = member(lab, role).profile
    monkeypatch.setattr(host, "installation", lambda: (lab.store, profile))

    def edit(version):
        install_overrides(
            lab,
            **{role: version + " role"},
            staff_chat=version + " chat",
            staff_summary=version + " summary",
            staff_mention=version + " topic {{topic}}",
            forum=version + " policy",
            repair_postponed=version + " postponed",
            technician_help_health=version + " diagnostics",
            repair_help_health=version + " incidents",
            tool_description=version + " tool",
            tool_object=version + " invalid data",
            tool_fields=version + " invalid fields",
            tool_blocked=version + " blocked",
            tool_scope=version + " scope {{role}}",
        )
        with lab.store.transaction() as tx:
            cfg = settings(tx)
            cfg["staff"][role]["prompt"] = version + " addition"
            tx.set_option("settings", cfg)

    edit("Old")
    topic = lab.service.operator("forum.create", {"body": "@" + role + " investigate"})
    lab.engine.tick()
    run = lab.active(role)
    edit("New")
    lab.boot()
    with lab.store.transaction(read=True) as tx:
        run = tx.run(run["id"])
    assert run["config"]["staff_resource"] == "staff-v1.yaml"
    text = prompts.staff(run)
    for part in ("role", "policy", "addition", "topic " + topic, "summary"):
        assert text.count("Old " + part) == 1
    assert ("Old postponed" in text) == (role == "RepairService")
    assert "New" not in text and "Old chat" not in text
    monkeypatch.setenv("GALERE_STAFF_RUN", run["id"])
    assert staff.context() is None
    for version in ("Old", "New"):
        ctx = Mock()
        staff.register_tool(ctx)
        call = ctx.register_tool.call_args.kwargs
        assert call["schema"]["description"] == version + " tool"
        assert call["schema"]["parameters"]["properties"]["action"]["type"] == "string"
        assert staff.restrict_tools(tool_name="write_file") == {
            "action": "block",
            "message": version + " blocked",
        }
        assert staff.restrict_tools(tool_name="terminal") is None
        handler = call["handler"]
        help = json.loads(handler({"action": "help"}))["result"]
        assert help["actions"]["health"] == version + (
            " diagnostics" if role == "Technician" else " incidents"
        )
        assert "intake" not in help["actions"]
        assert json.loads(handler({"action": "help", "data": []}))["error"] == version + " invalid data"
        assert json.loads(handler({"action": "forum.read"}))["error"] == "Forum topic not found."
        action = "terminate" if role == "Technician" else "propose"
        assert json.loads(handler({"action": action}))["error"] == version + " invalid fields"
        assert json.loads(handler({"action": "intake"}))["error"] == version + " scope " + role
        monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)
    chat = staff.context()["context"]
    assert all(chat.count("New " + name) == 1 for name in ("role", "policy", "addition", "chat"))
    assert "Old" not in chat and "postponed" not in chat and "summary" not in chat


def test_invalid_staff_override_does_not_stall_dispatch_or_claim_mentions(tmp_path):
    lab = Lab(tmp_path, schedules={"intake": {"agent": "GitHubManager", "cron": "*/10 * * * *"}})
    member(lab, "Technician")
    topic = lab.operator("forum.create", body="@Technician investigate")
    other = lab.service.projects.create(project(name="Another"), paused=False)
    card = lab.service.operator("card.create", dict(project=other, title="Task", links={"task": "work:X"}))
    install_overrides(lab, staff_mention="private value")
    lab.t = 600
    for _ in range(3):
        lab.engine.tick()
        lab.t += 60
    assert lab.active("Developer")["card"] == card
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT reason FROM occurrences WHERE job='intake'")["reason"] == "staff-v1.yaml"
        assert [x["topic"] for x in forum.pending(tx)] == [topic]
        notices = tx.all("SELECT title FROM notices WHERE resolved IS NULL AND kind='configuration'")
        assert len(notices) == 1
        assert "staff_mention" in notices[0]["title"] and "private value" not in str(notices)
        assert not tx.one("SELECT 1 FROM runs WHERE kind='staff'")
    install_overrides(lab, staff_mention="Restored {{topic}}")
    lab.engine.tick()
    assert "Restored " + topic in prompts.staff(lab.active("Technician"))
    lab.act("Technician")
    lab.engine.tick()
    with lab.store.transaction(read=True) as tx:
        assert not forum.pending(tx)
        assert not tx.one("SELECT 1 FROM notices WHERE resolved IS NULL AND kind='configuration'")
        assert len(tx.all("SELECT id FROM runs WHERE worker='Technician'")) == 1
    lab.t = 1200
    lab.engine.tick()
    assert lab.active("GitHubManager")["job"] == "intake"


@pytest.mark.parametrize("role", ["Technician", "RepairService"])
def test_invalid_staff_override_preserves_chat_and_recovers(tmp_path, monkeypatch, role):
    lab = Lab(tmp_path)
    profile = member(lab, role).profile
    monkeypatch.setattr(host, "installation", lambda: (lab.store, profile))
    with lab.store.transaction() as tx:
        cfg = settings(tx)
        cfg["staff"][role]["prompt"] = "Profile addition"
        tx.set_option("settings", cfg)
    baseline = staff.context()["context"]
    install_overrides(lab, staff_mention="{{private_name}}", forum="Partial edit")
    chat = staff.context(user_message="Help")["context"]
    assert baseline in chat and "Profile addition" in chat and "staff-v1.yaml" in chat
    assert "private_name" not in chat and "Partial edit" not in chat
    assert staff.restrict_tools(tool_name="write_file")["action"] == "block"
    assert lab.service.staff(profile, "help", {})["actions"]["health"]
    install_overrides(lab, staff_mention="Fixed {{topic}}", forum="Restored policy")
    chat = staff.context(user_message="Help")["context"]
    assert "Restored policy" in chat and "Profile addition" in chat and "staff-v1.yaml" not in chat


def registered_handler(lab, profile):
    ctx = Mock()
    staff.register_tool(ctx, resolver=lambda: (lab.service, profile))
    return ctx.register_tool.call_args.kwargs["handler"]


def registered_error(lab, profile):
    handler = registered_handler(lab, profile)

    def error(action, **data):
        response = json.loads(handler(dict(action=action, data=data)))
        assert not response["ok"]
        return response["error"]

    return error


def test_manager_and_shared_follow_ups_use_reserved_or_live_resources(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    lab.service.github = None

    def edit(version):
        install_overrides(lab, forum_closed=version + " reopen", forum_stale=version + " read")
        change(
            lab,
            lambda cfg: cfg["prompt_templates"].update(
                github_schedule=version + " schedule", github_review=version + " review"
            ),
        )

    edit("Old")
    topic = lab.operator("forum.create", body="@GitHubManager investigate")
    lab.engine.tick()
    run = lab.active("GitHubManager")
    earlier = lab.tool("forum.read", topic=topic)["latest"]
    lab.operator("forum.reply", topic=topic, body="More evidence")
    edit("New")
    card = lab.create()
    monkeypatch.setenv("GALERE_STAFF_RUN", run["id"])
    error = registered_error(lab, lab.profile)
    for version in ("Old", "New"):
        assert (
            error("forum.close", topic=topic, through=earlier) == "A new reply arrived. " + version + " read"
        )
        assert error("intake", issue=ISSUE) == version + " schedule"
        with channel.serve(lab.store, run, Manager(lab.store, lab.project, lab.forge)):
            assert error("confirm", card=card) == version + " review"
        monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)
    lab.operator("forum.close", topic=topic)
    assert error("forum.reply", topic=topic, body="Late") == "This topic is closed. New reopen"
    monkeypatch.setenv("GALERE_STAFF_RUN", run["id"])
    assert error("forum.reply", topic=topic, body="Late") == "This topic is closed. Old reopen"
    with pytest.raises(Error, match="Start a new topic"):
        lab.operator("forum.reply", topic=topic, body="Late")


def test_repair_follow_ups_include_owner_refusals(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    profile = member(lab, "RepairService").profile

    def edit(version):
        install_overrides(
            lab, repair_state_topic=version + " state", repair_upstream_topic=version + " upstream"
        )

    edit("Old")
    lab.service.operator("forum.create", {"body": "@RepairService investigate"})
    lab.engine.tick()
    monkeypatch.setenv("GALERE_STAFF_RUN", lab.active("RepairService")["id"])
    monkeypatch.setattr(host, "hermes", lambda store, cmd, flag, key, **kw: owner.apply(store, key))
    edit("New")
    error = registered_error(lab, profile)
    for version in ("Old", "New"):
        assert error("state.apply", topic="unknown", extra="no") == version + " state"
        assert error("upstream.publish", topic="unknown") == version + " upstream"
        monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)


@pytest.mark.parametrize("role", ["ProjectManager", "RepairService"])
def test_stale_settings_follow_ups_use_callers_scope(tmp_path, monkeypatch, role):
    lab = Lab(tmp_path)
    profile = member(lab, role, lab.project if role == "ProjectManager" else "").profile

    def customize(version):
        install_overrides(lab, project_reload=version + " installation", repair_reload=version + " files")
        change(lab, lambda cfg: cfg["prompt_templates"].update(project_reload=version + " project"))

    customize("Saved")
    lab.operator("forum.create", body="@" + role + " check")
    lab.engine.deliver_forum()
    monkeypatch.setenv("GALERE_STAFF_RUN", lab.active(role)["id"])
    stale = lab.tool("configuration")
    customize("Live")
    current = lab.tool("configuration")
    error = registered_error(lab, profile)
    for version in ("Saved", "Live"):
        scope = " project" if profile["project"] else " installation"
        assert error("configure", project=lab.project, **stale) == (
            "Settings changed while you were editing. " + version + scope
        )
        if role == "RepairService":
            assert error(
                "documents", project=lab.project, op="merge", file="workflow", revision=stale["revision"]
            ) == ("Configuration changed while you were editing. " + version + " files")
        assert lab.tool("configuration") == current
        monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)


def test_registered_repair_validation_and_retries(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    profile = member(lab, "RepairService").profile
    card = lab.create()
    handler = registered_handler(lab, profile)

    def call(action, **data):
        response = json.loads(handler(dict(action=action, data=data)))
        assert response["ok"], response
        return response["result"]

    error = registered_error(lab, profile)
    docs = dict(project=lab.project)
    help_text = call("help")["actions"]["documents"]
    assert "file" in help_text and "project or workflow without" in help_text
    assert "project or workflow without" in error("documents", op="compare", **docs)
    saved = call("documents", **docs)

    def edit(version):
        keys = (
            "repair_help_documents",
            "repair_file",
            "repair_files",
            "repair_operation",
            "repair_yaml",
            "repair_conflicts",
            "repair_setting",
            "repair_field",
            "repair_state_key",
            "repair_state_value",
            "forum_text",
            "forum_type",
            "repair_project",
        )
        install_overrides(lab, **{key: f"{version} {key}" for key in keys})

    edit("Reserved")
    lab.operator("forum.create", body="@RepairService investigate")
    lab.engine.deliver_forum()
    monkeypatch.setenv("GALERE_STAFF_RUN", lab.active("RepairService")["id"])
    edit("Interactive")
    for version in ("Reserved", "Interactive"):
        assert call("help")["actions"]["documents"] == version + " repair_help_documents"
        for op in ("compare", "merge"):
            for bad in ({}, {"file": "project.yaml"}, {"file": "workflow.yaml"}):
                assert error("documents", op=op, **docs, **bad) == (
                    "Invalid file selector. " + version + " repair_file"
                )
            for name in ("project", "workflow"):
                result = call("documents", op=op, file=name, **docs)
                if op == "compare":
                    assert not result["changes"]
                else:
                    assert not result["conflicts"] and result["text"] == saved["files"][name]
        assert (
            error("documents", op="unknown", **docs)
            == f"Unknown document operation. {version} repair_operation"
        )
        assert (
            error("documents", op="validate", files={}, **docs)
            == f"Invalid files mapping. {version} repair_files"
        )
        for text, key in (
            ("version: 1\nlabel: [", "repair_yaml"),
            ("version: 1\nunknown: true", "repair_setting"),
            ("<<<<<<< Project", "repair_conflicts"),
        ):
            draft = dict(saved["files"], project=text)
            message = error("documents", op="validate", files=draft, **docs)
            assert message.startswith("project.yaml · Line ") and message.endswith(f"{version} {key}")
        assert call("documents", **docs) == saved
        for title in ("", "x" * 201):
            assert (
                error("prepare", title=title) == f"title requires 1 to 200 characters. {version} repair_field"
            )
        assert error("prepare", title="Wrong source", source="hermes-agent", **docs).endswith(
            version + " repair_project"
        )
        record = call("prepare", title=version + " investigation")
        assert call("repairs", id=record["id"])["title"] == version + " investigation"
        assert error("state.inspect", kind="cards", key={}) == (
            f"Required key fields for cards · id. {version} repair_state_key"
        )
        target = dict(kind="cards", key={"id": card})
        view = call("state.inspect", **target)
        assert view["card"] == card
        assert error(
            "state.propose", **target, revision=view["revision"], reason="Test", changes={"priority": "wrong"}
        ) == (f"priority is unchanged or has the wrong type. {version} repair_state_value")
        assert error("forum.list", unread=1) == f"unread requires true or false. {version} forum_type"
        assert error("forum.create") == f"body requires 1 to 8,000 characters. {version} forum_text"
        body = "@Operator " + version
        topic = call("forum.create", body=body)
        assert call("forum.read", topic=topic)["posts"][0]["body"] == body
        monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)


@pytest.mark.parametrize("role", ["ProjectManager", "RepairService"])
def test_delegated_validation_keeps_ui_directions_private(tmp_path, monkeypatch, role):
    from galere.config import InvalidFields

    lab = Lab(tmp_path)
    profile = member(lab, role, lab.project if role == "ProjectManager" else "").profile
    install_overrides(lab, forum_text="Saved message")
    lab.operator("forum.create", body="@" + role + " check")
    lab.engine.deliver_forum()
    monkeypatch.setenv("GALERE_STAFF_RUN", lab.active(role)["id"])
    install_overrides(lab, forum_text="Live message")
    error = registered_error(lab, profile)
    saved = lab.tool("configuration")
    draft = lab.tool("configuration")
    draft["config"]["workers"]["Developer"]["model"] = "example-1..0"
    field = "workers.Developer.model"
    body = "@Operator https://fixture:sample@example.invalid"
    with pytest.raises(InvalidFields, match="Check the exact identifier") as failure:
        lab.operator("configure", **draft)
    assert field in failure.value.fields
    with pytest.raises(Error, match="Import .pem"):
        lab.operator("forum.create", body=body)
    files = documents.render(draft["config"])
    for version in ("Saved", "Live"):
        assert (
            error("configure", project=lab.project, **draft)
            == field + " · The model version has consecutive dots."
        )
        if role == "RepairService":
            message = error("documents", op="validate", project=lab.project, files=files)
            assert message.startswith("workflow.yaml · Line ") and message.endswith(
                field + " · The model version has consecutive dots."
            )
        assert error("forum.create", body=body) == "This looks like a credential."
        assert error("forum.create").endswith(version + " message")
        with monkeypatch.context() as patch:
            patch.setattr(
                lab.service,
                "configure",
                Mock(side_effect=InvalidFields({"slots": "Operator-only instruction"})),
            )
            assert error("configure", project=lab.project, **draft) == "slots · Invalid value."
        assert lab.tool("configuration") == saved
        monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)


@pytest.mark.parametrize("role", ["ProjectManager", "RepairService"])
def test_shared_yaml_refusals_use_saved_guidance_and_preserve_safe_facts(tmp_path, monkeypatch, role):
    from galere.projects import History

    lab = Lab(tmp_path)
    scope = lab.project if role == "ProjectManager" else ""
    member(lab, role, scope)
    keys = (
        "repair_files",
        "repair_version",
        "repair_templates",
        "repair_conflicts",
        "repair_setting",
        "repair_yaml",
        "project_save_template",
        "project_rename_pipeline",
        "project_rename_pipelines",
    )
    install_overrides(lab, **{key: "Reserved " + key for key in keys})
    lab.operator("forum.create", body="@" + role + " check")
    lab.engine.deliver_forum()
    run = lab.active(role)["id"]
    install_overrides(lab, **{key: "Current " + key for key in keys})
    lab.boot()
    profile = member(lab, role, scope).profile
    error = registered_error(lab, profile)
    handler = registered_handler(lab, profile)
    history = History(lab.store, lab.project)
    saved = history.files()
    revision = history.revision()
    workflow = saved["workflow"]
    settings = dict(project=lab.project, revision=revision)
    malformed = []
    for field in ("workers", "staff", "operations", "pipelines", "schedules"):
        draft = documents._yaml().load(workflow)
        draft[field] = []
        malformed.append(
            (dict(saved, workflow=documents._dump(draft)), "workflow.yaml", field, "Expected a mapping.")
        )
    for name, field, value, fact in (
        ("workflow", "workers", {"draft_worker": []}, "Expected a mapping for each Worker."),
        (
            "workflow",
            "workers",
            {"draft_worker": {"app": "draft_alias"}},
            "App assignments belong in project.yaml.",
        ),
        (
            "workflow",
            "pipelines",
            {"draft_pipeline": {}},
            "Expected pipeline definitions with a states mapping.",
        ),
        (
            "workflow",
            "pipelines",
            {"draft_pipeline": {"states": {"draft_step": []}}},
            "Expected a mapping for each position.",
        ),
        (
            "workflow",
            "pipelines",
            {"draft_pipeline": {"states": {"draft_step": {"step": "draft_operation"}}}},
            "Unsupported position key.",
        ),
        ("project", "worker_apps", [], "Expected a mapping."),
        (
            "project",
            "worker_apps",
            {"draft_worker": "draft_alias"},
            "An entry refers to an undefined Worker.",
        ),
    ):
        draft = documents._yaml().load(saved[name])
        draft[field] = value
        malformed.append((dict(saved, **{name: documents._dump(draft)}), name + ".yaml", field, fact))
    for text, prefix, fact in (
        ("[]\n", "Expected a mapping", "Expected a mapping at the document root."),
        ("%YAML 1.1\n---\nversion: 9\n", "Expected YAML", "Expected YAML 1.2."),
        (
            workflow + "draft_anchor: &draft_value true\n",
            "Line ",
            "YAML anchors, aliases or tags are unsupported.",
        ),
    ):
        malformed.append((dict(saved, workflow=text), "workflow.yaml", prefix, fact))

    def rejected(key, fact, **draft):
        reply = error("configure", **settings, **draft)
        assert fact in reply and reply.endswith(wording + " " + key), reply

    for wording in ("Reserved", "Current"):
        if wording == "Reserved":
            monkeypatch.setenv("GALERE_STAFF_RUN", run)
        else:
            monkeypatch.delenv("GALERE_STAFF_RUN")
        rejected("repair_files", "Invalid files mapping.", files={"workflow": workflow})
        rejected(
            "repair_version",
            "Matching declaration",
            files=dict(saved, workflow=workflow.split("\n", 1)[1]),
        )
        rejected(
            "repair_templates",
            "do not identify a unique format",
            files=dict(saved, workflow=workflow + "  extra_template: test\n"),
        )
        rejected(
            "repair_setting", "Unknown setting.", files=dict(saved, workflow=workflow + "unknown: true\n")
        )
        rejected("repair_yaml", "Invalid YAML.", files=dict(saved, workflow=workflow + "broken: [\n"))
        rejected(
            "repair_conflicts",
            "Unresolved merge conflict.",
            files=dict(saved, workflow="<<<<<<< Project\n" + workflow),
        )
        rejected(
            "project_save_template",
            "Accepted keys are project and workflow.",
            files=saved,
            merged={"workflow.yaml": "bad"},
        )
        rejected(
            "project_rename_pipeline",
            "does not match",
            files=saved,
            rename_pipeline={"from": "develop", "to": "build"},
        )
        rejected(
            "project_rename_pipelines",
            "does not match",
            files=saved,
            rename_pipelines={"develop": "build"},
        )
        for files, label, field, fact in malformed:
            response = error("configure", **settings, files=files)
            assert response.startswith(f"{label} · {field}") and response.endswith(fact)
            assert "draft_" not in response
            if role == "RepairService":
                assert error("documents", op="validate", **settings, files=files) == response
        for name, slot in (("staff_mention", "topic"), ("quiet_host", "example")):
            draft = dict(saved, workflow=workflow.replace("{{" + slot + "}}", "missing"))
            message = error("configure", **settings, files=draft)
            assert f"prompt_templates.{name} · Missing slot {slot}." in message
            changed = dict(saved, workflow=workflow.replace("{{" + slot + "}}", "{{fixture_private_slot}}"))
            message = error("configure", **settings, files=changed)
            assert f"prompt_templates.{name} · Unknown slot." in message
            assert "fixture_private_slot" not in message
            if role == "RepairService":
                message = error("documents", op="validate", **settings, files=draft)
                line = next(i for i, text in enumerate(workflow.splitlines(), 1) if text == f"  {name}: |-")
                assert (
                    f"Line {line}" in message and f"prompt_templates.{name} · Missing slot {slot}." in message
                )
        exact = json.loads(handler(dict(action="configure", data=dict(settings, files=saved))))
        assert exact == {"ok": True, "result": revision}
        assert history.revision() == revision and history.files() == saved


@pytest.mark.parametrize("role", ["ProjectManager", "RepairService"])
def test_waiting_pipeline_save_uses_reserved_guidance_and_rolls_back(tmp_path, monkeypatch, role):
    from galere.projects import History

    lab = Lab(tmp_path)
    card = lab.create(pipeline="develop")
    scope = lab.project if role == "ProjectManager" else ""
    member(lab, role, scope)
    install_overrides(lab, project_waiting_pipeline="Reserved waiting-card advice")
    lab.operator("forum.create", body="@" + role + " check")
    lab.engine.deliver_forum()
    run = lab.active(role)["id"]
    install_overrides(lab, project_waiting_pipeline="Current waiting-card advice")
    lab.boot()
    profile = member(lab, role, scope).profile
    error = registered_error(lab, profile)
    handler = registered_handler(lab, profile)
    history = History(lab.store, lab.project)
    saved = history.files()
    config = lab.tool("configuration")
    draft = deepcopy(config["config"])
    draft["pipelines"]["build"] = draft["pipelines"].pop("develop")
    draft["default_pipeline"] = "build"
    settings = dict(project=lab.project, revision=config["revision"], config=draft)
    monkeypatch.setenv("GALERE_STAFF_RUN", run)
    for wording in ("Reserved", "Current"):
        assert (
            error("configure", **settings)
            == f"Pipeline develop has waiting cards. {wording} waiting-card advice"
        )
        assert history.revision() == config["revision"] and history.files() == saved
        assert history.git("status", "--short") == ""
        assert lab.tool("configuration") == config
        assert lab.board()[card]["pipeline"] == "develop" and not lab.board()[card]["snapshot"]
        monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)
    result = json.loads(
        handler(
            dict(action="configure", data=dict(settings, rename_pipeline={"from": "develop", "to": "build"}))
        )
    )
    assert result["ok"] and result["result"] == history.revision() != config["revision"]
    assert lab.board()[card]["pipeline"] == "build" and not lab.board()[card]["snapshot"]


@pytest.mark.parametrize("role", ["ProjectManager", "RepairService"])
def test_waiting_step_save_reports_saved_and_proposed_positions(tmp_path, monkeypatch, role):
    from galere.projects import History

    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    lab.act("Developer", "blocked")

    def add_pipeline(cfg):
        pipeline = deepcopy(cfg["pipelines"]["develop"])
        pipeline["states"]["audit"] = pipeline["states"].pop("review")
        pipeline["states"]["develop"]["on"]["ready"]["to"] = "audit"
        cfg["pipelines"]["updated"] = pipeline
        cfg["default_pipeline"] = "updated"

    change(lab, add_pipeline)
    lab.operator("card.restart", card=card, pipeline="updated", step="audit")
    saved_card = lab.board()[card]
    history = History(lab.store, lab.project)
    files = history.files()
    configuration = lab.tool("configuration")
    scope = lab.project if role == "ProjectManager" else ""
    profile = member(lab, role, scope).profile

    switch_default = deepcopy(configuration["config"])
    switch_default["default_pipeline"] = "develop"
    remove_step = deepcopy(configuration["config"])
    updated = remove_step["pipelines"]["updated"]["states"]
    updated["review"] = updated.pop("audit")
    updated["develop"]["on"]["ready"]["to"] = "review"
    rename_pipeline = deepcopy(remove_step)
    rename_pipeline["pipelines"]["renamed"] = rename_pipeline["pipelines"].pop("updated")
    rename_pipeline["default_pipeline"] = "renamed"

    def check(error, advice):
        for pipeline, draft, options in (
            ("develop", switch_default, {}),
            ("updated", remove_step, {}),
            ("renamed", rename_pipeline, {"rename_pipeline": {"from": "updated", "to": "renamed"}}),
        ):
            reply = error(
                "configure", project=lab.project, revision=configuration["revision"], config=draft, **options
            )
            assert reply == (
                f"Card {saved_card['name']} is waiting at updated / audit. "
                f"The proposed pipeline {pipeline} cannot start it at audit. {advice}"
            )
            assert history.revision() == configuration["revision"] and history.files() == files
            assert history.git("status", "--short") == ""
            assert lab.tool("configuration") == configuration
            assert lab.board()[card] == saved_card

    check(
        registered_error(lab, profile),
        "Use a pipeline that supports the selected step, or choose an eligible starting position "
        "for the card before saving the workflow.",
    )
    install_overrides(lab, project_waiting_step="Reserved starting-position advice")
    lab.operator("forum.create", body="@" + role + " check")
    lab.engine.deliver_forum()
    run = lab.active(role)["id"]
    install_overrides(lab, project_waiting_step="Current starting-position advice")
    lab.boot()
    error = registered_error(lab, member(lab, role, scope).profile)
    monkeypatch.setenv("GALERE_STAFF_RUN", run)
    check(error, "Reserved starting-position advice")
    monkeypatch.delenv("GALERE_STAFF_RUN")
    check(error, "Current starting-position advice")
