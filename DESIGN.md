# Galère design

The operator sets project goals and decides when to accept the work. Workers use the project's own tools to deliver it. Galère maintains cards and runs the agreed process.

See [Setup](docs/SETUP.md) to use it, [Contracts](docs/CONTRACTS.md) for the implemented interfaces and [Verification](docs/VERIFICATION.md) for tested environments and remaining limitations. The [testing harness](docs/TESTING.md) explains how to replay scenarios and turn real incidents into regression tests.

## What survives a restart

Galère targets **Linux and macOS**. Each Worker uses Codex CLI, GitHub Copilot CLI or a local Ollama model. A project can mix harnesses. The Hermes gateway schedules work. Closing the WebApp has no effect on runs. Galère needs no permanent service of its own.

**A gateway restart must preserve an active Worker.** The current invocation can finish while the gateway is down. When the gateway returns, Galère reconciles outstanding runs before assigning new work. This applies to Workers running on cards and Workers running on a schedule.

| What the returning gateway finds | What Galère does |
|---|---|
| The Worker is still running | Reconnect to the same run and session. Count its occupied slot and restore the live view. |
| The Worker finished during the outage | Collect the saved result and apply it once. Preserve the actual start and finish times. |
| Codex explicitly rejected a card request | Stall the step and alert the operator without resending. A pushed change still needs a Developer handoff and independent review. |
| A card Worker has exited without a result | Ask that Worker to resend the latest result in the same session when available. Pause after a bounded number of attempts and refer the problem to the Technician. |
| Ownership is uncertain | Reconcile before sending another request. A disconnected viewer alone is insufficient evidence of failure. |
| The operator took control, parked, deleted or restarted a card | Respect the operator's action. A late reply cannot advance a superseded run. |

Recovery does not replay missed schedules. Surviving a gateway restart is distinct from surviving a machine reboot. After a reboot, recover from saved state and harness history where available.

## People, Staff and Workers

The operator manages Galère through the Hermes WebApp. Staff are Hermes profiles managed by Galère. Staff have access to the card API. Shared code handles scheduling, state transitions and health measurements.

| Staff member | Responsibility |
|---|---|
| GitHub Manager | Reconcile a project's repositories, turn eligible issues into cards, maintain dependencies, recognize operator decisions and record closure. The Manager preserves the scope set in the linked sources. |
| Project Manager | Help the operator configure the team, prompts, pipelines, schedules and labels in Forum or a Hermes profile conversation. May use project knowledge and execution history. Has no scheduled job in the first release. |
| Technician | Investigate blocked merges, record prerequisites reported by blocked Workers, recover stalled runs, terminate them if necessary and repair invalid card pipelines. Escalate only to the Repair Service. |
| Repair Service | Diagnose faults and test fixes. Save project and workflow repairs with the operator’s editing permissions. Keep evidence in Forum and project Git. Record code repairs in the repair notebook. |

Workers run through scripted calls to a harness. They receive instructions and named links, work directly with the project resources and return a result with links. They use familiar tools such as Git and `gh`. Galère starts and resumes Worker sessions with the full file and network access of the Hermes operating system account. Commands run without sandboxing or interactive approval. These settings apply only to Galère sessions. The operator’s approval for delivery is a separate workflow decision. Requirements, technical discussions, findings and deliverables stay in the external sources. The card engine treats issues, pull requests and repositories as links whose meaning belongs to the project.

The **Architect** reads the project and the operator's priorities and proposes work through issues. The **Developer** implements a change or produces a report. The **Reviewer** independently checks the PR revision and supporting evidence. The **Architect** reviews reports without a PR. The built-in [merge queue](docs/CARDS.md#merge-queues) integrates approved changes without a model. The Architect checks integrations and opens or reuses issues for regressions and partial merges. The Reviewer independently challenges the Architect’s completion claims at every level. Workers may open issues as needed. Projects can define additional named Workers.

## Strategic and tactical planning

The operator supplies direction, scope, constraints and explicit ordering. The Architect derives goals and intermediate objectives, maintains a source-backed model of the project and controls technical priorities. Each umbrella is a living strategy with a ranked tactical checklist, evidence for every criterion and the next decisions. The Architect checks integrated revisions and investigation results even after individual tasks close. It creates or updates work for verified gaps and leaves genuine product decisions to the operator.

One project-wide planning pass handles all active objectives. Daily planning and changes in evidence or queue availability can trigger a pass under the same Worker limits. Unchanged idle boards do not repeatedly invoke an agent. The Manager mirrors source order without making strategic judgments. The card engine treats plan membership as an ordered set of links, independent of prerequisite edges. Waiting reserves no slot.

Each umbrella is a card with its own goal and changing list of required tasks. An empty list or the closure or deletion of the last member triggers assessment even with the schedule off. An open task can belong to several umbrellas and inherits the highest priority. Membership can span repositories and nest other goals. Blocked, parked and unknown tasks stay open. Only a current assessment advances to an independent Reviewer. The Reviewer checks the whole integrated objective, including requirements missed by the breakdown. Passing every child review cannot prove the parent goal. Findings and changed scope return to the Architect. Explicit agreement to close this goal follows independent acceptance.

## Cards and pipelines

A card holds administrative state, named links, priority, dependencies and its execution history. Each project can define multiple pipelines as state machines in Git. Each step runs a Worker, waits for a verified decision or performs a built-in operation. A result has one configured destination. Workflow → Operations holds reusable definitions. Each pairs a Worker with its own prompt, named choices and a separate instruction and required fields for each choice. The Pipelines tab places definitions and routes their outcomes. Each choice can declare a publication. The operation sets the reply format. For a choice requiring only a reason and no publication, a placement with a resolution wait also allows the Worker to request a quiet host. The adapter verifies the source, authorship and freshness of publications before a transition. Workers evaluate their content. The only built-in checks in the supplied workflow wait for subtasks and close the card. Queued cards follow the latest workflow. Automatic routing re-evaluates the original intake labels when settings change. An operator can select a pipeline by name. The first reservation captures every reachable pipeline, its operations, Worker settings, instructions and visit limit. Acceptance of an initial operator decision also fixes the definition. Retries and transfers share the saved workflow. Each turn uses live authorization, evidence, project memory and machine limits.

1. For each card start the scheduler draws an eligible project with probability proportional to its project priority. It selects eligible cards by effective priority within that project. Prerequisites inherit urgency from the work they hold up. The engine rejects dependency cycles.
2. Galère validates the exact result contract with JSON Schema and separately checks external evidence. It feeds invalid replies back to the same session, records the problem and tracks corrections. A provider outage preserves the answer for later verification. In `develop` a review requesting changes returns work to the Developer. Missing replies follow the recovery rule above. A missing Worker invalidates the affected pipeline until repaired.
3. The default loop limit pauses a card before the fourth automatic visit to the same position. A Worker can report a block. When the block involves another issue, the Worker describes it in the external discussion. The GitHub Manager derives the dependency from issue and PR discussions and can record it at intake. The Technician can also add prerequisites from a blocked Worker’s reason and retry the step into a dependency wait in one transaction. Workers and Staff share a convention for reporting prerequisites. The Manager can also interpret ordinary language.
4. The Manager reconciles dependencies from outside the pipeline. The engine checks them at the relevant transition. A Worker can finish successfully while the card still has to wait. Work normally proceeds on a stack before its predecessors land. If the task requires an integrated result, the Manager records which prerequisites must close before work starts. The engine waits without assigning a Worker.
5. The GitHub Manager confirms **operator agreement to close** the work. Independent review alone is insufficient. A PR approval or a clear issue comment can express agreement. A Developer report without a PR takes the following branch.

A structured quiet host wait releases the slot and preserves the captured step, session, links and reason. The scheduler samples CPU use outside SQLite and checks the current card and admission limits again before reserving a turn. Polls cost no visits. Resumed turns count toward the loop limit. Measurements still need independent validation under the task’s original conditions.

### Report discussions

The default `report` result hands the same card to `report`. Its first step calls the configured Architect. The Architect checks the evidence and posts a concise assessment on the original issue. It explains the impact, work already underway, proposed changes and affected umbrellas. An explicit no-change decision also belongs in the plan. Scheduled assessment leaves undecided findings out of its work.

The operator and Architect discuss the proposal in issue comments. The Manager forwards questions, rejection and corrections to the same Architect session. It records clear approval of the latest proposal from the operator account. The Architect creates or updates the agreed umbrellas, explains the decision and returns links to the signed updates. It owns the judgment that all agreed changes are complete. Its supervisor verifies each linked publication and the continuing agreement before closing the investigation. The original issue, plan and follow-up tasks have independent completion criteria. A report that accompanies a PR stays on the regular code path.

The Manager and operator have equal authority to edit cards. The external source governs reconciliation and may undo unsupported local changes. Deliberate operator holds remain in effect.

### Sessions and operator controls

Each Worker has separate local checkouts in the card scratch directory and a persistent session for each card. Every new scheduled invocation starts a fresh session with the Worker's project memory. Reconnecting to an existing invocation continues its current session. Operators can follow a session and, where supported, take exclusive control to converse with the Worker. A conversation freezes automatic progression until the operator explicitly returns the card to the workflow.

| WebApp action | Effect |
|---|---|
| View | Observe the session without changing ownership or routing. |
| Copy command | Copy the [terminal command](docs/CARDS.md#connect-in-a-terminal) for that Worker and card. Running it with `--take` holds the card, waits for the current turn to finish and resumes the Worker’s saved conversation in a terminal. |
| Take control | Hold the same card for WebApp messages. Only one conversation can use the card at a time. |
| Return to workflow | Release the hold after exiting the CLI and finishing or discarding queued messages. The terminal equivalent is `--release`. |
| Park | Retain the card to prevent duplicate intake. Release resources and clean up its directories. |
| Unpark | Recreate clean directories and resume retained harness history when available. |
| Delete | Remove the card. A still-eligible source can produce a new card with fresh context. |
| Restart Card | Stop active runs, clear session associations and save the old local checkouts for recovery. Clear progress, intermediate results and retries. Requeue at the pipeline entry by default or at a selected step that can start without prior evidence. Capture current definitions when the new generation starts. |

**Restart Card** preserves card identity, external links, dependencies, execution history, statistics and project memory. Old harness transcripts may remain under harness retention rules. Galère never resumes those sessions after this action. External work stays in place. There is no separate per-Worker reset.

Apply prompt, model, effort and identity changes on the next invocation. Reuse the session where supported. Changing harness requires a fresh session and can retain the local checkouts.

## GitHub project conventions

One GitHub Manager covers all repositories in a project. A project specifies its repositories, target branches, operator account, intake label and default task and umbrella pipelines. The default setup should let an operator start with one existing repository and one GitHub App. Setup instructions must cover creating and installing the App, configuring its access and verifying its identity. Multiple Apps and repository-specific identities are optional. The operator must be distinguishable from automation.

- **Intake.** Each installation creates one card per eligible issue. The label selects open issues for intake. A second required repository label, `umbrella`, selects the `umbrella` pipeline for long-lived goals. Removing labels leaves existing cards intact. A closed issue needs reopening before intake. By default, issues from outside contributors require explicit operator authorization. Project prompts may adjust this policy.
- **Communication.** The Manager recognizes operator instructions by account. It handles messages addressed to it and routes other operator feedback to the appropriate Worker. Workers and Staff can supply evidence about work and dependencies. Only the operator can authorize closure.
- **Attribution.** A Worker publishes under its configured identity and signs with its name, prompt version, harness, model and reasoning level. A shared App works even when several Workers use it.
- **Stacked changes.** A later change may be developed on top of an earlier one. Approval in the middle of a stack does not authorize merging its predecessors. The pipeline waits for outstanding prerequisites.
- **Coordinated delivery.** The scheduler reserves every destination of an approved card together. A single queue owns publication for each repository and branch across the installation. Prepare the whole set locally, update stacked PR bases after their predecessors land and verify each publication. Rebuild declared generated files using commands saved by the operator or Repair Service. Send source conflicts and failed checks back through development and review. Require fresh approval unless the Reviewer verifies a trivial conflict resolution and explicitly keeps the operator’s original decision. Reconcile partial deliveries after an interruption.
- **Closure.** The Manager confirms operator agreement and delivery. Installations close issues independently. Use ordinary references to avoid premature GitHub closure. The Manager closes verified deliveries and objectives. The Architect closes investigations after recording the approved decision in the plans.

## Scheduling and health

Each project has its own Worker slots. An optional installation limit caps simultaneous Workers across all projects and standalone Ollama tasks. Scheduled Workers consume slots. Staff do not. Project priorities never compete in one global queue. Machine-wide CPU, available memory and disk checks can prevent new starts even with slots free. Eligible card work proceeds automatically when resources permit.

Skip a scheduled occurrence if its previous run is active or the new run cannot start. Record the reason and keep no backlog. Scripted health checks count missed runs across services. Sustained misses trigger repair even if each individual service looks healthy. The Technician handles routine recovery and invokes the Repair Service when necessary.

## Project configuration and data

**Workflow** combines Team, Operations, Pipelines and Schedules in `workflow.yaml`. **Project** keeps repositories, identity mappings, limits, labels, project guidance and backup in `project.yaml`. Each set of forms shares a draft with its exact YAML tab. Each file has an independent installed template and a last accepted base in project Git. A local three-way merge can be reviewed or discarded. Conflict markers prevent saving. Repair Service can suggest replacements for conflict blocks. Only an explicit save activates them.

Apply project instructions over the base prompts. Keep GitHub conventions in the project layer. Each invocation records its prompt version, harness, model, effort and identity. **Runs** lists actual turns and skipped occurrences, with detailed events in the journal. **Stats** summarizes time windows. **Settings** groups system automation, shared Staff profiles, repair decisions, browser preferences, plugin updates and links to review each project’s templates.

| Location | Contents |
|---|---|
| Project Git | Automatically committed configuration and memory for each project and Worker pair. |
| Local plugin data | Cards, execution records, statistics, Forum topics, Staff memory and repair records. |
| Hermes secret management | Credentials required by the plugin. Project Git contains references only. |
| Harness | Conversation history and session identifiers used to resume work. |

With an optional remote, back up the active configuration on a dedicated branch and merge updates from the configured base branch. On conflict, report the problem and continue with the last working configuration.

Start with simple, inspectable Worker memory in project Git. Keep the mechanism replaceable. The Repair Service owns proposals to improve base prompts. The Project Manager helps the operator edit project overrides.

- **Pause** prevents new dispatches and scheduled work. Running Workers can finish.
- **Resume** restores scheduling. The next GitHub Manager pass reconciles external changes.
- **Remove** releases local resources and unregisters the project's managed profiles. External repositories remain untouched.
- **Reinstall** restores backed-up configuration and memory from GitHub. Normal intake reconstructs cards from eligible sources. Local history, statistics and holds such as parking cannot be reconstructed this way. There is no dedicated import or export.

A routine plugin update preserves local data. The Repair Service owns each repair from diagnosis through verification. It can install a tested local patch for one upstream revision and records its evidence outside the checkout. The WebApp and native updates use the Hermes installer. Each new revision runs independently of previous repairs. Repair Service closes verified upstream fixes, retests and adapts reproducible regressions and postpones uncertain fixes until another incident. Only explicit confirmation can publish an issue and PR. Preserve a route back to a known working version. The catalog installation stays pinned until the operator changes it through Hermes.

## WebApp

**Overview** shows project progress, outstanding decisions and operator conversations. **Cards** is the working table, with pipeline progress, editing, dependencies, session access and lifecycle controls. **Runs** includes the event journal. **Workflow** and **Project** edit project configuration.

**Forum** is the local communication channel between Staff and the operator. Each topic has participants, ordered messages and optional links to a project, card, run, source or repair. A Staff profile can create a topic and can only see topics it participates in. A mention adds a participant and requests attention. The operator can follow all topics and join one. A participant can close the conversation. The Technician describes incidents to the Repair Service here. The GitHub Manager asks administrative questions here. Delivery decisions still require source evidence.

**Stats** opens on a project timeline and can include all projects grouped by project. Time runs horizontally. Each card and each cron job has one lane. Forum turns have their own lanes by Staff role. Blocks show actual agent runs. Waiting periods, skipped jobs and refused launches have distinct markings. Align slot usage and machine health with the same time axis, including periods with no Workers. Show missing measurements as gaps. Selecting a run reveals its outcome and historical configuration.

Other views cover resource pressure, agent usage and cost where reported, time working versus waiting, review iterations, retries and missed schedules. Keep card history until explicit deletion and retain execution summaries and aggregate statistics indefinitely. Detailed logs and fine-grained resource measurements default to 30 days. Configurable installation-wide age and disk limits remove the oldest details first.

## Testing Galère

Run the real card engine, scheduler, persistence, recovery and reporting against a simulated environment. A scenario controls time, external observations, agent replies and interruptions. It checks the resulting actions, including actions that must never happen. The same inputs must give the same ordered observations on every run.

The [scenario library](docs/TESTING.md#starter-scenarios) includes examples adapted from earlier incidents. The Repair Service can reduce a failure to a local scenario, show it fails before a fix and passes afterwards, and keep it with the repair. Sharing a scenario upstream requires a separate review of its contents.

## Later work

The [GitHub intake investigation](docs/investigations/github-intake/README.md) examines which decisions Galère can verify mechanically and when the GitHub Manager still needs to interpret operator instructions.

Claude, Hermes as a Worker harness, Forgejo, a Tester role, machine-exclusive performance runs, automated Project Manager experiments, richer memory retrieval and self-analysis, direct dispatch by bot mention, a dedicated CLI, messaging notifications and native backup of local data are outside the current scope.
