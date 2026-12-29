"""Compose one local turn from explicit inputs, without reading history or running tools."""

import json
from dataclasses import dataclass

from . import logs, ollama_shell, prompt_templates


@dataclass
class Turn:
    messages: list
    tools: list
    followup: dict | None = None
    final_system: dict | None = None


def components(run, user, *, earlier=(), backend="http", secrets=()):
    """Return initial messages, native tools and the conditional next user message in order.

    For review, pass a synthetic run, a sample Worker prompt and sample earlier turns.
    No command output or transcript is needed to render even the last request.
    """
    ctx = run["context"]

    def message(role, text):
        return dict(role=role, content=logs.redact(text, secrets))

    def render(name, **values):
        return prompt_templates.project_text(ctx, name, **values)

    if not run["project"]:
        system = prompt_templates.local_system(ctx)
        return Turn([message("system", system), message("user", user)], [])

    shell = run["config"].get("ollama_shell")
    mode = "ollama_shell" if shell else "ollama_read_only"
    system = render("ollama_system") + " " + render(mode)
    if run["purpose"] == "dialogue":
        system += "\n" + render("ollama_dialogue")
    else:
        system += " " + render(mode + "_reply")
    if earlier:
        user = render("ollama_history", history=earlier, current=user)
    turn = Turn([message("system", system), message("user", user)], [])
    if not shell:
        return turn
    if not run["card"] and "planning" not in ctx:
        reply = render("ollama_reply", request=run["request"])
        followup = render("ollama_after_tool", reply=reply, task=run["config"]["cron_prompt"])
    else:
        turn.tools = [ollama_shell.tool(logs.redact(render("ollama_tool"), secrets))]
        if backend == "cpu":
            # The runner speaks ChatML. Inline the signature only while tools are enabled.
            signature = "\n".join(json.dumps(tool, ensure_ascii=False) for tool in turn.tools)
            turn.final_system = turn.messages[0]
            turn.messages[0] = message(
                "system", system + "\n\n" + render("ollama_cpu_tools", tools=signature)
            )
        followup = render("ollama_limit")
    turn.followup = message("user", followup)
    return turn
