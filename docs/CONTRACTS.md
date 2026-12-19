# Galère 0.1 contracts

[Operator setup](SETUP.md) · [Design](../DESIGN.md) · [Regression tests](TESTING.md)

## Ownership and persistence

A Galère installation belongs to one default Hermes home. It uses `plugin_data_dir("galere")` under that owner. Managed Staff profiles resolve the same store using their registered profile names. Unregistered secondary profiles cannot join it. The operator uses authenticated Hermes WebApp routes. A Staff tool resolves the actual Hermes profile on each call and checks that registration again at execution. The profile's role and project cannot be chosen by the model.

| Identifier | Lifetime |
|---|---|
| Project ID | Local project. Restoring from a backup creates a new paused project. |
| Card ID | One administrative record. The GitHub adapter reserves one canonical issue URL per project until deletion. |
| Generation | Pipeline execution on that card. Starts at 1. Restart or explicit conversion to an umbrella increments it. |
| Snapshot | Ordered Worker names and a delivery Worker, captured on first dispatch or restart. Tracking captures its sequence at intake or conversion and omits the delivery stage. A Technician repair can replace a broken snapshot explicitly. |
| Session ID | One card, generation, Worker and harness. Codex stores the associated thread. Scheduled Workers get a new session each time. |
| Run ID | A single reservation, supervisor and resulting invocation, including a retry or conversation. |
| Request ID | Correlates one turn and its result. Every resend gets a new ID. |
| Turn ID | Identifies the actual Codex turn. Recorded after the harness accepts the request. |
| Occurrence | Project, job name and UTC due time, including skipped starts. |
| Revision | Git commit of the versioned project configuration used by a run. Memory commits alone leave the active configuration revision unchanged. |

SQLite serializes changes with short transactions. A partial unique index allows one uncollected run per card. A reservation counts against slots before process launch. A supervisor must successfully claim the reservation before running tools. The first terminal result is durable in `completions`. Collection applies the corresponding transition, marks the run handled and removes the completion together. A delayed or duplicate reply cannot advance a card a second time. External publication still requires read-back on retry.

**Storage versions.** `galere.sqlite3` uses SQLite `user_version` 2. A new store creates the current tables. Version 1 upgrades in one write transaction by adding a nullable process identity to existing runs. Newer unknown versions are refused. Project documents have their own `version: 1` and strict typed fields in [config.py](../galere/config.py). Keep a consistent data snapshot with its matching code before downgrading.

- `GALERE_GITHUB_KEYS` belongs to the default Hermes profile. The authenticated `POST /github-key` route and `hermes galere-import-key` import a single RSA PEM per App ID. Replacing a different key requires confirmation. Neither the file path nor the key enters project actions, Staff requests, Git or SQLite.
- `projects/<id>/configuration` contains `project.json` and Worker notes under `memory/`. The Git branch `galere-active` is local. The optional backup branch is push-only during operation. The configured base branch supplies reviewed upstream changes. Restore explicitly reads the backup. A merge error leaves the last working document active.
- `work/cards/<card>/<Worker>` and `work/jobs/<run>` contain separate checkouts. Session history is owned by Codex. Staff use Hermes profile memory.
- `detail/<run>.jsonl` holds a filtered transcript of commands, completion messages, errors and operator conversation. Logs and resource samples share an age and space budget, initially 30 days and 512 MiB. Active logs are protected. Administrative events, execution summaries, costs where reported and timestamps survive pruning. Treat local data, Codex history and backups as sensitive.
- `repairs/<id>/candidate` and `repair.patch` are local proposals. Changing versions triggers assessment of existing records by the Repair Service. No patch is auto-installed.

## Card operations

The core accepts a short title, integer priority, pipeline name and an opaque map of named links. For example, `{"task":"work:42","guide":"wiki:release"}` is valid. Only an adapter assigns external meaning. Each dependency is a prerequisite card ID in the same project. An edit replaces the entire set atomically. Cycles reject the edit. The effective priority of a prerequisite rises to the highest urgency propagated by its open, unheld dependents. Higher numbers run first, then position in the plan, creation order and ID.

| Command or event | Effect |
|---|---|
| `card.create`, `card.edit`, `card.dependencies` | Create or update a card, its links and prerequisites. Keep its assigned external task URL. Changing the selected pipeline affects the next capture. |
| `card.track` | Convert a labeled open issue on an idle, unheld card without agreement. Preserve the history, archive the prior report link and clear the old approval request. Start a new tracking generation. |
| Valid step result | Advance one step. The final ordinary work step enters `approval`. A GitHub Developer report without a PR enters [report review](#report-discussions). The Reviewer must explicitly return `approved`. |
| `changes_requested` | Clear agreement and return to the first Developer step, or the first step if there is no Developer. |
| `blocked` | Save the reason. A `question` link raises an operator request. The Manager derives dependencies from the source discussion. |
| `card.retry`, `card.route` | Retry an interrupted step or choose a named work step in the captured sequence. Routing clears agreement. The Manager may release a Worker block. Operational stalls belong to the Technician. |
| `card.take`, `say`, `discard`, `card.release` | Hold the card, queue or withdraw operator input for a session, then return it explicitly. An in-flight automatic answer is held. A conversation cannot advance the card. |
| `card.park`, `card.unpark` | Keep the card and session association, stop work and delete checkouts. Unparking recreates checkouts on demand. |
| `card.restart` | Cancel old work, increment the generation, clear sessions, messages, retries and acceptance, request cleanup and start at step one. Keep history and dependencies. A report discussion or umbrella restarts with just its task link. Ordinary work retains its links. |
| `card.delete` | Cancel, release the external source, remove dependency edges, notices and session bindings, clear links and retire the record. Statistics retain a deleted-card marker. |
| Acceptance | For GitHub cards the Manager verifies agreement on GitHub. For generic cards the operator can use `card.accept`. Code enters `delivery`. A local report can enter `verify` directly. A GitHub plan decision enters `report_apply`. |
| Merger success | Enter `verify`. An invalidated approval before integration returns to `approval`. |
| Closure | The Manager verifies merged code or integrated QA and closes its source and card. The Architect closes report discussions. Generic cards use `card.close`. Release checkouts. |
| Reopened issue | A new eligible intake reuses the closed card, selects the current label route and restarts it. Its history remains. Old sessions and agreement do not carry over. |

**Dependency gates.** Work can normally start once every prerequisite is reviewed and awaiting approval, in delivery, in verification or closed. Each ID in `require_closed` must be a selected prerequisite. That particular prerequisite must close before work can start, even on a retry. The GitHub Manager sets this from the source discussion when the task needs the integrated result. Removing an edge clears its requirement. A held prerequisite cannot satisfy either gate. Integration and closure require closed prerequisites. A new dependency never kills an active Worker. The next transition can retain a successful result and still show a dependency wait. Resource pressure leaves an eligible card ready for a later pulse.

## Worker protocol

The supervisor resolves the current Worker settings, exchanges short-lived App credentials and prepares checkouts. It starts Codex through the local app-server protocol. The prompt combines common instructions, role, GitHub conventions, the project and Worker overrides, any schedule prompt, project memory, links and the request ID. Workers have no Galère card tool. The project discussion contains the actual task and findings.

The [Codex app server](https://developers.openai.com/codex/app-server/) receives `sandbox: "danger-full-access"` and `approvalPolicy: "never"` for `thread/start` and `thread/resume`. The supervisor checks the effective permissions before sending work. It also supplies `sandboxPolicy: {"type":"dangerFullAccess"}` and `approvalPolicy: "never"` on `turn/start`, including operator conversations. These values apply to Galère sessions only. The setup probe requests the same access in a temporary thread and sends no turn. A managed policy can prevent Codex from granting the request. Unexpected requests for interactive input interrupt the run.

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

- Copy the request ID exactly. A Reviewer uses `approved` for success. Other card steps use `ready`. All card steps may return `blocked`. Ordinary steps and report application may return `changes_requested`. During application this reopens Architect review. Scheduled Workers use `ready` or `blocked`. A direct operator conversation uses ordinary text.
- Omit `links` to preserve the map. A supplied map replaces it completely and must retain the original `task`. Use up to 64 entries with values of 1–2,048 characters. The GitHub convention uses `delivery`, `delivery-2` and so on for PRs, `report` for an issue comment and `question` for an operator request. The Manager attaches the operator's comment as `feedback` when routing a reply to a Worker. A question or feedback link to a previous PR does not count as a current delivery.
- A block requires a short `reason`. Optional `memory` and `reason` strings accept at most 4,096 characters each. The complete response is limited to 64,000 characters. Include no credentials.
- Missing, malformed and misaddressed card replies trigger a resend request to the same Worker. The default allows two resends. Exhaustion stalls the card for the Technician. The Worker checks the session, workspace and publications first. It returns an existing result with the new request ID or finishes any missing work. If the first attempt failed before work began, it starts the assigned step. The Worker must verify any uncertain write before repeating it. Scheduled jobs skip missed starts and never build a backlog.

## GitHub evidence

Use an ordinary full issue URL in every PR body. The signature is `Worker version+revision, harness, model, effort`. For example, `Developer 0.1.0+01933b6a, codex, example-model, high`. This is visible attribution. The adapter separately checks the actual GitHub account, matching invocation settings and revision evidence.

A Reviewer signs a review or comment identifying the full PR head SHA. Put the exact attribution on its own line. For a Developer report without a PR follow the discussion protocol below. The Manager interprets operator intent. It supplies a permalink to a clear issue comment, or uses the operator's current approvals on all PR heads. The adapter checks authorship, stores the evidence and rechecks it before handoff. Natural language still requires model judgment. A mechanical change to an approved head needs a signed Merger comment containing both full SHAs. The Manager checks merged target branches, later requests for changes and any participating peer deliveries before closing. A lost closure acknowledgement causes a fresh read.

### Report discussions

- **Intake.** A GitHub Developer returning `ready` must identify the PR or return the permalink to its signed issue comment under `report`. With no current PR this starts `report_review`. The card keeps the original pipeline and selects its captured planning Architect. The supervisor validates the originating publication. The next pulse also adopts idle, unapproved Developer reports left at ordinary review or approval by an older installation. Holds, identity, generation and sessions survive.
- **Review.** The Architect reads the task, report and discussion. It posts a short signed explanation on that issue and returns `ready` with the task, report and new `proposal` comment permalink. The comment cites the full report URL and includes one plain `Umbrella: https://github.com/acme/widget/issues/41` line per affected plan or `Umbrella: new` for each proposed new umbrella. The card enters `report_decision` with a notice linking to the proposal. This wait consumes no Worker slot and cannot satisfy a downstream dependency.
- **Freshness.** Before the first review attempt the supervisor records the report version and the existing comment links on this issue. A proposal must be a new comment on that version of the report. A retry can recover a proposal posted during the interrupted review. A new discussion, card restart or recreation requires a fresh proposal and reply, even if every App and signature is unchanged.
- **Discussion.** The Manager uses `feedback` with `evidence` for a revision and `confirm` with `comment` for final approval. Both require the latest operator reply on this issue, posted after the current proposal. The Manager interprets intent. The adapter verifies the author, discussion order, timestamps and content of the signed report and proposal. A revision returns to `report_review` on the same thread. An edited or missing publication invalidates a decision. A held card cannot advance.
- **Application.** `report_apply` passes the approved scope and `approval` link to the same Architect. The supervisor rechecks consent before launch and before closure. A Worker that finds consent unclear returns `changes_requested` to reopen discussion. A successful answer supplies all original links and a signed plan comment for each approved umbrella as `plan`, `plan-2` and so on. Each open umbrella must have a valid tracking plan citing the exact report and approval. Newly created umbrellas carry both labels. The supervisor verifies plans, prerequisite closure and applicable peer deliveries. It closes the original issue using the Architect’s App and reads back the result. The local card closes only with verified publication evidence. Earlier GitHub writes can survive an interrupted turn. Retries check for existing results.
- **Planning.** Scheduled assessments receive pending report sources separately and leave those conclusions undecided. Galère serializes Architect turns per project. Report reviews contribute no Worker memory. The Manager recognizes a verified update from a completed application on the specific plan comment. Closing the report leaves the umbrella eligible for normal assessment and eventual independent QA.

See [operator examples](CARDS.md#decide-what-to-do-with-a-report) and the [discussion replay](scenarios/report-discussion.yaml).

### Planning and final verification

The GitHub adapter reserves `umbrella`. Both this label and the installation intake label must exist. On intake the pair selects the tracking pipeline ahead of any custom route. One scheduled Architect invocation can assess all the active objectives and rank them together. A tracking card waits without a checkout or Worker slot. Its ordered members inherit the highest applicable plan priority and the earliest position at that priority. Membership adds no dependency edges. A held or closed plan contributes no priority.

The Architect keeps a single signed plan comment on each issue. For an installation using `galere`, the following example illustrates the [publication instructions](../galere/prompts/plan_format.md).

```text
Galère plan / galere
Priority: 900
Status: tracking

Keep migration time below the agreed limit. The benchmark exposed a regression.
- [x] https://github.com/acme/widget/issues/41 Measure the current migration
- [ ] https://github.com/acme/widget/issues/42 Reduce the number of copies

Architect 0.1.8+01933b6a, codex, example-model, high
```

The Manager matches the exact first line, App account and attribution of a completed Architect pass for this project. The Architect assigns distinct priorities from 1 through 9999, highest first. A new tie or an absent or malformed publication after a successful pass triggers reassessment. Checklist URLs identify required issues in configured repositories. Each must be unique. For a planned source, `scan` returns `plan_priority` and the one-based `position` before intake. Ordering these results protects the next dispatch while a large set of issues is still arriving.

To request QA, use `Status: verify`, check every required item and include one line such as `Target: acme/widget@0123456789abcdef0123456789abcdef01234567` for each repository. The Manager checks the live branches, closed issues and local cards. QA returns `task`, `plan` and `report` links and publishes a signed report containing the plan permalink and full target commits. `changes_requested` returns the objective to tracking until the Architect revises the assessment. `ready` requests agreement on the entire objective. The adapter rechecks the plan, scope, tasks, revisions, report and subsequent operator agreement before closure. There is no Merger invocation for this path.

## Scheduler and recovery

A native Hermes script job calls the installation's `galere-pulse` command. Only one pulse runs at a time. It reconciles invocations, cleans workspaces, samples machine resources, evaluates UTC schedules, performs health checks, dispatches independent project work and handles retention and Git sync. Staff consume no Worker slots. Machine pressure stops new launches for both Staff and Workers. The scheduler skips a refused occurrence and preserves unresolved incidents for triage when resources recover. Health counts misses across services. At the default threshold of six in an hour it calls the Repair Service.

Each invocation runs in a separate supervisor. Linux uses a transient systemd user scope when the user bus is available. The process record includes PID, boot identity and kernel start ticks on Linux, and process creation time on other systems. An unclaimed reservation can time out after two minutes. Uncertain ownership keeps the slot occupied for investigation. Recovery rechecks the reservation and heartbeat before publishing a lost result. Cleanup is deferred until the previous owner finishes. A cleanup error blocks reuse of that checkout and raises an incident.

The first enabled [Architect schedule](SCHEDULES.md#scheduler-and-schedules) for the tracking pipeline also reacts to new evidence. A project stores the sequence of the latest event covered when a pass started. Results arriving during that pass can trigger another. Repeated idle polls, unchanged scans and the Architect’s own comments produce no new work. A skipped cron occurrence stays skipped.

## WebApp and Staff interfaces

The WebApp uses the Hermes SDK's authenticated plugin REST mount. The [interface reference](API.md) lists actions, parameters, examples and side effects. `GET /status` reports installation state. `POST /view` and `POST /action` use `{"action":"…","data":{…}}`. A successful response contains `ok` and `value`. A refused operation returns `ok: false`, an error and optional field corrections. Invalid envelopes get HTTP 422. Read actions include `overview`, `detail`, `activity`, `diagnostics`, `stats`, `memory`, `session`, `template` and `schedule_preview`. Use `check_prerequisites` before connecting a project. Creation and restoration independently check local tools and the selected repository grant. Use `discover_app` to find public App identifiers and `verify` to test grants through the installation owner. Creation, changes to access requirements and every resume require fresh checks including the intake label on each repository. A restored project is paused until its own checks pass. A session read takes a run ID and byte offset and returns complete log entries with the next offset. Polling survives a viewer disconnect. No public socket or separate web server is required.

The registered `galere_staff` tool accepts `action` and optional `data`. Its `help` action lists the active role's allowed commands and suggested first read. The GitHub Manager's repository actions use a private, per-invocation Unix socket. A managed profile can request a scoped verification, backup operation or authorized label change from the owner by a one-use ID. The owner resolves the GitHub App key in its own Hermes credential scope. [service.py](../galere/service.py) and [staff.py](../galere/staff.py) define the available actions. Both use [cards.py](../galere/cards.py) for transitions.
