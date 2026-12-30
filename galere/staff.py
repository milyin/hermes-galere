"""The registered tool resolves identity from Hermes, never from model input."""

import os
import sqlite3

from . import channel, host
from .store import Error, encode

SCHEMA = {
    "name": "galere_staff",
    "description": (
        'Administer Galère as the current managed Hermes profile. Start with {"action":"help"} '
        "to see the role, project scope and allowed fields. Keep credentials out of calls."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "description": "One role action returned by help, for example history.",
            },
            "data": {
                "type": "object",
                "description": "Named arguments for the action. Omit for help. Use card names or IDs and full run IDs.",
            },
        },
        "required": ["action"],
    },
}


def available():
    try:
        return bool(host.installation()[1])
    except (OSError, Error):
        return False


def restrict_tools(tool_name="", **kwargs):
    """Cover interactive profiles too, including a gateway with extra tools enabled."""
    if tool_name in {"galere_staff", "memory", "tool_search", "terminal", "process_manage"}:
        return None
    try:
        _, profile = host.installation()
        if not profile:
            return None
    except (OSError, Error, sqlite3.Error):
        # Do not open the host toolset to a managed profile during a database outage.
        from hermes_constants import get_hermes_home

        home = get_hermes_home()
        if home.parent.name != "profiles" or not home.name.startswith("galere-"):
            return None
    return {
        "action": "block",
        "message": "This tool is unavailable to managed Staff. Use the terminal or galere_staff.",
    }


def context(**kwargs):
    """Keep interactive profile chats aligned with the managed team."""
    from .config import settings
    from .prompts import installation_instructions, instructions, staff_header

    try:
        store, profile = host.installation()
        if not profile:
            return None
        role, project = profile["role"], profile["project"]
        with store.transaction(read=True) as tx:
            # One-shot Hermes processes can also call the hook without the original
            # message. Match either signal only to a live turn of this profile.
            message = kwargs.get("user_message")
            for row in tx.all(
                "SELECT id FROM runs WHERE handled=0 AND project=? AND worker=? AND kind='staff'",
                project,
                role,
            ):
                if os.environ.get("GALERE_STAFF_RUN") == row["id"] or (
                    isinstance(message, str) and message.startswith(staff_header(row["id"]))
                ):
                    return None
            config = tx.project(project)["config"] if project else settings(tx)
        texts = instructions(config, (role, "forum")) if project else installation_instructions(role)
        parts = [
            texts[role],
            config["staff"][role]["prompt"],
            texts["forum"],
            "Use galere_staff with action help. If deferred, use tool_search to discover galere_staff.",
        ]
        if project:
            parts.append("Assigned project " + config["name"] + ". Operator @" + config["operator"])
        return {"context": "\n\n".join(filter(None, parts))}
    except (OSError, Error):
        return None


def resolve():
    from .service import Service

    store, staff = host.installation()
    return Service(store), staff


def register_tool(ctx, resolver=resolve):
    def handler(args, **kwargs):
        return handle(args, resolver)

    ctx.register_tool(
        name="galere_staff", toolset="galere", schema=SCHEMA, handler=handler, check_fn=available
    )


def handle(args, resolver):
    try:
        service, staff = resolver()
        if not staff:
            raise Error("Use a managed Staff profile")
        if (
            not isinstance(args, dict)
            or not isinstance(args.get("action"), str)
            or not args["action"].strip()
        ):
            raise Error('Supply an action. Start with {"action":"help"}.')
        data = args.get("data", {})
        if not isinstance(data, dict):
            raise Error("Pass data as an object of named fields or omit it. Use help to check the fields.")
        return encode({"ok": True, "result": service.staff(staff, args["action"], data)})
    except Error as exc:
        return encode({"ok": False, "error": str(exc)[:500]})
    except (KeyError, TypeError, AttributeError, ValueError):
        return encode(
            {
                "ok": False,
                "error": "Check the required fields in help. Use card names or full IDs from cards or history.",
            }
        )


COMMON = {
    "help": "No data. Lists the current role and actions. Each call has {action, data}.",
    "cards": "List card steps, destinations, runs, outcomes, holds, stops and unmet prerequisites. Use card names or full IDs in later calls. Installation Staff supply project.",
    "history": "Recent events. Optional card and project.",
    "forum.members": "Names to @mention and available projects. Supply a project for its managers.",
    "forum.list": "Your topics. Optional status (open, closed, all), unread, project, card, query, limit or before.",
    "forum.read": "topic ID. Read the latest messages. Optional limit or before for earlier messages.",
    "forum.create": "body with @mentions or mentions array of names. Optional title (defaults to message text), project, card, run, repair, url. Returns the topic ID.",
    "forum.reply": "topic ID, body, optional mentions. An @mention invites and alerts that person. On an installation topic, provide invite_project to invite a manager.",
    "forum.close": "topic ID, optional final body and through (latest message number). Ends discussion only.",
    "configuration": "Read the current project settings and revision. Installation Staff supply project.",
}
COMMANDS = {
    "GitHubManager": {
        "intake": "issue URL, optional name before project prefix (defaults to the project’s GitHub rule), priority integer, authorization (operator comment permalink for external issues), dependencies, require_closed and merge_evidence as below for new or reopened cards.",
        "dependencies": "card, dependencies (all prerequisite card names, IDs, issue URLs or current PR URLs) and optional require_closed (subset that must close before work, e.g. for an integrated baseline). Keep untracked issue URLs. For their merge waits supply merge_evidence mapping each issue URL to all its delivery PR URLs. Use [] to clear either list.",
        "retry": "card. Release a Worker block once resolved or gated. For work requiring a merge, set require_closed before retrying. Never repeat an unchanged blocked attempt.",
        "priority": "card and priority integer.",
        "feedback": "card, evidence (operator feedback permalink), optional worker in snapshot. When destination.wait is proposal, send corrections, rejection or questions to the Architect.",
        "confirm": "card. Check current operator PR reviews after the latest push. For a queued or landed approval missing scope, call without comment. If independent evidence is missing, pass renew_review=true once and wait for fresh acceptance before requesting the reply again. Check superseded attempts and the whole discussion. Ask the operator to verify the task and every PR and post the exact reply on the task, then pass its permalink as comment. After a typo or stale reply, repeat without comment for a new line. Respect holds and dismissals. For PRs opened by the operator, supply comment with the permalink of their clear free-form approval after the latest push (an array for several PRs). Alternatively supply an operator issue comment permalink agreeing to close. For an umbrella, omit comment if the operator closed it as completed after the latest successful review. Otherwise supply a fresh approval comment, even on a closed issue. When destination.wait is proposal, supply the new comment approving the latest Architect proposal.",
        "close": "card. Verify landing first.",
    },
    "ProjectManager": {
        "configure": "Complete config object and revision from configuration. Confirm scope with the operator.",
        "label": "issue URL and label. Add the project's intake label at the operator's request.",
    },
    "Technician": {
        "health": "Inspect problems including blocked Worker reasons, incidents, current runs and samples.",
        "dependencies": "project, blocked card and dependencies (prerequisite card names, IDs, issue URLs or current PR URLs). Optional require_closed subset for merge waits. Adds to existing requirements and resumes into a dependency wait atomically. No separate retry.",
        "terminate": "run ID of a verified unresponsive invocation.",
        "repair": "project, card, pipeline name and optional worker. Select an existing valid pipeline.",
        "retry": "project and card. Resume a stalled step after addressing its cause.",
    },
    "RepairService": {
        "health": "Inspect incidents, failed cards, current runs and samples.",
        "documents": "Project YAML. Supply project and op: open, validate, compare, format, status, updates or merge. Preview only.",
        "configure": "Save a tested project repair. Supply project, current revision from configuration and exactly one of changes (complete top-level settings to replace), config (full object) or files (both YAML documents). Includes merge generators and checks. Returns the saved revision.",
        "repairs": "Read the local repair notebook. Supply id for one repair or status (e.g. postponed) to see all matches.",
        "state.inspect": "No data for object types and fields. Supply kind and key object to read state and revision.",
        "state.propose": "kind, key, revision from inspection, changes object and reason with evidence. Returns an operator review topic ID.",
        "state.apply": "Only topic ID. Apply the exact state proposal after the operator replies @RepairService apply.",
        "prepare": "title, optional project. Get a fresh checkout. For an update correction supply replaces (old repair id). For a postponed fix also supply the new incident topic. For Hermes supply source hermes-agent and its configured project.",
        "upstream.review": "Proposed Hermes repair id and public title, problem, fix and tests. Request separate Forum approval for that patch and PR.",
        "upstream.publish": "Only topic ID. Publish the approved Hermes PR after the operator replies @RepairService publish.",
        "propose": "id, diagnosis, test, before, after and rollback. For a reproduced Galère fault set install to true to activate locally. A replacement activates automatically. Never publishes.",
        "assess": "id, assessment (test evidence), decision (closed or postponed). For a pending update review only. For a reproduced fault prepare with replaces instead.",
        "retain": "id and assessment of an earlier fix for this version.",
    },
}


def execute(service, staff, action, data):
    from . import cards, forum, runs, views
    from .manager import dependency_fields

    role = staff["role"]
    review = None
    if role == "RepairService":
        from . import reassessment

        with service.store.transaction(role, read=action not in {"state.propose", "state.apply"}) as tx:
            if not tx.one(
                "SELECT 1 FROM profiles WHERE name=? AND role=? AND project='' AND managed=1",
                staff["name"],
                role,
            ):
                raise Error("This profile is no longer registered")
            if tx.one("""SELECT 1 FROM runs WHERE worker='RepairService' AND handled=0
                         AND json_extract(config,'$.template_project') IS NOT NULL"""):
                raise Error("Return the merge proposal directly. No Staff actions are needed for this turn.")
            review = reassessment.scope(tx, action, data)
            if action in COMMANDS[role] and action.startswith("state."):
                from . import state_repair
                from .repairs import _require_current

                _require_current(host.PACKAGE)
                result = state_repair.execute(tx, action, data)
                if action != "state.inspect":
                    _require_current(host.PACKAGE)
                return result
    project = staff["project"] or data.get("project", "")
    allowed = {**COMMON, **COMMANDS[role]}
    if action not in allowed:
        raise Error("This action is outside " + role + "’s role. Call help for available actions.")
    if staff["project"] and data.get("project", project) != project:
        raise Error("This profile is assigned to another project")
    if action == "help":
        if review:
            return {
                "role": role,
                "project": "",
                "actions": {k: v for k, v in allowed.items() if k in reassessment.REVIEW_ACTIONS},
                "first_read": {"action": "repairs", "data": {"id": review}},
            }
        # A mention is a targeted request, even for roles that normally start
        # with a card list or a review of installation health.
        with service.store.transaction(read=True) as tx:
            request = tx.one(
                """SELECT m.topic FROM runs r JOIN forum_members m
                     ON m.topic=json_extract(r.config,'$.topic') AND m.member=r.worker
                   WHERE r.handled=0 AND r.kind='staff' AND r.project=? AND r.worker=?""",
                staff["project"],
                role,
            )
        return {
            "role": role,
            "project": project,
            "actions": allowed,
            "first_read": (
                {"action": "forum.read", "data": request}
                if request
                else {
                    "action": {"GitHubManager": "cards", "ProjectManager": "configuration"}.get(
                        role, "health"
                    )
                }
            ),
        }
    if action == "documents":
        return service.read("documents", data)
    if action.startswith("forum."):
        # Keep the registration check and participation check in the same transaction.
        with service.store.transaction(role, read=action in {"forum.list", "forum.members"}) as tx:
            if not tx.one(
                "SELECT 1 FROM profiles WHERE name=? AND role=? AND project=? AND managed=1",
                staff["name"],
                role,
                staff["project"],
            ):
                raise Error("This profile is no longer registered")
            if action in forum.READS:
                return forum.read(tx, action, data, staff)
            return forum.write(tx, action, data, staff)
    with service.store.transaction(role, read=True) as tx:
        if action == "health":
            return views.health(tx)
        if action == "cards":
            rows = list(views.card_views(tx, project).values())
            # Staff can inspect the configuration separately. Do not copy
            # every Worker's prompt into every administrative card response.
            for row in rows:
                snap = row["snapshot"]
                if snap:
                    row["snapshot"] = tx.position(snap)
            return rows
        if action == "configuration":
            p = tx.project(project)
            return {"config": p["config"], "revision": p["revision"]}
        if action == "configure" and role == "RepairService":
            edits = {"changes", "config", "files"} & data.keys()
            if not project or not data.get("revision") or len(edits) != 1:
                raise Error("Supply project, revision and exactly one of changes, config or files.")
            if "changes" in data:
                changes = data["changes"]
                if not isinstance(changes, dict) or not changes:
                    raise Error("Supply changes as a nonempty object of project settings.")
                # The normal save rechecks the revision under the project lock.
                data = dict(data, config={**tx.project(project)["config"], **changes})
        if action == "history":
            events = views.activity(tx, project, data.get("card"), 50)
            return [r for r in events if not project or r["project"] == project]
        if action == "repairs":
            if data.get("id"):
                return tx.one("SELECT * FROM repairs WHERE id=?", data["id"])
            if data.get("status"):
                return tx.all("SELECT * FROM repairs WHERE status=? ORDER BY created DESC", data["status"])
            return tx.all("SELECT * FROM repairs ORDER BY created DESC LIMIT 50")
        if role == "GitHubManager" and tx.project(project)["paused"]:
            raise Error("This project is paused")
        # Direct chats have no App channel. They can still edit the graph,
        # with new issue prerequisites pending until the next scan.
        local_edit = action == "dependencies" and not service.github and not tx.option("manager-" + project)
    if role == "GitHubManager" and action in channel.ALLOWED and not local_edit:
        return service.manager(project, action, data)
    if action == "configure":
        return service.configure(project, data, role)
    if action == "label":
        from . import owner

        params = dict(project=project, issue=data["issue"], label=data["label"])
        if service.github:
            return owner.label(service.store, params, service.github)
        return owner.request(service.store, "label", params)
    if action == "upstream.publish":
        from . import owner

        if set(data) != {"topic"} or not isinstance(data["topic"], str):
            raise Error("Supply only the upstream review topic ID")
        return owner.request(service.store, action, data)
    if action in ("prepare", "propose", "retain", "assess", "upstream.review"):
        from .repairs import repair

        return repair(service.store, action, data)
    with service.store.transaction(role) as tx:
        if action == "terminate":
            run = tx.run(data["run"])
            if run["handled"] or run["worker"] in ("Technician", "RepairService"):
                raise Error("Choose an active project invocation")
            runs.cancel(tx, run, action)
            tx.event("run.terminate", run["project"], card=run["card"], run=run["id"])
        else:
            if action == "dependencies":
                fields = dependency_fields(tx, project, data, external=role == "GitHubManager")
                if role == "Technician":
                    return _wait_for_dependencies(tx, project, data["card"], fields)
                data = {"card": data["card"], **fields}
            if action == "priority":
                action, data = "edit", {"card": data["card"], "priority": data["priority"]}
            if (
                role == "GitHubManager"
                and action == "retry"
                and tx.card(data["card"], project)["phase"] != "blocked"
            ):
                raise Error("Operational recovery belongs to the Technician")
            return cards.command(tx, project, data["card"], action, data)
    return True


def _wait_for_dependencies(tx, project, card, fields):
    """A Technician may strengthen a Worker block, never clear unrelated prerequisites."""
    from . import cards

    row = tx.card(card, project)
    card = row["id"]
    if row["phase"] != "blocked" or not cards.current(row).get("worker") or row["links"].get("question"):
        raise Error("Choose a blocked Worker step without an operator question")
    targets = fields.get("dependencies", [])
    required = fields.get("require_closed", [])
    if not targets or not set(required).issubset(targets):
        raise Error("Supply dependencies and select require_closed from those prerequisites")
    previous = cards.board(tx, project)[card]
    cards.command(
        tx,
        project,
        card,
        "dependencies",
        dict(
            dependencies=previous["dependencies"] + targets,
            require_closed=previous["require_closed"] + required,
        ),
    )
    if not set(targets).intersection(cards.board(tx, project)[card]["waiting"]):
        raise Error("These prerequisites do not enforce a wait. Recheck the Worker block before retrying.")
    return cards.command(tx, project, card, "retry")
