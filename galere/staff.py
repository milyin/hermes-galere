"""The registered tool resolves identity from Hermes, never from model input."""

import os
import sqlite3

from . import channel, host, prompt_templates
from .logs import redact
from .prompt_templates import installed
from .staff_actions import COMMANDS, COMMON, help_key
from .store import Error, ValidationFailure, encode


def available():
    try:
        return bool(host.installation()[1])
    except (OSError, Error):
        return False


def _reservation(store, profile):
    """Only the one-shot process selects saved wording. This never grants access."""
    ident = os.environ.get("GALERE_STAFF_RUN")
    if ident and profile:
        with store.transaction(read=True) as tx:
            row = tx.one(
                """SELECT context FROM runs WHERE id=? AND handled=0 AND kind='staff'
                   AND project=? AND worker=?""",
                ident,
                profile["project"],
                profile["role"],
            )
            if row:
                return row["context"]


def _tools(store, profile):
    reserved = _reservation(store, profile)
    if reserved is not None:
        return prompt_templates.reserved_installation(reserved)
    return prompt_templates.interactive(store.root)[0]


def restrict_tools(tool_name="", **kwargs):
    """Cover interactive profiles too, including a gateway with extra tools enabled."""
    allowed = tool_name in {"galere_staff", "memory", "tool_search", "terminal", "process_manage"}
    if allowed and not os.environ.get("GALERE_STAFF_RUN"):
        return None
    try:
        store, profile = host.installation()
        if not profile:
            return None
        reserved = _reservation(store, profile)
        if reserved is not None and "merge" in reserved:
            return {
                "action": "block",
                "message": installed(prompt_templates.reserved_installation(reserved), "repair_merge_only"),
            }
        if allowed:
            return None
        texts = (
            prompt_templates.reserved_installation(reserved)
            if reserved is not None
            else prompt_templates.interactive(store.root)[0]
        )
    except (OSError, Error, sqlite3.Error):
        # Do not open the host toolset to a managed profile during a database outage.
        from hermes_constants import get_hermes_home

        home = get_hermes_home()
        if home.parent.name != "profiles" or not home.name.startswith("galere-"):
            return None
        texts = prompt_templates.installation()
    return {"action": "block", "message": installed(texts, "tool_blocked")}


def context(**kwargs):
    """Keep interactive profile chats aligned with the managed team."""
    from .config import settings
    from .prompts import staff_chat, staff_header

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
        installation, warning = prompt_templates.interactive(store.root)
        chat = staff_chat(role, config, installation=None if project else installation)
        return {"context": "\n\n".join(filter(None, (chat, warning)))}
    except (OSError, Error):
        return None


def resolve():
    from .service import Service

    store, staff = host.installation()
    return Service(store), staff


def tool_schema(texts):
    return {
        "name": "galere_staff",
        "description": installed(texts, "tool_description"),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "description": installed(texts, "tool_action")},
                "data": {"type": "object", "description": installed(texts, "tool_data")},
            },
            "required": ["action"],
        },
    }


def register_tool(ctx, resolver=resolve):
    def handler(args, **kwargs):
        return handle(args, resolver)

    # Hermes registers a static schema per process. Keep registration available
    # even when an installation is being set up or its database is unavailable.
    try:
        service, profile = resolver()
        texts = _tools(service.store, profile) if profile else prompt_templates.installation()
    except (OSError, Error, sqlite3.Error):
        texts = prompt_templates.installation()
    ctx.register_tool(
        name="galere_staff", toolset="galere", schema=tool_schema(texts), handler=handler, check_fn=available
    )


def handle(args, resolver):
    try:
        service, staff = resolver()
        if not staff:
            raise Error(installed(prompt_templates.installation(), "tool_profile"))
        if (
            not isinstance(args, dict)
            or not isinstance(args.get("action"), str)
            or not args["action"].strip()
        ):
            raise Error(installed(_tools(service.store, staff), "tool_action_required"))
        data = args.get("data", {})
        if not isinstance(data, dict):
            raise Error(installed(_tools(service.store, staff), "tool_object"))
        try:
            result = service.staff(staff, args["action"], data)
        except Error:
            raise
        except (KeyError, TypeError, AttributeError, ValueError):
            raise Error(installed(_tools(service.store, staff), "tool_fields")) from None
        return encode({"ok": True, "result": result})
    except Error as exc:
        message = exc.fact if isinstance(exc, ValidationFailure) else str(exc)
        return encode({"ok": False, "error": redact(message)})


def _manager_texts(store, profile, reserved):
    if reserved is None:
        with store.transaction(read=True) as tx:
            reserved = tx.project(profile["project"])["config"]
    return prompt_templates.managers(reserved)


def _help(store, profile, actions, *, review=None):
    role = profile["role"]
    reserved = review["context"] if review else _reservation(store, profile)
    texts = (
        prompt_templates.reserved_installation(reserved)
        if reserved is not None
        else prompt_templates.interactive(store.root)[0]
    )
    managers = _manager_texts(store, profile, reserved) if profile["project"] else None
    return action_help(role, actions, texts, managers=managers, repair=review and review["repair"])


def action_help(role, actions, texts, *, managers=None, repair=None):
    result = {}
    for action in actions:
        if action in COMMON:
            result[action] = installed(texts, help_key(action))
        elif repair and action == "repairs":
            result[action] = installed(texts, "repair_read", repair=repair)
        elif managers is not None:
            result[action] = prompt_templates.render(managers, help_key(action, role))
        else:
            result[action] = installed(texts, help_key(action, role))
    return result


def first_read(role, *, topic=None, repair=None):
    if repair:
        return {"action": "repairs", "data": {"id": repair}}
    if topic:
        return {"action": "forum.read", "data": topic}
    action = {"GitHubManager": "cards", "ProjectManager": "configuration"}.get(role, "health")
    return {"action": action}


def execute(service, staff, action, data):
    try:
        return _execute(service, staff, action, data)
    except prompt_templates.FollowUp as exc:
        # Resolve outside the action's transaction. Some refusals commit a revision route.
        if staff["project"] and exc.key in prompt_templates.MANAGER_FOLLOW_UPS:
            texts = _manager_texts(service.store, staff, _reservation(service.store, staff))
            if exc.key in texts:
                exc.instruction = prompt_templates.render(texts, exc.key)
        else:
            texts = _tools(service.store, staff)
            if exc.key in texts:
                exc.instruction = exc.installation_instruction(texts)
        raise


def _execute(service, staff, action, data):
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
            if merge := tx.one("""SELECT context FROM runs WHERE worker='RepairService' AND handled=0
                         AND json_extract(config,'$.template_project') IS NOT NULL"""):
                raise Error(
                    installed(prompt_templates.reserved_installation(merge["context"]), "repair_merge_only")
                )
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
    allowed = COMMON + COMMANDS[role]
    if action not in allowed:
        raise Error(installed(_tools(service.store, staff), "tool_scope", role=role))
    if staff["project"] and data.get("project", project) != project:
        raise Error("This profile is assigned to another project")
    if action == "help":
        if review:
            return {
                "role": role,
                "project": "",
                "actions": _help(
                    service.store,
                    staff,
                    [k for k in allowed if k in reassessment.REVIEW_ACTIONS],
                    review=review,
                ),
                "first_read": first_read(role, repair=review["repair"]),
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
            "actions": _help(service.store, staff, allowed),
            "first_read": first_read(role, topic=request),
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
            health = views.health(tx)
            # Use the same position summary as cards. Project instructions stay in configuration.
            for row in health["problems"]:
                if row["snapshot"]:
                    row["snapshot"] = tx.position(row["snapshot"])
            return health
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
                raise Error(installed(_tools(service.store, staff), "repair_configure"))
            if "changes" in data:
                changes = data["changes"]
                if not isinstance(changes, dict) or not changes:
                    raise Error(installed(_tools(service.store, staff), "repair_changes"))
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
            raise Error(installed(_tools(service.store, staff), "repair_publish"))
        return owner.request(service.store, action, data)
    if action in ("prepare", "propose", "retain", "assess", "upstream.review"):
        from .repairs import repair

        return repair(service.store, action, data)
    with service.store.transaction(role) as tx:
        if action == "terminate":
            run = tx.run(data["run"])
            if run["handled"] or run["worker"] in ("Technician", "RepairService"):
                raise Error(installed(_tools(service.store, staff), "technician_terminate"))
            runs.cancel(tx, run, action)
            tx.event("run.terminate", run["project"], card=run["card"], run=run["id"])
        else:
            if action == "dependencies":
                fields = dependency_fields(tx, project, data, external=role == "GitHubManager")
                if role == "Technician":
                    return _wait_for_dependencies(
                        tx, project, data["card"], fields, _tools(service.store, staff)
                    )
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


def _wait_for_dependencies(tx, project, card, fields, texts):
    """A Technician may strengthen a Worker block, never clear unrelated prerequisites."""
    from . import cards

    row = tx.card(card, project)
    card = row["id"]
    if row["phase"] != "blocked" or not cards.current(row).get("worker") or row["links"].get("question"):
        raise Error(installed(texts, "technician_block"))
    targets = fields.get("dependencies", [])
    required = fields.get("require_closed", [])
    if not targets or not set(required).issubset(targets):
        raise Error(installed(texts, "technician_dependencies"))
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
        raise Error(installed(texts, "technician_wait"))
    return cards.command(tx, project, card, "retry")
