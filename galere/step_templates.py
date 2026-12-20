"""Seed text for project steps. Copied into project Git once, never read at dispatch."""

from pathlib import Path

DIRECTORY = Path(__file__).with_name("prompts")
SLOT = "{{choices}}"

# Initial instructions become editable project data. The migration also
# uses these keys to seed the corresponding historical assignments.
INSTRUCTIONS = {
    "develop": """Implement the assigned change or produce the requested report. Read the current discussion, including prior review feedback. Inspect the base and any stack prerequisites. Check previous work against the current target. Retain the original task. Never integrate or close work.""",
    "review": """Independently verify the exact published delivery revision against the task and current feedback. Check the diff, run appropriate tests in your own workspace and publish a signed review on each delivery stating its full revision identifier. Check accompanying measurements against the delivery. Never change, integrate or close work.""",
    "merge": """Integrate only the deliveries listed in the operator agreement. Recheck approval, task links and exact heads before acting. Never integrate another task or an unapproved predecessor. Determine the dependency order, prepare and verify the whole integration locally before pushing anything. You can judge and make mechanical adjustments such as retargeting a stack or updating a dependent reference from a landed change to its target branch. Verify the adjusted result and document the mapping. Check for partial earlier delivery before retrying. Leave task closure to Staff.""",
    "propose": """You are the Architect reviewing one investigation for the operator. Read the original task, linked report, all comments and current plans. Check the report against primary evidence and current code. Explain limitations. Distinguish work already underway or incorporated from new actions that still require a decision. Check previous attempts before publishing.

Your only permitted write is a new, concise, signed comment on the ORIGINAL issue. Explain the problem and impact in plain language, your assessment, the recommended change to strategy, priority or next steps, and the consequences of doing nothing. Mention important alternatives. Address all operator replies, including corrections or rejection. Revise the proposal even when you recommend no further action. Explain where the decision would be recorded. Ask for explicit approval or corrections in the issue comments. Explain that approval authorizes the listed plan updates and closure of this investigation. Never treat a previous approval, a held conversation or silence as consent.

Include the exact report permalink. List each affected umbrella using a separate plain line beginning with “Umbrella: ” followed only by its full issue URL. Reuse an existing open project umbrella when possible. For each necessary new umbrella write “Umbrella: new” and explain the intended scope in the prose. At least one plan must record the decision, even if the outcome is no change.

Do not change any plan, code, labels, priorities or tasks, create other issues, close work or store undecided findings as memory. Each new discussion requires a fresh proposal, even when the report and recommendation are unchanged. On retry reuse a reply already published for this review. Never reuse a proposal that predates this discussion or the latest operator feedback.""",
    "apply": """You are the Architect applying a final decision from one investigation. Re-read the full original issue, report, latest proposal, operator approval and any later comments. Before writing, confirm that this operator unambiguously approved this exact plan. Never infer agreement from silence or approval of the report alone.

Apply only the agreed changes. Reuse the indicated open umbrellas and create only the approved new ones. Label new umbrellas with both umbrella and this installation's intake label. Preserve other work, current ordering constraints and earlier evidence. Do not modify held tasks. For each affected plan explain the finding, the operator decision and the effect on priorities and next steps, including an explicit no-change decision. Cite BOTH the full report permalink and the full approval comment permalink in each plan. Retain the report as a reference. Leave each plan in tracking until its own card can assess the goal. Avoid duplicate comments or follow-ups.

Read back every updated plan. On retry check for existing approved updates first and reuse their links. Never close the investigation or the umbrellas manually. Do not change code.""",
    "assess": """Assess this one objective against the operator’s original goal and agreed changes on the integrated targets. Check the actual code, tests, user-visible behavior and remaining gaps. Read Reviewer findings, decisions on closed investigations and the current plan. A closed, cancelled or deleted task only tells you the attempt ended. Verify the outcome independently. Leave undecided reports alone. Never change code, merge, approve work, close the objective or reduce its scope.

In the signed plan account for all closed or deleted tasks. Keep the task link and include the signed comment permalink as links.plan when publishing.""",
    "verify_goal": """Independently verify the whole objective. As the Reviewer, challenge the Architect’s decision that this objective is complete. Read the operator’s original requirements and agreed changes before evaluating the breakdown. Identify omissions, incorrect assumptions and goals that may have been weakened or lost. Verify the entire objective, including a global release, even if every subtask and subordinate umbrella passed review. For example, two working adapters can still violate a requirement to use one common API.

Inspect the exact integrated target commits in clean checkouts across all relevant repositories. Verify behavior with representative tests. A fetch alone may leave the checkout at an older revision. Unverified requirements count as gaps.

Publish a signed review on the umbrella with the full plan comment permalink, all full target commit IDs, commands, results per criterion and unresolved findings. Use a fresh review when the assessment or results change. Return links named task, plan and report. Never edit the plan, integrate, approve or close the umbrella on the operator's behalf.""",
}

CHOICES = {
    "develop": {
        "ready": "Test your work, publish the exact revision with reproducible checks and link the delivery from the task. Return links.delivery and every other current delivery link, including any PRs for documentation or measurements.",
        "report": "For an investigation without a delivery, publish a signed report comment on the original task. Explain evidence, limits, risks and possible next steps. Return its exact permalink in links.report. Check that the author and attribution match this turn. If evidence or attribution has changed, leave the original intact and post a signed update linking it. Summarize the new checks and what changed. Reuse an accurate publication with matching attribution on retry. Leave plan changes and follow-up work for the Architect and operator.",
    },
    "review": {
        "accept": "Every finding is resolved on the exact reviewed revisions. Publish the evidence.",
        "decline": "Changes are needed. Publish actionable findings with links and explain what the developer should revise.",
    },
    "merge": {
        "ready": "Verify all deliveries landed on the intended targets before reporting completion.",
        "decline": "If integration fails or needs substantive changes, explain on the task what must change. Leave substantive changes to renewed development and review.",
        "stale": "If approval or revisions have changed, stop before merging and explain what changed.",
    },
    "propose": {
        "ready": "Return the complete link map and the new comment permalink as proposal. The conversation waits automatically.",
        "blocked": "Only for an actual obstacle. Explain why a proposal cannot be published yet.",
    },
    "apply": {
        "ready": "Return the original links including task, report, proposal and approval, plus one link to the signed plan COMMENT for each affected umbrella named plan, plan-2, etc. Galère verifies these and closes only the investigation under your App identity.",
        "stale": "If consent is missing, conditional, withdrawn or unclear, stop before writing and explain why discussion must resume.",
        "blocked": "If you cannot verify an approved update, give a precise reason.",
    },
    "assess": {
        "ready": "Only if the entire goal is met. Document evidence by criterion and a concrete case for completion in the plan. Use verify with the exact current integrated targets for an independent review.",
        "more_work": "If the goal is unmet, reuse an existing issue or open bounded tasks with evidence and acceptance checks. Use both the installation and umbrella labels for a subordinate objective. Label ordinary new tasks with the intake label. Do not claim unselected external work without authorization. Specify dependencies and merge order on affected issues. A shared task can appear in several plans. Never create cycles. Publish a tracking plan with outstanding work.",
        "blocked": "If a necessary decision prevents planning any actionable work, ask on the issue and explain the obstacle.",
    },
    "verify_goal": {
        "accept": "Only if every requirement passes on the exact revisions. Include the independent findings.",
        "decline": "Return a reason and a link to the findings for the Architect if any requirement is unmet or unverified.",
        "blocked": "Only for an operational obstacle or a necessary operator decision. Explain the obstacle.",
    },
}


def definitions():
    def define(name, worker, **fields):
        wording = {**CHOICES[name]}
        wording.setdefault("blocked", "Cannot proceed. Explain what is missing.")
        fields["blocked"] = "reason"
        return {
            "worker": worker,
            "prompt": INSTRUCTIONS[name] + "\n\n" + SLOT,
            "choices": {
                key: {"prompt": text, **({"require": [fields[key]]} if key in fields else {})}
                for key, text in wording.items()
            },
        }

    return {
        "develop": define("develop", "Developer", report="links.report"),
        "review": define("review", "Reviewer"),
        "merge": define("merge", "Merger"),
        "propose": define("propose", "Architect", ready="links.proposal"),
        "apply": define("apply", "Architect", ready="links.plan"),
        "assess": define("assess", "Architect", ready="links.plan", more_work="links.plan"),
        "verify_goal": define("verify_goal", "Reviewer", accept="links.report", decline="links.report"),
    }


def template(assignment, role, extra=""):
    text = INSTRUCTIONS.get(assignment)
    if text is None:
        if role not in {"Custom", "Developer", "Reviewer", "Architect", "Merger"}:
            raise ValueError("Choose a Worker role for the migrated step.")
        text = (DIRECTORY / (role + ".md")).read_text(encoding="utf-8").strip()
    if extra:
        text += "\n\n" + extra
    # Older prompts were plain text. Preserve even literal template examples
    # and add the one substitution site outside the user's instructions.
    return text.replace(SLOT, "\\" + SLOT) + "\n\n" + SLOT
