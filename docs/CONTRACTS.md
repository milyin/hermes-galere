# Runtime contracts

[Operator setup](SETUP.md) · [Design](../DESIGN.md) · [Regression tests](TESTING.md)

## Ownership and persistence

A Galère installation belongs to one default Hermes home. It uses `plugin_data_dir("galere")` under that owner. Managed Staff profiles resolve the same store using their registered profile names. Unregistered secondary profiles cannot join it. The operator uses authenticated Hermes WebApp routes. A Staff tool resolves the actual Hermes profile on each call and checks that registration again at execution. The profile's role and project cannot be chosen by the model.

| Identifier | Lifetime |
|---|---|
| Project ID | Local project. Restoring from a backup creates a new paused project. |
| Card name | An editable, installation-wide reference to one card. Galère resolves it to the permanent ID before storing relationships. |
| Card ID | One administrative record. The GitHub adapter reserves one canonical issue URL per project until deletion. |
| Generation | Pipeline execution on that card. Starts at 1. Restart or explicit conversion to an umbrella increments it. |
| Snapshot | Origin, active pipeline, cursor, revision and complete reachable workflow. Created with the first reservation, or on acceptance of an initial operator decision. A Technician can explicitly repair an interrupted snapshot. |
| Session ID | One card, generation, Worker and harness. The chosen CLI stores the associated conversation. Scheduled Workers get a new session each time. |
| Run ID | A reservation and its result. A new supervisor can verify a stored reply on the same run after a provider outage. |
| Request ID | Correlates a reservation with the expected reply. Card resends get a new request ID. Scheduled corrections reuse the request. |
| Turn ID | Identifies the actual Worker turn. Recorded after the harness accepts the request. |
| Occurrence | Project, job name and UTC due time, including skipped starts. |
| Revision | Git commit of the versioned project configuration used by a run. Memory commits alone leave the active configuration revision unchanged. |

SQLite serializes changes with short transactions. A partial unique index allows one uncollected run per card. A reservation counts against slots before process launch. A supervisor must successfully claim the reservation before running tools. The first terminal result is durable in `completions`. Park, Restart, Delete and termination by the operator or Technician check for that result in the same write transaction that records cancellation. If a result is awaiting collection, Galère rejects the request before changing the card or scheduling cleanup. Collection applies the corresponding transition, marks the run handled and removes the completion together. A delayed or duplicate reply cannot advance a card a second time. External publication still requires read-back on retry.

A successful Ollama supervisor records surviving shell groups with the reply. Collection retains their project and card ownership across scheduler restarts. Park, Restart and Delete check the card’s groups in the cancellation transaction. Project removal checks all groups, including scheduled jobs. A live group or an inconclusive check defers the action. Older records with only a project ID protect every card in that project until the group exits. These checks cover recorded commands that stay in their original shell group.

**Storage versions.** `galere.sqlite3` uses SQLite `user_version` 5. Galère initializes empty databases and rejects unsupported versions. The runtime project format has its own `version: 3` and strict typed fields in [config.py](../galere/config.py). Keep a consistent data backup with its matching code before changing versions.

- `GALERE_GITHUB_KEYS` belongs to the default Hermes profile. The authenticated `POST /github-key` route and `hermes galere-import-key` import a single RSA PEM per App ID. Replacing a different key requires confirmation. Neither the file path nor the key enters project actions, Staff requests, Git or SQLite.
- `projects/<id>/configuration` contains `project.yaml`, `workflow.yaml`, their last accepted templates under `.galere/templates/` and Worker notes under `memory/`. The Git branch `galere-active` is local. The optional backup branch is push-only during operation. The configured base branch supplies reviewed upstream changes. Restore explicitly reads the backup. A merge error leaves the last working document active.
- `work/cards/<card>/<Worker>` and `work/jobs/<run>` contain separate checkouts. A project's optional [project scratch directory](CONFIGURATION.md#project-scratch-directory) replaces `work` for cards only. Galère records the folder at first reservation and retains it through cleanup. Each CLI manages its own session history. Staff use Hermes profile memory.
- A verified `review` or `findings` result can preserve selected local files. During collection Galère renames the reviewing Worker’s `.review-evidence-<request>` folder to `cards/<card>.evidence-<request>` under the bound project scratch directory. The request identifies one selection across collection retries. The `workspace.evidence` event records the relative folder, Worker, file count and byte total. The usual clean directory check runs after the move and again at any later approval gate.
- `detail/<run>.jsonl` holds a filtered transcript of commands, completion messages, errors and operator conversation. New non-dialogue runs also log the redacted prompt, except for template merge proposals. Logs and resource samples share an age and space budget, initially 30 days and 512 MiB. Active logs are protected. Administrative events, execution summaries, costs where reported and timestamps survive pruning. Treat local data, CLI histories and backups as sensitive.
- `repairs/<id>/candidate` and `repair.patch` are local proposals. Changing versions triggers assessment of existing records by the Repair Service. No patch is auto-installed.

## Pipeline definitions

The Git file `workflow.yaml` stores `operations` and `pipelines`. See the [YAML example](CONFIGURATION.md#step-and-placement). The version 3 runtime and API call the Worker definitions `steps`. [The file adapter](../galere/documents.py) translates selectors and moves App assignments to `project.yaml`. Each Worker operation has a named `worker`, a `prompt` containing one literal `{{choices}}` slot, and `choices`. Each choice supplies its own `prompt`, an optional [`publish` value](#built-in-operations) and optional extra `require` fields. Only the operation prompt expands the slot. The renderer copies choice text verbatim. See [steps.py](../galere/steps.py).

Each pipeline declares an `entry`, a map of `states` and an input of `task` (default), `report` or `objective`. A position has a unique name within the pipeline and exactly one selector.

- `operation` (`step` in the runtime API) names a reusable Worker operation. Keys in `on` match the choices exactly. The same step can occupy multiple positions with different destinations, `stackable` and `requires_closed` settings.
- `wait` selects a verified decision. Delivery uses `approve`, `approve_local` for a result without integration, or `revise`. Proposal and objective decisions use `approve`, `revise` and `stale`. The adapter verifies the subject, identity, revisions and currency of a decision.
- `check` (`operation` in the runtime API) selects a supplied [check](#built-in-operations). Its complete result set must be present.

Each `on` value has exactly one destination. Use `{"to":"review"}`, `{"pipeline":"report"}`, `{"wait":"resolution"}` to retry the same Worker after a block, `{"wait":"event"}` for a pending operation, or `{"complete":true}` after a successful close. Transfers retain the same card, generation, links, sessions and dependencies. A choice with a publication needs a destination. Use a separate choice without a publication to wait for resolution. A task choice declaring `publish: report` transfers the card to a report pipeline. All other transfers preserve the input type. The `ready` result of `check: merge` and a successful `publish: plan` lead directly to `check: close`.

The validator checks names, reference targets, reachability, input compatibility and cycles of immediate operations. It traces the evidence needed on every path to integration, plan application, independent goal review and closure. An assessment and its independent review require different Workers. The same App may serve both. A configured result never grants repository permissions by itself.

The editor can rename a shared operation or choice and update all placements in the same revision. Every choice needs a destination at every use. Removing the last use and the operation together is valid. These rules cover WebApp, Staff, raw configuration and Git sync.

A queued card stores a routing selection and a provisional position. Saving configuration updates automatic selections from the task or umbrella default. Explicit selections keep their name. Scripted waits can advance while capacity is unavailable. Their position is still a preview. Restart discards the previous snapshot and queues a fresh generation. A revision request at a queued decision replaces the starting step with the revision destination, so saving settings before dispatch keeps the request in effect.

The transaction reserving the first turn captures the reachable pipelines, their operations, all referenced Workers, project instructions, selected base prompts, conditional templates and `loop_limit`. If a custom flow begins with a verified decision, acceptance fixes the workflow before consuming the decision. SQL stores one immutable definition per project and content revision. The card stores a reference, Git version and individual position. Each transition updates that position. Existing version 2 graphs keep their inline instructions, assignment and results.

`pipeline.captured` records the chosen revision. `pipeline.transition` records the generation, active pipeline, step, revision, result and destination. The board shows this position alongside the current run, last recorded outcome, holds and unmet prerequisites. Editing project Git changes future captures. Retrying, resuming, transferring or taking control retains the original Worker settings. `card.repair` can explicitly replace an interrupted graph.

The visit counter persists across gateway restarts and transfers. It counts each pipeline position separately. The default allows three automatic visits. Before a fourth dispatch, the scheduler sets `stalled`, emits `pipeline.loop` with the recent route and requests Technician triage. Reply corrections have a separate budget. New decisions, a wait for unfinished subtasks or an explicit retry can start another count. Target changes during umbrella review, a hold on another card and repeated reads of the same approval preserve the count.

### Adding a conditional instruction

Keep the existing `base_prompts` keys stable. The project resource for conditional prose is `prompt_templates` in [workflow.yaml](../galere/templates/workflow.yaml). The map enters the content revision and the run context. No App aliases, repository settings, runtime examples or permissions belong in that map.

1. For a wording change, edit the named block. For new names, add a workflow format in [prompt_templates.py](../galere/prompt_templates.py) with the previous names and their unchanged slots plus the new entries. Bump the workflow YAML version. Each format has a distinct key set so the runtime can recover the format from a saved map. Preserve old schemas. Give an incompatible slot change a new name. The Team form lists the saved map and uses the catalog for slot hints. The Git update checker compares each name independently.
2. Decide what older versions actually said. Keep a versioned resource under [prompts](../galere/prompts/) for earlier code-supplied prose, or omit a genuinely new instruction. Resolve historical text from saved facts and fixed versions only. Cover old project files, accepted bases, card definitions and uncollected contexts. The [quiet-host upgrade](CONFIGURATION.md#upgrading-an-existing-workflow) illustrates both outcomes.
3. Select conditions in code and pass only declared runtime facts to `prompt_templates.render(texts, name, values)`. It copies strings literally and uses compact JSON for structured data. It never evaluates expressions or parses inserted text again. Share the same composition function between dispatch and preview. For example, both call `steps.render(template, contract, texts)` with a contract computed by [protocol.py](../galere/protocol.py). A standalone definition has no routes. A placement preview and dispatch can check the actual route.
4. For installation text, declare slots in `INSTALLATION`, provide a separately versioned resource such as [forum-v1.md](../galere/prompts/forum-v1.md) and load it in `installation()`. Use the installation schema when rendering. Preserve older resources for compatibility. Reserve the selected text with the turn and keep installation resources outside project Git. The [historical fallback](../galere/prompt_templates.py) reads the archived roles and Forum version 1 directly. Keep these files unchanged when releasing new defaults.
5. Exercise the [document](../tests/test_documents.py) and [reservation](../tests/test_dispatch.py) tests, compare an edited preview with a simulated turn, and rebuild the dashboard and desktop bundle. Keep validation, routing, access checks and sensitive runtime data in code.

The [Staff tool](../galere/staff.py) selects action names from [code](../galere/staff_actions.py). Manager action descriptions live in the workflow. Shared descriptions and service actions use [installation resources](CONFIGURATION.md#installation-staff-and-shared-tools). Keep `staff-v1.yaml` fixed for old reservations and select a new filename in `STAFF_FILE` for the next version. The run context stores the selected templates, never a pointer to live overrides. An old reassessment already stored its rendered request as the schedule prompt. Render it only at reservation.

The [Staff hook](../galere/staff.py) supplies current instructions to interactive chat. Galère marks a composed Staff message with its run ID and sets `GALERE_STAFF_RUN` in the one-shot Hermes process for calls without the original message. The hook skips additional instructions only for an outstanding Staff run matching the managed profile’s project and role. These identifiers do not grant permissions or select a profile.

### Reviewing a local turn

[Ollama components](../galere/ollama_prompts.py) take explicit inputs. Use a synthetic run with the selected template map, sample task and request ID. For projects, pass the output of `prompts.worker(run, "", directories, git_history=sample_commits)` as the user text. For standalone work use a sample task and the installation map in `context.installation_templates`. Pass sample earlier turns to `components(run, user, earlier=samples, backend=backend)` only when illustrating history. This renderer performs no transcript, checkout or model calls.

Read `messages` in order. HTTP offers `tools` separately. CPU includes their definitions in the first system message while calls are allowed. Show a placeholder for each assistant call and tool result. For a routine, `followup` immediately follows the single tool result. For native tools, remove the tools after the last command, substitute `final_system` if supplied and append `followup`. Read-only turns have neither tools nor a follow-up. The [fixture comparisons](../tests/test_ollama.py) check these components against both backends. Keep real transcripts, grants and command output out of review.

## Built-in operations

The supplied pipelines use two checks and three operator decisions. Each has fixed outcomes. Assign destinations in **Workflow → Pipelines**.

| Selector in `workflow.yaml` | What Galère checks | Results |
| --- | --- | --- |
| `check: subtasks` | Required links, local outcomes and last provider observations. An empty set passes. | `done`, `pending` |
| `check: close` | Current consent, prerequisites, publication identity, approved delivery or reviewed revisions when applicable. | `closed`, `pending`, `stale` |
| `wait: delivery` | Operator agreement on reviewed work. | `approve`, `approve_local`, `revise` |
| `wait: proposal` | The operator’s reply after the current signed proposal. | `approve`, `revise`, `stale` |
| `wait: objective` | Operator agreement on the independently reviewed goal. | `approve`, `revise`, `stale` |

### Worker publications

**Workflow → Operations → GitHub publication** sets `publish` on a choice. Omit it for an ordinary reply. The value describes the output independently of the choice name and destination. The same definition supplies the required links in the prompt, JSON Schema and preview. A Worker can offer several choices for the same publication, or both a delivery and an investigation report. Use separate operations for publications with different duties, such as a proposal and its application after approval.

| `publish` | Input | Worker responsibility | Automatically required on GitHub |
| --- | --- | --- | --- |
| `delivery` | Task | Publish signed PRs linked to the task. | `links.delivery`, plus any further deliveries |
| `review` | Task | Sign a review of the current delivery revisions. | Retain the delivery links |
| `report` | Task | Sign an investigation comment on the issue without a delivery. | `links.report` |
| `proposal` | Report | Sign a new proposal on the original issue. | `links.proposal` |
| `plan` | Report | Apply the agreed changes and sign the updates. | `links.plan`, plus `links.plan-2` and so on for additional updates |
| `assessment` | Objective | Assess the goal and sign the assessment on the umbrella. | `links.plan` |
| `worklist` | Objective | Sign a checklist on the umbrella with at least one outstanding subtask. | `links.plan` |
| `findings` | Objective | Independently assess the whole goal and sign the findings for the operator. | `links.report` |
| `gaps` | Objective | Sign independent findings that require reassessment. | `links.report` |

Galère validates the reply and publication before following the chosen route. Its GitHub adapter checks the App, Worker attribution, location and currency of linked publications. Workers judge the content and completeness. The operator decides whether to approve. Local cards can use delivery and review without a GitHub publication.

The Developer publishes and tests the delivery revision. When a PR targets the configured branch and GitHub reports a clean merge, Galère skips the trial merge. For uncertain or conflicting results it checks the exact head and destination in a disposable Git repository. The check uses the destination’s generated file declarations and runs no project commands. It defers a stacked PR until its parent is integrated, then checks against the configured branch. A clean or generated-only result can be reused for the same pair of commits.

Galère checks the current revisions when the pipeline reaches the delivery decision, including after intervening Workers and automatic checks. A confirmed source or structural conflict follows the captured `revise` route. The corrected delivery requires fresh operator approval and any review required by the pipeline. For example, when a Developer publishes directly to a decision, the Manager excludes operator comments and approvals already present at republication. Scheduled Manager scans skip held or busy cards. A failed lookup or a revision change during inspection cannot trigger rework. Confirmation retries the check before accepting the delivery.

After approval, `check: merge` rechecks the approved heads, PR bases and consent. The [merge queue](CARDS.md#merge-queues) tests the proposed integration against the actual destination. A GitHub mergeability hint alone cannot distinguish a source conflict from a generated output.

If the queue returns an approved delivery for a source or structural conflict, the Reviewer can keep the original approval for a trivial resolution. For a stack, both Workers receive the target branch commit and the preceding PR heads in merge order. Rebuild the destination from those commits in a disposable checkout. The review prompt distinguishes the original operator-approved heads, the previous queue attempt and the new heads. After two conflicts, compare the full change from the original approval through both resolutions.

Explain the decision in a fresh signed review on every PR, and use the accepting choice with `"keep_approval": true`. For example, the standard review reply can be `{"request":"ab26947d2e35b36d2d90","status":"accept","keep_approval":true}`. Use `false` or omit the field for a functional change or any uncertainty. Decline an incorrect resolution as usual.

Only a `publish: review` result for the same PR set can carry this field. If another PR changed, a check failed or a partial delivery already landed, the usual approval process applies. Galère runs intervening steps and checks the original decision and the signed review of each new head at the delivery decision, during integration and at closure. It also rechecks the signed reviews of earlier resolutions. A workspace retry restores the same choice for the pinned delivery and rechecks the live evidence. A later push or a change to the operator’s messages prevents reuse. Retaining approval follows the existing `approve` route without resetting the automatic loop limit. GitHub branch rules still apply.

Before integration or an approved plan update, the supervisor confirms consent again. A successful integration or application leads to `close`. A stale authorization follows the configured recovery route. Pending operations wait without a Worker slot. Invalid replies go to the same session for correction. A provider outage preserves the reply for [recovery](#scheduler-and-recovery).

## Card operations

The core accepts an optional name, a short title, integer priority, pipeline name and an opaque map of named links. For example, `{"task":"work:42","guide":"wiki:release"}` is valid. Only an adapter assigns external meaning. Each dependency identifies a prerequisite in the same project by name or ID. An edit replaces the entire set atomically. Cycles reject the edit. The effective priority of a prerequisite rises to the highest urgency propagated by its open, unheld dependents. Higher numbers run first, then position in the plan, creation order and ID.

| Command or event | Effect |
|---|---|
| `card.create`, `card.edit`, `card.dependencies` | Create or update a card, its links and prerequisites. Keep its assigned external task URL. Changing the selected pipeline affects the next capture. |
| `card.track` | Convert a labeled open issue on an idle, unheld card without agreement. Preserve the history, archive the prior report link and clear the old approval request. Start a new umbrella generation. |
| Valid step result | Follow the captured destination for that result. A Reviewer uses `accept` or `decline` in the supplied pipelines. The default Developer’s `report` hands the card to [report discussion](#report-discussions). |
| Wait for resolution (normally `blocked`) | Save the reason. A `question` link opens a Forum topic with the source, the operator and the GitHub Manager. The Manager derives dependencies from issue and PR discussions. The Technician can add prerequisites from a blocked Worker’s reason and hand the wait to the scheduler in one transaction. |
| `card.quiet_host` | The operator can [start a CPU wait](CARDS.md#wait-for-a-quiet-host) for the current blocked Worker result if its captured choice permits it and there is no linked question. Keep the saved work and continue at the same step. |
| `card.retry`, `card.route` | Retry an interrupted step, request revision at a decision or ask for umbrella reassessment. Use restart to select a step. The Manager may release a Worker block. Operational stalls belong to the Technician. |
| `card.take`, `say`, `discard`, `card.release` | Hold the card, queue or withdraw operator input for a session, then return it explicitly. An in-flight automatic answer is held. A conversation cannot advance the card. |
| `card.park`, `card.unpark` | Keep the card and session association, stop work and delete checkouts. Unparking recreates checkouts on demand. |
| `card.restart` | Cancel old work, increment the generation, clear sessions, messages, retries and acceptance, request cleanup and return to the queue at the current pipeline entry or an eligible named step. Keep history and dependencies. An external card restarts with just its task link. A local card retains its links. |
| `card.delete` | Cancel, release the external source, remove dependency edges, notices and session bindings, clear links and retire the record. Statistics retain a deleted-card marker. |
| Acceptance | For GitHub cards the Manager verifies agreement on GitHub. For generic cards the operator can use `card.accept`. In the supplied pipelines, approval sends code to `merge`, a local result without delivery to `close` and an agreed proposal to `apply`. |
| Merge check | `ready` proceeds to closure. `stale` and `decline` clear approval. `blocked` keeps the decision pending resolution. |
| Closure | The Manager verifies merged code or an independently reviewed objective and closes its source and card. The Architect closes report discussions. Generic cards use `card.close`. Release checkouts. |
| Reopened issue | A new eligible intake reuses the closed card, selects the current default for its type and restarts it. Its history remains. Old sessions and agreement do not carry over. |

**Dependency gates.** A [prerequisite without a card](CARDS.md#prerequisites-from-before-installation) retains its project issue URL. It waits for confirmed completion and, when marked in `require_closed`, verified integration of all identified PRs. The Manager refreshes the evidence at intake and on each scan. A later card takes over the edge and its closure requirement in the same transaction as creation.

A prerequisite with a card can satisfy a downstream card once closed or at a step marked `stackable`. A downstream `requires_closed` step waits for full closure. Each ID in `require_closed` must be a selected prerequisite. That particular prerequisite must close before work can start, even on a retry. The GitHub Manager sets this from the source discussion when the task needs the integrated result. Removing an edge clears its requirement. A held prerequisite cannot satisfy either gate. Integration and closure require closed prerequisites. A new dependency never kills an active Worker. The next transition can retain a successful result and still show a dependency wait. Resource pressure leaves an eligible card ready for a later pulse.

## Worker protocol

The scheduler reads the saved Worker settings for a card and current settings for a schedule. The supervisor uses current repository assignments, exchanges short-lived App credentials and prepares checkouts. It chooses Codex or GitHub Copilot for each Worker independently. A card prompt combines common instructions, GitHub conventions, project and Worker overrides, the rendered step, memory, links, the captured reply contract and the request ID. Scheduled runs use the configured job and role. Workers have no Galère card tool. The project discussion contains the actual task and findings.

[Direct terminal access](CARDS.md#connect-in-a-terminal) uses the same durable operator hold as WebApp chat. A card lock excludes simultaneous terminals and prevents release, conflicting input or scratch directory removal while the CLI is running. It covers the wait for any active turn on that card. A shared project lock allows terminals on different cards while excluding project removal. Process exit releases the locks. The hold remains until explicit operator action. The terminal resumes only the selected session in the current card generation. It uses the Worker’s recorded model and reasoning effort with the project’s current GitHub App grants. Galère records terminal events without creating a scheduled run or processing interactive text as a pipeline reply.

The [Codex app server](https://developers.openai.com/codex/app-server/) receives `sandbox: "danger-full-access"` and `approvalPolicy: "never"` for `thread/start` and `thread/resume`. The supervisor checks the effective permissions before sending work. It also supplies `sandboxPolicy: {"type":"dangerFullAccess"}` and `approvalPolicy: "never"` on `turn/start`, including operator conversations. These values apply to Galère sessions only. The setup probe requests the same access in a temporary thread and sends no turn. A managed policy can prevent Codex from granting the request. Unexpected requests for interactive input interrupt the run.

[Copilot CLI](SETUP.md#how-copilot-runs) reports authentication, settings and supported models over a private stdio connection. A prompt travels on standard input. Each turn uses a specific UUID with `--session-id`. The interactive terminal uses `--resume` with that same ID. Galère checks the session and final result in the JSON event stream. It discards reasoning, raw tool responses and subagent replies. If the CLI starts afresh after its history was removed, Galère records that in the log.

Copilot runs with `--allow-all`, `COPILOT_ALLOW_ALL=true` and session sync off. The Worker directory is trusted for that process. The subscriber’s login provides model access. The bundled GitHub MCP servers are disabled.

Git and `gh` share a private temporary configuration per GitHub App grant outside the checkout. The GitHub Manager, automated Worker turns and project backups use the same mechanism. Git calls `gh auth git-credential`. Workers inherit `GH_CONFIG_DIR` and select additional grants with numbered configuration variables. The Manager gets explicit command prefixes because the Hermes terminal can run in another process. The launcher removes the directories when the invocation exits. The App permissions apply to shell commands too. Role instructions govern their use.

In a `--take` terminal, a private `gh` launcher serves both CLIs and Git’s HTTPS credential helper. The terminal process holds the App grant cache in memory. The launcher requests the selected grant over a private Unix socket and passes it to the installed `gh` for one command. Use the same `GH_CONFIG_DIR="$GH_CONFIG_DIR_2"` prefix to select a separate installation. The directories contain no App credentials. Galère checks the current repository groups before supplying a grant and stops serving when the terminal exits. Renewal never replays a command.

Return one JSON object. Here is a normal development result.

```json
{
  "request": "2e9be40dc56c96ac4425",
  "status": "ready",
  "links": {
    "task": "https://github.com/acme/widget/issues/42",
    "delivery": "https://github.com/acme/widget/pull/57"
  },
  "memory": "The project runs its isolated integration suite with make integration."
}
```

- Return exactly one JSON object. Copy `request` and choose a `status` enabled on this step. `ready`, `report`, `blocked`, `accept`, `decline`, `more_work` and `stale` are supplied Worker results. Operators can add results with descriptions and required fields. Scheduled Workers return `ready` or `blocked`. A direct operator conversation uses ordinary text.
- The [protocol module](../galere/protocol.py) generates the prompt contract and JSON Schema (draft 2020-12) from the same captured definition. Hermes’ Pydantic runtime compiles one strict reply form per result. Tests independently validate the exported schema against those forms. Validation rejects malformed JSON, duplicate keys, additional fields, missing evidence, incompatible types and incorrect request IDs. Use [Test reply](PIPELINES.md#test-a-reply) to preview this check. Publication and identity checks also run against the project resources.
- A project-wide plan can return an optional `updates` array with up to 100 objects of the form `{"source":"https://github.com/acme/widget/issues/4","plan":"https://github.com/acme/widget/issues/4#issuecomment-81"}`. Each source must be unique. For changed plans include the signed tracking publications. Galère verifies each one and updates waiting umbrella cards together before the next dispatch. This also applies to the verified plan changes from an approved report. A later Manager scan reconciles external edits and newly admitted cards. Scheduled replies omit `links`.
- Omit `links` to preserve the map. A supplied map replaces it completely and must retain the original `task`. During review, also keep every delivery link. The task author may replace them during rework. Use up to 64 entries with values of 1–2,048 characters. The GitHub convention uses `delivery`, `delivery-2` and so on for PRs, `report` for an issue comment and `question` for an operator request. The Manager attaches the operator's comment as `feedback` when routing a reply to a Worker. A question or feedback link to a previous PR does not count as a current delivery.
- The supplied Worker steps offer `blocked`. Its default definition requires a short `reason`. A report handoff requires `links.report`. Publication fields and extra fields on the choice accumulate. A report-only reply cannot contain a delivery. Proposal and application preserve the report. Application also preserves the proposal and approval. Goal review preserves the plan. Optional `memory` and `reason` strings accept at most 4,096 characters each. The complete response is limited to 64,000 characters. Include no credentials.
- Missing, malformed and misaddressed card replies trigger a resend request to the same Worker. The default allows two resends. Exhaustion stalls the card for the Technician. The Worker checks the session, local checkouts and publications first. It returns an existing result with the new request ID or finishes any missing work. If the first attempt failed before work began, it starts the assigned step. The Worker must verify any uncertain write before repeating it. Invalid scheduled replies get bounded corrections in the same session. Missed scheduled starts are skipped. The statistics record every invalid attempt, including a correction followed by success. Expiring diagnostic logs contain the rejected reply. The card and run retain operator diagnostics.
- An explicit Codex policy rejection during a card step records a failed run and stalls the step for the operator without spending the resend budget. The supervisor can compare linked open PRs against the last verified Developer handoff in this generation. Observations carry no publication authority. After a rejected delivery turn, recovery requires a new verified Developer result. Galère excludes earlier reviews and approvals and checks the recovered PR heads at review and confirmation.

### Correction text and evidence

[Validation](../galere/protocol.py) classifies a failure by category, safe field path and code. To add a correction, assign a code at the check and add a corresponding `reply_` template using the [conditional instruction rules](#adding-a-conditional-instruction). Use the same `correction()` renderer in the reply preview and the resend. Never use an exception message to select a template or insert it into a Worker prompt.

[Collection](../galere/scheduler.py) keeps the active correction separate from validated Worker findings. Both survive a gateway restart. A later error replaces the previous correction. **Retry step** resets the budget for a stalled resend and keeps its correction and returned delivery details. Routing a new result replaces the feedback, and restarting or closing a card clears it. When custom steps intervene before approval, Galère keeps the original findings for that specific review until it reaches the decision, is restored or is replaced. Returned integrations carry the PR and target revisions, preceding heads, landed PRs and bounded check facts. The renderer inserts findings and check data as JSON. Operator feedback remains linked by permalink. The active workflow supplies the [wording](CONFIGURATION.md#editing-a-retry). Verification and routing use the original checks even if an operator edits that wording.

## GitHub evidence

**Recovery after a rejected Developer turn.** An ordinary delivery reply can use `{"request":"abc","status":"ready","links":{"task":"https://github.com/acme/widget/issues/4","delivery":"https://github.com/acme/widget/pull/5"}}`. During recovery, the Developer also includes each tested commit in a signed PR description or comment and returns the full SHA for every delivered PR in the reply.

```json
{
  "request": "abc",
  "status": "ready",
  "links": {
    "task": "https://github.com/acme/widget/issues/4",
    "delivery": "https://github.com/acme/widget/pull/5"
  },
  "delivery_heads": {
    "https://github.com/acme/widget/pull/5": "0123456789abcdef0123456789abcdef01234567"
  }
}
```

Galère checks this map against GitHub each time it verifies the same reply, including after an outage. A missing or changed head requires another Developer handoff. Recovery requires a pipeline with independent review, even for a queue conflict. Restarting development, returning another source conflict or converting a PR back to draft still requires the tested commit IDs and fresh review. Galère only marks recovered drafts ready when the reviewed commits match the Developer handoff. Once the operator approves the reviewed revision, later queue conflicts follow the usual approval rules. Other results omit `delivery_heads`.

Use an ordinary full issue URL in every PR body. The signature is `Worker version+revision, harness, model, effort`. For example, `Developer 0.9.0+01933b6a, codex, example-model, high`. The version identifies the Galère release at dispatch. The revision identifies the project settings and prompts captured for that card. Both remain stable across a plugin update. A new card takes the updated versions at dispatch. The adapter separately checks the actual GitHub account, matching invocation settings and revision evidence.

For a PR opened by the configured operator, the Manager interprets the operator’s latest PR conversation comment. For clear approval in any wording, pass its permalink to `confirm` as `comment`. Pass an array of permalinks for several operator-authored PRs. Each remaining PR needs its own approval review. A single issue-level agreement remains a separate option.

The adapter checks that GitHub’s latest activity for the source branch names the current head and strictly predates the comment’s creation. Commit dates and comment edits cannot establish that order. If the branch activity is unavailable, including for a fork outside the installation, or both events have the same timestamp, the PR comment cannot establish approval. The agreement stores the head, both the approval and independent Reviewer permalinks, and their content digests. The Manager checks the branch again before integration and rechecks both publications before integration and at closure.

When a GitHub card restarts at a selected step, a subsequent Reviewer can recheck the previous delivery on that card. Galère verifies the same PR set, task reference, original Developer App and signature, and recorded heads. For deliveries published before Galère recorded heads, it uses the heads observed before the new review. A new Developer publication replaces the prior delivery. Before the first review after any restart, Galère records existing issue comments, PR comments and reviews. It also checks each additional PR when it first enters review. The Reviewer must return the exact PR set received for that review. Galère records that set with the accepted review and checks it again at confirmation and queue preflight. If the Developer publishes a verified report in place of the PRs, the next decision concerns the Architect’s proposal. Removing PR links by hand still invalidates delivery approval. These earlier publications cannot serve as review or approval for this generation, even if development runs first or the Reviewer declines and the Developer republishes.

A Reviewer signs a review or comment identifying the full PR head SHA. Put the exact attribution on its own line. For a Developer report without a PR follow the discussion protocol below. The Manager interprets operator intent. It supplies a permalink to a clear issue comment, or uses the operator's current approvals on all PR heads. The adapter checks authorship, stores the evidence and rechecks it before handoff. Natural language still requires model judgment. The queue preserves approved heads. A head change requires fresh approval unless the Reviewer explicitly preserves it after a queue conflict as described above. The Manager checks merged target branches and later requests for changes before closing. A lost closure acknowledgement causes a fresh read.

### Explicit GitHub decisions

Cards can offer one line for a new conversation comment. Each line starts with `Galère approve`. Keep the entire line intact, including the final revision. For an explicit request to revisit the same result, replace only `approve` with `revise`. Use the original discussion for questions and any additional instructions.

| Where to reply | Subject after the verb |
| --- | --- |
| PR opened by the operator | `PR`, the full PR URL and the full reviewed head SHA |
| Report issue | `proposal`, the proposal permalink and the SHA-256 digest of its text |
| Umbrella | `goal`, the independent review permalink and the fingerprint of the assessed goal, reviewed targets and review text digest |

A copied line grants no permission by itself. The [review handler](../galere/decisions.py) checks the operator account, exact discussion and publication order. It sends ordinary prose, quoted or edited commands, ambiguous stacks and conflicting messages for judgment. The existing Manager tools remain available for those decisions. Closing an umbrella as completed after the successful review remains a separate [form of agreement](CARDS.md#when-can-i-close-a-goal).

For routine deliveries the handler needs a signed Developer publication and successful independent review of the same PRs and heads. The explicit publication parser checks the task reference immediately above the Developer signature and the full head on its own line immediately above the Reviewer signature in a comment. A formal review identifies its head through GitHub. Quoted and fenced examples cannot supply either declaration. The Manager can still interpret prose. Confirmation rechecks the exact accepted review permalink, content and head. An edited or replaced review requires renewed independent acceptance. When verifying the Developer’s publication, the supervisor records the task and PR titles and bodies and each PR’s base branch. A restart at review captures these facts before the new review. A retry of that review keeps its original scope. Retargeting a PR from `release` to `main` requires judgment even when the head stays the same. An advance on the same target branch can still pass.

An approval already present when the supervisor first records the scope requires judgment. An approval observed later can precede Reviewer dispatch if the task and PRs still match at review and confirmation. Each formal operator decision needs a known source repository, branch and current head push strictly before the review submission. This ordering also applies when the Manager selects formal approval. A tie or missing push time cannot establish the order. Another account’s review cannot grant consent.

A single current **Request changes** review with an empty body or the exact `Galère revise PR <full PR URL> <full head SHA>` line follows the configured revision route once with its permalink. Before either automatic approval or revision, Galère checks every delivery for operator review text. Any earlier nonempty operator review requires judgment, as does prose on the latest review, including a dismissed review. For example, an empty approval after “Hold until tomorrow” leaves the card pending. The same applies to a later change request.

Both automatic and Manager-confirmed delivery decisions record the task and PR titles and bodies as digests, the PR authors, available push times and the independent review evidence required by the pipeline. Automatic approval also records the exact Developer declaration, including its permalink, author and digest. On an operator-authored PR this can be a signed follow-up comment. The queue checks the approved scope, declaration and branch activity again before publishing. Retained conflict approvals keep the original declaration. The same scope, operator activity, revisions and signed reviews must still match at automatic or explicit closure, including recovery after an interrupted close. A merged PR no longer needs a live source branch.

An older approval missing the task or PR scope stops before checkout, closure and dependent release. The GitHub Manager requests the current scope with `confirm({"card": card})`.

1. If independent acceptance cannot be verified from a saved review receipt, call `confirm({"card": card, "renew_review": true})` once. The original review step runs again. The Reviewer must publish a new signed acceptance for every approved head, even on a landed PR. Existing comments cannot supply it. A decline follows the configured revision route. After acceptance the original operation still waits for scope confirmation. For a blocked queue the Manager restores readiness only for the exact reviewed set of bot-owned drafts. A later scan can retry if GitHub is unavailable.
2. Call `confirm({"card": card})` again. Check the PR evidence and any `superseded` permalinks against the full discussion. The operator verifies the issue and every PR, then posts the exact returned `Galère approve scope <issue URL> <fingerprint>` line as a new issue comment. Pass its permalink to `confirm` as `comment`.
3. If the title changed or a reply has a typo such as a final period, keep the comment. Request the line again without `comment` and check the history before asking for a fresh reply. Only unedited, standalone attempts for this issue with 63 to 65 hexadecimal digits and an optional final period can be superseded. The new fingerprint includes those attempts. Edits, additional instructions, holds and dismissed approvals still stop recovery.
4. Confirmation rechecks the original decisions and discussion and records the new evidence once. Retry a blocked queue step after verification. A landed delivery still requires normal closure checks, including readback after an interrupted close.

When consent carries across a conflict, the original approval still covers its original head. The task and all PR titles and descriptions must match the original agreement for every form of consent. Galère compares the branch push observed before the correction review with the one at collection and checks it again at queue preflight. Only the PR returned for correction can have a new push. Pushing the same commit again on any other delivery requires fresh consent.

A closure that cannot establish agreement supersedes earlier goal replies. The handler needs a new reply strictly after that closure and checks the order again at card closure. Closing a report as **not planned** stops the Architect from applying an earlier agreement.

### Report discussions

Suppose a Developer posts an investigation as comment 1001. The Architect recommends keeping the current plan in a signed comment 1002 on the same issue. The `propose` operation declares `publish: proposal` on `ready`, so the reply must include `links.proposal`.

```json
{
  "request": "ab26947d2e35b36d2d90",
  "status": "ready",
  "links": {
    "task": "https://github.com/acme/widget/issues/42",
    "report": "https://github.com/acme/widget/issues/42#issuecomment-1001",
    "proposal": "https://github.com/acme/widget/issues/42#issuecomment-1002"
  }
}
```

Galère verifies the publication and follows the `ready` route straight to `decision`. If the Architect accidentally returns the report link as the proposal, the same session gets a correction request. The operator sees a decision request only once the proposal is verified.

- **Transfer.** On a GitHub task, the supplied `develop` step returns `ready` with a delivery or `report` with the signed report permalink. The `report` route transfers the same card directly to `report`. A report link accompanying a PR can remain on the delivery path. Galère checks publication under the returning Worker’s identity.
- **Review.** The Architect reads the task, report and discussion. It posts a short signed explanation on that issue and returns `ready` with the task, report and new `proposal` comment permalink. It describes the effect on current and proposed umbrellas in ordinary language. Galère does not parse a list of promises from that text. The card waits for the proposal decision with a notice linking to the proposal. This wait consumes no Worker slot and cannot satisfy a downstream dependency.
- **Freshness.** Before the first review attempt the supervisor records the issue title and body, the report version and the existing comment links. Editing the issue title or body invalidates the proposal, including during application. A proposal must be a new comment on that version of the report. A retry can recover a proposal posted during the interrupted review. A new discussion, card restart or recreation requires a fresh proposal and reply, even if every App and signature is unchanged.
- **Discussion.** The Manager uses `feedback` with `evidence` for a revision and `confirm` with `comment` for final approval. Both require the latest operator reply on this issue, posted after the current proposal. The Manager interprets intent. The adapter verifies the author, discussion order, timestamps and content of the signed report and proposal. A revision sends the discussion back to the Architect on the same thread. An edited or missing publication invalidates a decision. A held card cannot advance.
- **Application.** The application step passes the report, proposal and `approval` link to the same Architect. The supervisor rechecks consent before launch and before closure. A Worker that finds consent unclear returns `stale` to reopen discussion. A successful answer supplies all original links and a signed plan comment for each approved umbrella as `plan`, `plan-2` and so on. The Architect links the report and exact operator approval in each affected plan and judges whether every agreed change is complete. For each returned link, Galère checks a signed comment published or updated after approval on an eligible open umbrella. Newly admitted umbrellas carry both labels. A signed decision can be ordinary prose. A structured plan also updates the administrative task list. The supervisor checks prerequisites. It closes the original issue using the Architect’s App and reads back the result. The local card closes only with verified publication evidence. Earlier GitHub writes can survive an interrupted turn. Retries check for existing results.
- **Planning.** Scheduled assessments receive pending report sources separately and leave those conclusions undecided. Project-wide passes and plan applications avoid concurrent edits to the same plans. Independent card assessments can run concurrently. Report reviews contribute no Worker memory. The Manager recognizes a verified update from a completed application on the specific plan comment. Closing the report leaves the umbrella eligible for normal assessment and independent review.

See [operator examples](CARDS.md#decide-what-to-do-with-a-report) and the [discussion replay](scenarios/report-discussion.yaml).

### Planning and final verification

The GitHub adapter reserves `umbrella`. Both this label and the installation intake label must exist. On intake the pair selects the configured `umbrella_pipeline`. One scheduled Architect invocation can assess all the active objectives and rank them together. Each umbrella card waits without a Worker slot. Membership can include nested umbrellas or a shared task from another configured repository. Cycles, including mixed membership and dependency cycles, are rejected. Its ordered members inherit the highest applicable plan priority and the earliest position at that priority. Membership adds no dependency edges. A held or closed plan contributes no priority.

To synchronize task membership and priority, the Architect maintains a signed checklist on each umbrella. Other signed comments can record an assessment or a decision without replacing the checklist. For an installation using `galere`, the following example illustrates the [publication instructions](../galere/templates/workflow.yaml).

```text
Galère plan / galere
Priority: 900

Keep migration time below the agreed limit. The benchmark exposed a regression.
- [x] https://github.com/acme/widget/issues/41 Measure the current migration
- [ ] https://github.com/acme/widget/issues/42 Reduce the number of copies

Architect 0.9.0+01933b6a, codex, example-model, high
```

The Manager matches the exact first line, App account and attribution of a completed Architect pass for this project. The Architect assigns distinct priorities from 1 through 9999, highest first. A new tie or a missing plan after a successful pass triggers reassessment. If a replacement checklist is malformed, the previous task list remains in force until the Architect corrects it. Checklist URLs identify required issues in configured repositories. Each must be unique. Before each scheduled GitHub Manager turn, the supervisor reconciles plans and pending report decisions. The Manager compares labeled issues from `gh` with the active plans in `cards`, taking higher priorities first and following the checklist order within each plan. Dispatch independently applies the same order. Automatic idle planning waits for the current intake to finish before acting on evidence that arrived during that turn.

The scheduler runs the card’s own assessment after the last open member closes or is deleted. Blocked, parked, unadmitted and unresolved links remain outstanding. For an open issue without a card, the GitHub adapter distinguishes a missing intake label (`not selected`), a pending scan or authorization (`awaiting intake`) and an unavailable source (`lookup failed`). Once a card exists, its open or closed record takes precedence over label changes. A recorded deletion counts as finished and is visible in the outcome list. A failed lookup never proves completion. The supplied `more_work` choice uses `publish: worklist`. Galère checks the actual task states even when the checklist marks them differently. An empty list or a list of only closed or deleted tasks returns a correction at `/links/plan` to the same session. A temporary outage defers verification of the same reply. A valid list follows its configured route, normally the subtask wait. `blocked` records a reason when progress needs a decision.

To request independent review, the assessing Worker returns `ready` with the signed assessment permalink. Galère records the integrated revisions from GitHub and supplies them to the Reviewer. The task list controls scheduling. The Worker’s result controls routing. The prose can stay focused on the evidence. Only the card can request review. A scheduled publication cannot substitute for that assessment.

The Reviewer checks the whole goal on the integrated targets, including cross-cutting requirements that child reviews could miss. It returns `task`, `plan` and `report` links and publishes signed findings on the umbrella. Galère ties the review to the saved assessment and revisions. The supplied `decline` choice uses `publish: gaps`, requires a `reason` and returns the card to the Architect. A route from `gaps` to the operator decision must pass through a fresh assessment and an independent review. The supplied `accept` choice uses `publish: findings` and asks the operator for agreement on this goal. A new required task returns it to the wait. Changes to the goal or integrated revisions during assessment or review require a fresh pass. A priority-only edit preserves the review. Before closure the adapter rechecks scope, tasks, revisions, report and subsequent operator agreement.

For `wait: objective`, an explicit approval comment and a completed closure are alternative forms of consent. GitHub must report the issue as closed with `state_reason: completed`, identify the configured operator in `closed_by` and place `closed_at` strictly after the latest successful review’s publication or edit. An operator comment posted or edited at or after closure requires checking that comment for approval. Galère records the closure and review times with the accepted evidence and checks them against GitHub again at `close`. Reopening or replacing the closure invalidates that evidence. An earlier or unverifiable closure still allows a fresh approval comment on the closed issue.

### Unrelated work while you decide

The Architect can identify paths that cannot affect the goal, its dependencies or its evidence. Explain why in the signed assessment and list one path per line. The Reviewer checks those boundaries as part of accepting the assessment. For example, a Kotlin review might allow changes to a separate client, a single file and the C section of a shared guide.

```text
Unrelated path: acme/widget examples/c-client/
Unrelated path: acme/widget notes/c-benchmark.txt
Unrelated path: acme/widget docs/migration.md#L46-L261
```

Use the configured repository name and a literal, case-sensitive relative path. A trailing slash covers a directory tree. Line numbers refer to the reviewed revision. Every hunk in that file, including context, must fit inside the specified range. Keep shared code, build inputs, tests and other evidence outside the exceptions. Omit a path if its independence is uncertain. Editing these declarations changes the assessment and requires another review.

After successful review, while the issue is open, the Manager compares each advancing target with the **original reviewed commit**. Every changed file must match a reviewed exception in its own repository. Renames, incomplete line patches, comparisons reaching GitHub’s 300-file limit and changes without a matching declaration require reassessment. This includes advances on older plans without declarations. The Manager checks again when confirming an approval comment and before closing the issue. Keeping a review never grants consent.

If GitHub closes the issue before the Manager records local completion, a retry still checks the reviewed paths against the original commits. The Manager rechecks the confirmed operator comment and all review evidence before finishing locally. The App’s closure supplies no consent and needs no second GitHub write.

A qualifying completed closure by the operator allows later advances with the ancestry check alone. This also applies when the Manager confirmed an approval comment before the operator closed the issue. The Manager rechecks the original comment and records the qualifying closure alongside it at local closure.

The Manager checks the live operator and repository-to-branch mapping before committing an umbrella decision or closing the card. If either changed during the turn, a Manager with current settings must verify the evidence again. During reconciliation, confirmation and closure, the Manager checks each changed head against the original reviewed commit using GitHub’s commit comparison. Every changed head must be ahead of that commit. Galère keeps the original review and target revisions. A changed repository set, a different recorded target branch, a rewind or divergent history calls for reassessment. Older assessments record only repository names and revisions. The same ancestry check applies to those revisions. Automatic returns to assessment preserve the workflow’s visit counts.

## Scheduler and recovery

A native Hermes script job calls the installation's `galere-pulse` command. Only one pulse runs at a time. It reconciles invocations, cleans scratch directories, samples machine resources, evaluates UTC schedules, performs health checks, dispatches independent project work and handles retention and Git sync. Staff consume no Worker slots. Machine pressure stops new launches for both Staff and Workers. The scheduler skips a refused occurrence and preserves unresolved incidents for triage when resources recover. Health counts misses across services. At the default threshold of six in an hour it calls the Repair Service.

Each invocation runs in a separate supervisor. Linux uses a transient systemd user scope when the user bus is available. The process record includes PID, boot identity and kernel start ticks on Linux, and process creation time on other systems. An unclaimed reservation can time out after two minutes. Uncertain ownership keeps the slot occupied for investigation. Recovery rechecks the reservation and heartbeat before publishing a lost result. Cleanup is deferred until the previous owner finishes. A cleanup error blocks reuse of that checkout and raises an incident.

The first enabled [schedule](SCHEDULES.md#scheduler-and-schedules) assigned `plan` can react to new evidence during active work (`on_evidence`) or when idle (`on_idle`). A project stores the sequence of the latest event covered when a pass started. Results arriving during that pass can trigger another. Repeated idle polls, unchanged scans and the Architect’s own comments produce no new work. A skipped cron occurrence stays skipped.

**Provider outages.** After short retries during evidence verification, a transient error saves the redacted reply, original publication context and metrics in the pending run. The run displays **Verifying reply**. A later pulse claims the same run and rechecks the saved answer without launching the Worker again. Delays increase from one minute to at most fifteen. This waiting time uses no Worker slot and does not consume invalid-reply retries. Collection removes the pending data. A hold or restart still takes precedence.

## Forum conversations

[Forum](FORUM.md) stores topics, ordered posts, membership and delivery records in SQLite. An invitation shares the whole history. Membership is the managed role within the topic’s project for the two managers, or the shared role for Technician and Repair Service. A project can be assigned once when inviting a manager to an installation topic. The operator can inspect all discussions. Staff cannot join by guessing an ID. The [API](API.md#forum) checks the active profile and membership inside the same transaction. The post author comes from the caller’s identity.

A mention persists with its post. A scheduler pass or an immediate delivery attempt after a WebApp write claims pending mentions for the same topic and profile with the run reservation. Busy profiles, resource pressure, an absent profile or a paused manager’s project defer delivery. Later messages can request another turn. Unaddressed replies cause no new runs. The Staff prompt contains the topic ID. Staff read the messages through their tool and post the answer there. A log summary alone cannot complete a handoff.

On a failed or unanswered request Galère brings the Technician into that topic. If the Technician fails it brings in Repair Service, then the operator if Repair Service fails. After eight automatic turns without a new operator message, Galère stops requesting more turns and alerts the operator. Closing a topic cancels pending mentions. Removing a project closes its discussions. Both keep prior messages and run references. A Worker question or patch proposal can also close automatically when its underlying condition clears.

## WebApp and Staff interfaces

The WebApp uses the Hermes SDK's authenticated plugin REST mount. The [interface reference](API.md) lists actions, parameters, examples and side effects. `GET /status` reports installation state. `POST /view` and `POST /action` use `{"action":"…","data":{…}}`. A successful response contains `ok` and `value`. A refused operation returns `ok: false`, an error and optional field corrections. Invalid envelopes get HTTP 422. Read actions include `overview`, `detail`, `forum.list`, `forum.read`, `forum.members`, `runs`, `activity`, `diagnostics`, `stats`, `memory`, `session`, `template`, `preview` and `schedule_preview`. Use `check_prerequisites` before connecting a project. Creation and restoration independently check local tools and the selected repository grant. Use `discover_app` to find public App identifiers and `verify` to test grants through the installation owner. Creation, changes to access requirements and every resume require fresh checks including the intake label on each repository. A restored project is paused until its own checks pass. A session read takes a run ID and byte offset and returns complete log entries with the next offset. Polling survives a viewer disconnect. No public socket or separate web server is required.

The registered `galere_staff` tool accepts `action` and optional `data`. Its `help` action lists the active role's allowed commands and suggested first read. The GitHub Manager's repository actions use a private, per-invocation Unix socket. A managed profile can request a scoped verification, backup operation or authorized label change from the owner by a one-use ID. The owner resolves the GitHub App key in its own Hermes credential scope. [service.py](../galere/service.py) and [staff.py](../galere/staff.py) define the available actions. Both use [cards.py](../galere/cards.py) for transitions.
