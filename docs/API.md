# Galère interfaces

Use [the WebApp](SETUP.md) for daily operation. This reference is for maintainers of the shipped WebApp and people diagnosing a plugin or Staff call. It describes Galère 0.9.0.

| Goal | Start here |
|---|---|
| Import or rotate a private key | [WebApp or terminal import](SETUP.md#3-import-the-private-key) in the default Hermes profile |
| Inspect the current project without changing it | [Read the overview](#first-read) |
| Verify the active plugin, API and tab | [Installation checks](#installation-checks) |
| Check a schedule or project draft locally | [Read actions](#read-actions) |
| Check GitHub access or update a project | [Operator actions](#operator-actions) |
| Look up a Staff member’s commands | [Staff tool](#staff-tool) |
| Understand what a state transition does | [Card protocol](CONTRACTS.md) |

## First read

Use the [Hermes plugin SDK](https://hermesagent.com/docs/developer-guide/desktop-plugin-sdk) from the Galère component. Hermes supplies authentication and profile selection for `ctx.rest` under `/api/plugins/galere`. Keep the work inside this boundary. There is no separate Galère listener or API key. An operator using the WebApp with a managed profile selected still has operator controls. A Staff tool call is role-scoped.

```js
const reply = await ctx.rest('/view', {
  method: 'POST',
  body: { action: 'overview' }
})
if (!reply.ok) throw new Error(reply.error)
const { projects, project, cards, cron, hermes_paused } = reply.value
```

An empty installation returns an empty project list and `project: null`. Use the full `project.id` in subsequent calls. The display name and shortened IDs are for people. The project’s `paused` flag, installation’s `cron.enabled` and Hermes’ `hermes_paused` are independent. Compare the last `pulse` with `now` to check for recent activity. `GET /status` returns a small unwrapped object with `version`, `staff`, `cron` and project IDs and pause flags.

### Requests and errors

Send JSON to `POST /view` or `POST /action`. The top-level object must contain a string `action` and may include a `data` object. Here is a read-only request to preview three weekday occurrences.

```json
{"action":"schedule_preview","data":{"cron":"0 8 * * 1-5"}}
```

- A successful call returns `{"ok":true,"value":...}`. Check the value too. For example, `run` can skip an occurrence and `sync` can report a conflict.
- An optional top-level `trace` on `/action` groups related calls in the [diagnostic log](SCHEDULES.md#diagnostic-log). Use 20 random lowercase hexadecimal characters for each attempt. A retry should get a fresh value. This field only helps filter the log. It gives no authority and does not prevent duplicate execution.
- A refused operation returns `ok: false` and an actionable `error`. Optional `fields` maps dotted paths such as `resources.0.branch` to corrections. Array indices start at zero. Retain the draft, display the hint beside its field and focus the first invalid control.
- An invalid request envelope returns HTTP 422 with `detail`. Use JSON numbers for IDs supplied by GitHub and real booleans for switches. Internal Galère IDs are strings.
- If the connection fails during a change, reread the state before repeating the request. Creating a project, queueing a message and running a schedule can have effects even if the reply is lost.
- Responses can include private links, code, transcripts and prompts. Keep them out of public logs. Never include a key in an action, project document, chat or Staff call.

### Installation checks

The `overview` value and `GET /status` include two build identifiers. `build` was captured when the WebApp API loaded. `installed_build` comes from the current dashboard manifest on disk. Two releases can have the same version string and different build identifiers.

The WebApp compares these with the identifier compiled into its own bundle before running any checks. Include the current top-level `build` on all writes. Read it from `GET /status` or `overview` and check that it matches `installed_build`. A mismatch on `/action` or `/github-key` returns `ok: false` with `error` and `recovery` before running the operation. Read requests remain available so the client can check again.

| `recovery` | What the client should do |
|---|---|
| `incomplete` | Wait for file replacement to finish. If it persists, verify the installation. |
| `reload` | Preserve unsaved input and tell the operator to reload the tab. |
| `restart` | Wait for the gateway to reload the plugin. If needed, arrange a gateway restart with the operator. |

Check the result body even on HTTP 200. Preserve the draft during recovery and leave it to the operator to retry a write.

When the mounted HTTP API is older, the WebApp can reach the reloaded plugin with the authenticated Hermes RPC `plugin.galere.webapp`. The `route` parameter accepts `status`, `view`, `action` or `github-key`. The read-only `status` result contains `version`, `build` and `installed_build`. The other three routes take the corresponding HTTP envelope in `body` with a required `build` and return the same response as the HTTP handler. If the HTTP overview returns `ok: false`, the WebApp checks for a build mismatch with `GET /status`. It keeps the original error when the mismatch cannot be confirmed. It checks a read-only `overview` over the gateway before switching connections. It never retries a write on another connection.

In the default profile, `hermes galere-check [--expect COMMIT] [--require-http] [--refresh-http] [--refresh-staff]` verifies the runtime files and queries the gateway RPC, `GET /status` and each managed Staff profile’s own RPC. It exits nonzero if it cannot verify the running plugin, a managed profile or the requested commit. When only the mounted HTTP API is older, the WebApp can continue through the gateway. The command reports the available builds without claiming which connection the browser uses. It exits zero for an older API unless `--require-http` was supplied. Use that flag in scripts that call HTTP endpoints directly.

By default the command only checks the running installation. Two options request changes.

- `--refresh-http` requests [a live API reload](SETUP.md#refresh-the-http-api) only when the gateway matches and the mounted API is older. The command exits nonzero if the reload fails or the new builds cannot be confirmed on the same gateway.
- `--refresh-staff` requests a plugin reload from Hermes for each idle managed profile that failed verification, then checks its build again. Active Galère turns can finish first.

See [Verify an update](SETUP.md#verify-an-update) for recovery. The command never starts a gateway, opens a conversation or probes GitHub. It cannot inspect an open browser tab.

## Read actions

Wherever a request takes a card ID, you can also use the current full card name, ignoring case. This includes `card` filters, Forum links, prerequisites and Staff actions. Responses retain permanent IDs for relationships and return `name` on cards and `card_name` on linked runs, activity entries and Forum topics. Search by either reference. Keep the ID for long-lived integrations because a rename releases the old name.

Times are Unix seconds. Cron expressions use five numeric fields in UTC. Convert preview and run times to the reader’s time zone when displaying them.

| `/view` action | `data` and result |
|---|---|
| `overview` | Optional `project`. Set `installation` to true for `boards` keyed by project ID, with resource names and branches, filter choices and card rows for other projects without their captured workflows. These rows include `step_links.current` and `step_links.outcome` with the assigned Worker, check or decision for each available route link, or null if unavailable. The selected project’s cards remain in `cards`. At the merge step, `in_project_queue` indicates whether any approved PR targets a repository and branch currently configured for the owning project. Each entry in `projects` lists its current pipeline names in `pipelines`, even without `installation`. Returns the selected project, its configuration and revision, other projects, profiles, cards, schedules, operational notices, a `forum` summary, resource sample and installation state. `catalog.builtins` lists available checks. `catalog.waits` lists decisions. `catalog.publications` describes publication types, their required fields and the fields for external tasks. Without a selection the first available project opens. The `prerequisites` flags cover executable discovery only. Use `check_prerequisites` to test configuration. `background` lists active installation operations. `release` holds the last observed upstream version, revision and build. `local_patch` identifies the active Git replacement, base, build and repair IDs. Either can be null. `pending_reviews` counts repairs awaiting reassessment. `awaiting_collection` on a run means a reply awaits reconciliation. |
| `staff_models` | Supply `project` for the managers or omit it for installation Staff. Returns `main` and `profiles` keyed by registered profile name with `provider`, `model` and `effort`. Chat effort includes any matching model override. Disabled reasoning appears as `none`. Unreadable settings are null. `catalog` maps provider IDs to local model suggestions. Each managed profile can add its own `custom` suggestions. No account checks or model requests. Apply nonempty Staff overrides and the configured effort from `overview` for Galère turns. |
| `staff_reasoning` | Supply `role`, `provider`, `model` and the managers’ `project` when applicable. Empty IDs use the profile selection. Returns true if the installed Hermes version supports `persistent` on this route. No account lookup. |
| `github_apps` | Default profile only. Lists locally saved App IDs with `used_by` and a `slug` when known. No GitHub requests. The `overview` response includes `service_apps` keyed by assigned service role and `repair_app` for enabled publication only. |
| `template` | `config` and optional `workflow` text. Validate and expand project defaults in memory. Use the complete result as an editable draft. |
| `preview` | For one Worker step, send `project` and `definition`. Omit `prompt_templates` to use the saved text, send a complete map to preview a draft, or send `null` for a version 1 draft. `overview.catalog.prompt_slots` lists the required slots for each template. `prompt_limits` lists shorter limits than the usual 32,000 characters. For a position, send `config`, `pipeline` and `state`. Both accept optional sample `links` and a serialized `reply` with request ID `preview`. Returns the goal in `role_prompt`, the operation in `prompt` and the two formatted together in `instructions`, plus `contract`, `schema`, `links` and any reply validation result. Only a position can return a `destination`. No model or GitHub call. |
| `instructions` | Render a simulated turn. Use a `scope` of `saved` or `draft` with `project`, and for `draft` supply the complete `config` and its saved `revision`. For `captured` supply `project`, `card` and the workflow hash in `capture`. Use `mode: step` with `pipeline` and `position`, or for saved and draft supply a standalone `operation`. Schedule modes take `job`. Staff chat and mention modes take `role`. The default profile can use `scope: installation` for installation Staff or standalone Ollama. Returns ordered `messages`, examples of `runtime` inputs and `sources`, with applicable tools, help and follow-up messages. Use `mode: retry` with an optional `correction` code (default `status`). The result includes `corrections`, the applicable codes for the selected position and task scope. |
| `installation_instructions` | Default profile only. Supply `kind: staff` or `kind: standalone`. Returns the override file name and revision, per-template slots and effective editable entries. Write the same action with `kind`, template `name`, `revision` and edited `text`. Send `null` for `text` to restore one packaged default. A stale revision is refused. |
| `documents` | `project`, `revision` and `op`, default `open`. [Read or preview the YAML pair](#preview-a-configuration-edit) without touching Git. |
| `merge_proposal` | `project`, `run` and original conflicted `text`. Returns `status` of `running` or `ready`. The latter includes `reason` and proposed `text`. A stale revision or draft is rejected. |
| `schedule_preview` | `cron`. Next three timestamps. No job is scheduled. |
| `delivery_ci` | `card`. Read current GitHub delivery heads. Each entry includes `pull`, `url`, `head`, destination `branch`, nullable `draft`, `state` and any `problems` with name, state and link. A queued third-party suite with no jobs can carry an `empty_suite` object with `id`, `app` and `updated_at`. An operator designation adds `marked_dormant`. When fresh evidence permits it, the suite has state `dormant`. A failed lookup gives `Unknown` or `{"unavailable":true}` for the whole request. |
| `detail` | `card`. Card workflow details, dependencies, events, sessions, runs, queued message IDs and `topics` linked to the card. `cleanup_pending` stays true until the active card scratch directory is released. `saved_workspaces` lists recovery events (`seq`, `message`) newest first, including entries older than the recent activity window. `saved_evidence` lists [local review evidence](CARDS.md#saved-review-evidence) across the same history, newest first. Each entry contains `seq`, `at`, `run` and `details` with `worker`, relative `folder`, `files` count and `size` in bytes. `terminal` names the Worker in control or is null. A current Codex or Copilot session can include `command` for the operator to copy. It contains no credentials. |
| `session` | `run` and optional byte `offset`, initially 0. Append `items`, then pass the returned `offset` on the next read. Drain remaining items after `done`. An expired log may be empty. Reading never takes control. |
| `runs` | Required `project`. Returns `rows` for the project and shared jobs, with one entry per execution or skipped occurrence. Optional `scope` is `project` or `installation`. See [run filters](#read-run-history). |
| `activity` | Optional `project`, `card`, `limit` (default 120, maximum 500) and `before` (exclusive event sequence). Newest first. A background event can carry `log_id` and `log_action` while the matching entry remains in `diagnostics`. Use `run` for agent session logs. |
| `diagnostics` | No fields. Recent operation logs across the installation. Each entry has an ID, action, state, build, start time, update time and steps. Completed operations include a finish time. A failed update can include a fixed local `reason` without CLI output. A manual job can include its run ID. See [Diagnostic log](SCHEDULES.md#diagnostic-log). |
| `check_scratch` | Supply `project_scratch_directory` as an absolute directory or an empty string for Hermes storage. Returns `ok` or a field `error` without changing the project. |
| `workspace_usage` | Optional `project` and `card` filters. Returns a map from non-deleted card IDs to allocated bytes across all Workers in each card’s saved folder. Uses `du -sk` (KiB precision) and caches measurements for up to a minute. A missing folder returns zero even if a previous size was cached. An inaccessible root or failed measurement returns null. |
| `merge.queues` | No fields. Returns `now` and one entry in `queues` per configured destination. Each has `id`, `name`, `branch`, `projects`, `paused`, approved `items` with their positions and actual run activity, and `recent` publications or returns. |
| `stats` | Optional `project`, otherwise all. Use `start` and `end` or `span` in seconds and a signed integer `step`. The current interval (`0`) ends at Now. Positive steps go back and negative steps go forward by whole intervals. Future intervals contain no recorded activity or samples. Returns timeline, usage and `validation` data. A task lane’s `running_worker` is true when its card currently has a running Worker occupying a slot, even when viewing a past interval. Each rejected reply records the field, category, attempt, Worker settings, pipeline revision, step, run and eventual outcome. See [token reports](#token-reports) for whole-run counts and completeness. Samples retain `disk_mib` for Hermes storage. Optional `cpu_temperatures_c` maps each recognized CPU sensor name to its reading in °C. A temperature refusal has `reason` set to `cpu_temperature` and records `hottest_cpu_c` and `temperature_limit_c`. Optional `workspace_disks` maps each additional device ID to `free_mib` and the IDs of its `projects`. Shared devices appear once. Only quota checks include `poll_seconds` (the expected spacing between regular readings) and `quotas.codex.primary` and `quotas.codex.secondary` with `remaining` (0–100 percent) and optional `minutes` (window length) and `resets_at` (Unix seconds). When pacing is enabled, `threshold` gives the percent allowed at the sample time under the current setting, if timing is available. A missing window has no reading. In current and future intervals, `codex_schedule` gives `sampled_at`, `next_check_at` and the estimated `pickup_at` in Unix seconds. The latter and `quota_window` are null when no window blocks work. A refusal with `reason` set to `codex_quota` records `quota_window`, `used_percent`, `threshold_percent` and `pickup_at` at admission. A scheduled Staff check that yields to Codex Workers has reason `codex_priority`. |
| `forum.list`, `forum.read`, `forum.members` | [Forum topics, posts and participants](#forum). |
| `memory` | `project` and `worker` name. Returns that Worker’s local project notes. |

Project configuration uses a `resources` list. Each GitHub repository has `type: github_repository`, a `name` in `owner/repo` form and its own destination `branch`. The [project scratch directory](CONFIGURATION.md#project-scratch-directory) is configured separately.

Try this minimal `template` request without credentials. It validates the document without contacting GitHub. All values are illustrative.

```json
{
  "action": "template",
  "data": {
    "config": {
      "name": "Widget",
      "operator": "alex",
      "label": "galere-main",
      "resources": [{"type": "github_repository", "name": "acme/widget", "branch": "main"}],
      "apps": {"default": {"id": 123456, "slug": "galere-acme", "installation": 987654}}
    }
  }
}
```

### Read run history

Call `runs` with the project ID or an empty `project` string for all projects. Omit `scope` to include installation jobs alongside project runs, or choose `project` or `installation` to see only that group. The newest page comes first. Filter by `worker`, `job`, `cause`, `state`, `result`, a text `query` and an inclusive Unix timestamp `since`. The `active` state includes all unfinished runs. Causes include `card`, `dialogue`, `schedule`, `manual`, `idle`, `evidence`, `forum`, `incident` and `template`. A Forum turn has `topic` and the topic title. Older jobs may have no recorded trigger. A skipped start has `state: skipped`, a reason and no run ID. If `log_id` is available, open its diagnostic entry. Use `session` for actual run IDs.

Set `limit` between 1 and 500, default 80. For the next page, send back `before` exactly as returned, including its cursor string. Keep the same filters. A null cursor means the end of the list.

### Token reports

For each run in `stats.timeline`, read `metrics.tokens` and `metrics.token_status` together. The count sums the available whole-call totals across attempts, even if the run failed. A provider total takes precedence. For additive reports without a total, Galère adds input and output from the same report. It never adds cached tokens again.

| `token_status` | How to read the count |
|---|---|
| `complete` | Every observed report supplied a usable total or both components. Zero is a known count, including when Galère stopped Ollama before inference. |
| `partial` | At least one report or attempt has a gap. Keep any available `tokens`. Component counts alone can be present without a usable total. |
| `missing` | No usable count was reported. |
| `unknown` | A zero from Hermes or a zero change in Copilot’s session counters can also mean the provider omitted usage. Without an independent measurement, the zero is ambiguous. |

A supplied Copilot total takes precedence over a sum of components. An explicit total of zero is complete for both the primary model and helpers. If an attempt with a known count is followed by an ambiguous zero, the run keeps the known count and becomes `partial`. Codex can replay the previous call on resume. An unchanged thread total with the same prior call contributes no new count. If the last call changes from a positive count to zero, Galère records that zero. When a tool call and its follow-up answer have only one fresh measurement, the run keeps that count as `partial`.

An absent status gives no completeness guarantee, including for historical runs. Keep their saved counts as recorded. For example, an attempt with 40 input and 8 output followed by a retry with only input contributes 48 tokens with `partial` status. Summing the run’s `input` and `output` fields would overstate the reported total.

Read `stats.usage` rows by project and agent. Each row now includes `token_status`. Previously an unreported group returned `"tokens": 0`. It now returns `"tokens": null` with the available status. A measured zero returns `"tokens": 0, "token_status": "complete"`. A group with a single status keeps it. Different statuses yield `partial` and retain the sum of all supplied counts. A running turn awaiting its first report is `pending`. A finished turn without a status counts as `unknown`. Merge checks have null status and count because they use no model.

Usage counts each overlapping run once, even during a reserved verification retry. `metrics.worker_finished` supplies the effective finish when present. Durations must overlap the window for positive time. Instantaneous reports include the start and exclude the end of the window. A newly started live run remains inspectable at the current time. The first claim sets the run’s heartbeat. A reservation that was never claimed stays out of the timeline and usage, even after a launch failure appears in `runs` history.

Copilot’s `copilot_usage` snapshot holds cumulative counters and request counts by model. Exclude it from sums. Galère compares consecutive requests from the same session and subtracts only comparable counters. An idle helper adds nothing. If the helper makes another request and its counters stay at the same values without a measured total, the run keeps the other models’ totals as `partial`.

A session’s component sums can include input and output from different calls. Galère keeps per-call totals when the file only repeats those sums. For example, 40 input and 8 output followed by 10 input alone give 48 tokens, 50 input and 8 output with `partial` status. For two calls with matching outputs, a last input strictly between zero and the total input can separate their inputs. If either call also has a streamed record, Galère keeps its reported total and counts the other call once. When the evidence cannot identify a complete call, Stats may have components and no total.

A zero in one Copilot session counter can mean that the provider omitted that component. Galère keeps the measured component and leaves the count partial unless a total or independent evidence supports the zero. On consecutive requests, a change from positive last input to zero with matching message output can confirm zero input. Last output resets to zero even when omitted. For example, after a 1 + 1 report, a correction with only 3 output leaves 2 tokens, 1 input and 4 output with `partial` status.

After a gap in request numbers, Galère uses the snapshot only as a new baseline. Even a matching message output can appear beside input carried over from a direct chat. Current per-call records still count. An output-only message adds to `output` and leaves the run partial.

### Preview a configuration edit

Use `documents` with the selected project and its latest configuration revision. The editor works with two strings in `files`, keyed by `project` and `workflow`. The `file` selector uses the same keys without an extension.

| `op` | Input and result |
| --- | --- |
| `status` | Returns `pending`, the file names (`project`, `workflow`) with changed template bases, and `different`, the saved prompt and definition paths that differ from the installed workflow. Use each project’s `revision` from `overview.projects`. |
| `updates` | Returns `null` if the accepted workflow template is current. Otherwise `changed` lists updated prompt and definition paths and `edited` lists those with differing local edits. |
| `open` | Returns the exact saved `files`, `revision` and the `base` and `installed` template IDs for each file under `templates`. |
| `validate` | Send `files`. Returns the expanded `config` for the two documents and checks linked choices. |
| `format` | Send `files` and the expanded `config` from a visual edit. Returns patched `files`. Keep the returned text for subsequent edits. |
| `compare` | Send `files` and `file`. Returns unified diffs for `changes` since save, `template` changes since acceptance, and the `local` draft compared with the installation. |
| `merge` | Send `files` and `file`. Returns proposed `text`, the installed `template` ID and a count of `conflicts`. The caller retains the original draft and resolves conflicts before saving. |

See the [file format](CONFIGURATION.md) for YAML examples. The expanded version 3 API object keeps the `steps` key for Worker operations. A pipeline position uses `step` for a Worker operation, `operation` for a built-in check or `wait` for a wait. The corresponding YAML keys are `operation`, `check` and `wait`. The API carries a Worker’s App alias in its `app` field. Project YAML stores these in `worker_apps`.

### Inspect a route

For the selected project, read `overview`. Each card exposes `pipeline` for the selected entry, `active_pipeline` for the current route and `node` for the step. The `selection` object describes queue routing. With `manual: false`, `automatic_pipeline` shows the current default for that type of card.

The card in `detail`, the Staff `cards` response and non-deleted `stats.lanes` share the current workflow facts, even for an earlier timeline window.

- `destination` contains the assigned `worker`, decision `wait` or automatic `operation`. It is null for a closed card or an unavailable step.
- `run`, `run_state`, `run_worker` and `run_purpose` describe the active run, or are null. The running Worker can differ from the assignment during a dialogue. While Galère holds a saved reply for verification, the card’s `run_state` stays `verifying` even when the supervisor reserves or claims the retry. This uses no Worker slot.
- `last_outcome` records the latest operation result for this generation, or null before the first result. `last_outcome_pipeline` and `last_outcome_step` identify where that result was recorded. Both are null before the first result or when the source is unknown.
- `closed`, `hold` and `stop` are independent. A step awaiting intervention has a `stop` of `blocked`, `stalled` or `invalid`. A [quiet host wait](CARDS.md#wait-for-a-quiet-host) sets `stop` to `quiet_host` and resumes automatically. In card details, the `quiet_host` object gives the [requested limits](PIPELINES.md#request-a-quiet-host) in `limits`, the earliest check time in `after` (Unix seconds) and an optional `reading` for display.
- `unmet` lists the `id`, `name` and `title` of each unmet prerequisite. The card's `waiting` lists their IDs. On a timeline lane `waiting` measures seconds in the selected window.

A card awaiting its first assignment has `snapshot: null`. At the first successful reservation Galère saves the reachable `pipelines`, `steps`, `loop_limit`, `workers`, `base_prompts`, `prompt_templates` and project `instructions`. Older snapshots can lack the template map. See [upgrade behavior](CONFIGURATION.md#upgrading-an-existing-workflow). The snapshot also includes `origin`, `active`, `state`, a content `revision` and the configuration Git commit in `version`. Version 2 graphs keep their inline steps and `signals`. Older archived cards retain their original format. A pipeline starting with an operator decision captures its definition on acceptance if no Worker has run.

For a smaller polling response, pass `compact: true` in the `overview` data. For each snapshot with a `prepared` field, combine `workflows[snapshot.revision]` with the fields on the snapshot. The default response and `detail` already include the full definition.

In `stats.timeline`, entries with `kind: "status"` mark a change at `at` within the selected interval. Each identifies the `project`, `card`, journal `seq` and `event`, recording `actor` and `initiator`. Changes with equal timestamps follow journal order. Count only `kind: "run"` entries when summing metrics. To find one attempt, match its `run` ID as well. A later stall can reference the same ID.

- A transition linked to a run uses its Worker as the initiator. A missing link target gives a null initiator. For verified GitHub approvals and feedback, `actor` is `GitHubManager` and `initiator` is `operator`. An automatic conflict scan that returns work for revision records GitHub Manager as both actor and initiator. Older Manager decisions without that evidence have a null initiator. Automatic reuse of a retained approval remains a scheduler action.
- A `pipeline.stalled` change includes a `details.cause` and identifies the stop requester, or the scheduler when retries run out. An unknown requester gives a null initiator. An applied termination by `RepairService` must match both card and run. A direct card status repair exposes only the resulting status in `details.target`.
- Other changes use the journal actor. The `details` object includes the recorded pipeline, step, result, destination, state, target and generation when available. A closure has `target: "Complete"`. A restart can have just a step and generation.
- A Worker request for a quiet host appears once as a Worker transition. Converting a block records a separate `host.wait` with the operator as initiator. Subsequent `host.resumed` and restored `host.wait` events identify the scheduler. CPU readings and repair or approval evidence stay out of mark details.
- Direct moves that change status include `details.from_status` and `details.to_status`, even when the pipeline and step names stay the same. A `card.route` receipt appears only when it records a direct move. Repeating the route, following an already recorded transition or reading an older receipt without evidence of a change produces no extra mark.
- Direct `plan.reconsider` moves include both steps. When a pipeline transition already records the move, only the transition appears. A `plan.cycle` observation appears only on entry into Blocked. Live queue changes (`pipeline.reselected`), returns to review (`pipeline.review_restored`) and entry into a conflicting decision (`pipeline.preflight`) identify both positions without creating a Worker outcome.

Use `activity` to inspect `pipeline.captured` and `pipeline.transition` for a generation. Each transition identifies the previous step, result and destination. Before the first reservation, local checks can advance a preview with a null revision. A `pipeline.loop` event records the position, limit and recent choices when a card stalls. The stalled card also exposes `loop` with `position`, `limit` and `path` until recovery.

To preview an unused step, pass `project` and a single `definition` with `worker`, `prompt` and `choices` to `preview`. To test a placement, supply the whole `config` with `pipeline: "develop"` and `state: "develop"`. The response includes the rendered step `prompt`, `contract` and JSON `schema`. Copy the sample task from the returned `links`. Send the same draft with `reply` set to the serialized string below.

```json
{"request":"preview","status":"report","links":{"task":"work:example","report":"work:example#findings"}}
```

The placement returns `destination: {"pipeline":"report"}`. At runtime Galère verifies the signed publication before transferring the same card. A standalone step has no destination. An invalid reply returns the diagnostic `error`, safe `field` path and rendered `correction` for that draft. For example, sending `{}` as the serialized reply gives the allowed results at `/status`. An invalid graph fails the request. This checks only the [local contract](CONTRACTS.md#worker-protocol).

## Operator actions

Send the action and current `build` to `POST /action`. Review the selected project and side effects before sending a write. Unlike a WebApp dialog, these operations have no second confirmation. Card commands, `say`, `resume` and `remove` can also trigger reconciliation and dispatch when scheduling is enabled.

### Connections and configuration

Run `check_prerequisites` once on opening [Prerequisites](SETUP.md#prerequisites) and again after setup changes. Keep this action out of the overview polling loop. It runs local probes and contacts GitHub when a key and App ID are available. It starts no model turn. A managed profile uses the default profile’s checks through the installation owner.

The result contains `ready` for new projects, `can_restore` for backups, `checks`, `apps` and `starter_workers` (the names in the supplied workflow). Each check reports `available`, `configured`, a `requirement` (`required`, `optional` or `at_least_one`) and an optional `error`. Git and GitHub CLI must pass. At least one of `checks.codex` and `checks.copilot` must pass. They share `group: "coding"` and include `model` when configured. For a standard project, one installation must grant Contents, Issues and Pull requests read and write access. Backups require Contents read and write access.

The `apps` list contains numeric IDs. An inspected entry can include a verified `slug`, a `backup` flag and an `error`. When restoring a backup, prefer `backup_error` if present. It describes only the permissions needed for backups. An ID alone means Galère stopped after finding a usable App or reaching the time limit. Pass `app_id` to check that entry first. Check the chosen App’s own result even when a different App makes `ready` true.

| Action | Required input and effect |
|---|---|
| `check_update` | Default profile and current top-level `build` required. Runs `hermes plugins check-updates --json` on demand. Returns Galère’s `status` of `pinned`, `current` or `available`, with full Git revisions `current` and `latest` for the latter two. |
| `update_plugin` | Default profile and current top-level `build` required. Send only `current` and `latest` from the confirmed offer in `data`. Rechecks the offer, runs `hermes plugins update galere` and verifies the installed Git revision, Python fingerprint and browser bundle. The new build reassesses local repairs just as it does after a native update. Returns `revision` and `build`. [Verify the running version](SETUP.md#verify-an-update) before retrying an interrupted request. |
| `check_prerequisites` | Optional numeric `app_id` to check first. Returns the readiness report above. No private keys, installation lists or tokens are returned. |
| `discover_app` | `app_id` (number) and `repository` (`owner/name`). Uses the saved key to read the App and that repository’s installation. Returns only `id`, `slug` and `installation`. |
| `verify` | Either a `config` draft or stored `project`. Returns one report per repository and assigned App with `repository`, `identity`, `ready` and `checks`. Each of `app`, `permissions`, `branch`, `operator` and the GitHub Manager’s `label` and `umbrella` has a `status` (`ready`, `missing`, `unknown` or `blocked`) and an optional `message`. The label is always checked. Backup access is separate. |
| `check_tools` | Optional `harness` (`codex` or `copilot`) checks only that coding tool. With `project` and no `harness`, check all tools selected by the current team and started cards. With neither field, return the first ready tool, preferring Codex. All forms check Git and `gh` and send no model turn. |
| `check_start` | `project`, reviewed `revision`, current scheduler `enabled` flag and `affected` list of active project IDs. Checks for changes while profiles were being prepared, before enabling a shared scheduler. Returns `true` if the reviewed state still applies. |
| `create` | `config` and optional `workflow` text. Supply the entire contents of a trusted `workflow.yaml` to use it from the first commit. Rechecks tools, scoped role grants, branches, operator and every repository’s intake and umbrella labels before writing a project. Creates local configuration Git and a paused project. Returns its ID. |
| `restore` | `config` with `apps` and `backup`. Supply a backup repository `name`, `backup` branch and `app` alias (default `default`). Checks tools and backup access, fetches settings and Worker notes, returns a new paused project ID. The saved document supplies the base branch. |
| `request_merge` | Send `project`, `revision`, `file`, the pre-merge string `ours` and the exact `text` and `template` from a conflicted merge. Starts a metered Repair Service turn and returns its run ID. Poll `merge_proposal` for up to 24 hours. Review the result before saving. |
| `configure` | `project`, current `revision` and either complete `config` or both YAML strings in `files`. Only with `files`, supply `merged` to accept template IDs for the corresponding keys after review, for example `{"workflow":"<template ID>"}`. Changes to the access requirements must pass a new repository check. Commits and returns the revision. Refresh and reconcile a stale draft before resubmitting. Preserve unrelated fields. For a single pipeline rename, include `rename_pipeline: {"from":"develop","to":"build"}`. For a combined edit, use `rename_pipelines: {"develop":"build","report":"analysis"}` instead. Each source must be removed, and each target must be a distinct new name with the same input type. Both forms update queued cards and future restarts while preserving active snapshots. |
| `memory` | `project`, `worker` and replacement `text`. Include `expected` with the previous note, even if empty, to detect intervening edits. Commits to project Git. |
| `sync` | `project`. Pushes backup and merges from the configured base. Empty string means success. On a nonempty message review the warning and backup state. |
| `assign_app` | Default profile and current envelope `build` only. Send `role` and a saved numeric `app_id` or null to clear. For `Technician` and `RepairService`, include the previous ID as `expected` (initially null). Changing the Repair Service assignment disables publication. For `GitHubManager` and `ProjectManager`, include `project`, `revision` and `repository` to save a repository override in project Git. |
| `remove_app` | Default profile and current envelope `build` only. Send a numeric `app_id` after confirming removal. Deletes the saved key from Hermes only if no project or service uses it. |
| `repair_access` | Default profile and current envelope `build` only. Provide `enabled`, the current `repair_app` from overview as `expected` (initially null) and, when enabling, the assigned numeric `service_apps.RepairService` as `app_id`. Checks the repository grant before enabling. Disabling retains the assignment. |
| `repair_apply`, `repair_publish` | Default profile and current envelope `build` only. Send the Galère repair `id` and its exact candidate `revision`. Manual application of a draft requires stopped automation and no outstanding runs. To publish a proposed or applied patch, include the verified `repair_app` as `app`. [Review the patch and publication contents first](SETUP.md#review-a-local-repair). |
| `merge.pause` | Supply `destination` from `merge.queues` and Boolean `paused`. Pauses or resumes the branch across all projects. |
| `settings` | Complete installation `settings`. Supply `expected` with the previous settings to prevent overwrites. Changes affect all projects. Set `codex_allowance_percent` to a positive integer (including above 100) to [pace Codex Workers and scheduled Staff using the Codex subscription](SCHEDULES.md#machine-limits). The default is 0 (off). Set `codex_recheck_minutes` to a positive whole number for regular quota checks (default 15). |
| `profile` | `role`, plus `project` for `GitHubManager` and `ProjectManager`. `Technician` and `RepairService` are shared. Provisions a managed Hermes profile. |
| `scheduler` | `enabled` and optional `minutes` (1, 2, 5, 10, 15 or 30). Controls the shared Hermes cron job, including backups and maintenance. Starting checks prerequisites and unpaused projects. An unavailable configured project scratch directory pauses the affected project. Stopping preserves individual pause flags. |
| `pause`, `resume` | `project`. Pause stops new turns. Existing turns can finish. Resume requires a paused project, current tools and fresh repository checks. Supply the reviewed `revision` to reject concurrent edits. The WebApp also sets `require_scheduler: true` to keep the project paused if scheduling was disabled during startup. Use the WebApp for provisioning. |
| `run` | `project` and `job` schedule name. Requests one turn, even on a disabled schedule. Returns the run ID or null on a skip. Check occurrences for the reason. |
| `remove` | `project`. Stops its work and removes local checkouts, configuration and managed project profiles. Verify backup first. If removal is deferred, retry after the scheduler collects saved results and any Ollama background commands exit. If still stopping, wait for the runs to exit before retrying. |

For `verify`, `ok: true` means the report is available. Require every group to have `ready: true`. A scoped App failure can leave dependent rows `blocked`. A 404 for the label is `missing`. Network, access or other inconclusive responses are `unknown`. Neither permits activation. A refused `create`, `configure` or `resume` can include the same report array in `checks` alongside the error. No client-supplied result can bypass these checks.

### Cards and conversations

On `card.create` or GitHub Manager `intake`, omit `name` to use the [project rule](CARDS.md#card-names). Otherwise give 1–64 ASCII letters, digits, dots, underscores or hyphens starting with a letter or digit. The project prefix and dash are optional on input. Creation resolves collisions by adding `_1`, `_2` and so on. Repeated intake preserves the existing name. To rename, pass `name` to `card.edit`. An occupied name rejects the edit.

Supply `project` and, except when creating, `card`. Use the card name or ID from `overview` or `detail`. Changes to external work stay in the linked source. Read the updated card after any transition.

| Action | Additional fields and effect |
|---|---|
| `card.create` | `title` and `links` mapping names to context strings. Optional `name`, `priority` (integer −9999 to 9999), `pipeline`, `dependencies` (names, IDs or project issue URLs) and `require_closed` (a subset of those prerequisites). Omit `pipeline` for the current project default at first dispatch. A name selects that pipeline explicitly. Returns the ID. A GitHub issue URL under `task` can return its existing card. |
| `card.read` | Pass `card.generation` as `generation`, the top-level `decision_revision` from the same `detail` response and boolean `read` while the card awaits operator attention. The card exposes `decision_read` only while eligible. Opening it in the dashboard sends `false` if previously read. |
| `card.ci` | While `detail.ci_choice` is true at approval or in the queue, pass `generation`, `decision_revision` and `ignore_failed_ci` as `true`, `false` or `null` to inherit. The `detail` response includes this override and `project_ignore_failed_ci`. Wait for any active merge attempt to finish before changing the override. |
| `card.dormant_suite` | Pass `generation` and `decision_revision` from `detail` when no merge attempt is running. To confirm a dormant suite while `detail.ci_choice` is true, use `dormant: true`, pass `url`, `head` and `branch` from `delivery_ci`, and use the selected problem’s `empty_suite` as `suite`. To withdraw during approval, between merge attempts or on a blocked merge card, use `dormant: false` and select the entry from `detail.dormant_suites`. Pass its `url`, `head` and `branch`, and use its `id`, `app` and `updated_at` as `suite`. Withdrawal uses the saved entry and works even when live CI data is unavailable. After a change, refresh `detail` for the latest decision revision. |
| `card.track` | `project`, `card`. Convert an idle, open GitHub card with the `umbrella` label and no operator agreement into an umbrella card. Preserves its ID and history. Releases checkouts and withdraws the previous approval request. |
| `card.edit`, `card.dependencies` | Edit supplied fields or replace `dependencies` with the complete list. An empty array clears prerequisites. Optional `require_closed` replaces the subset that must close before work starts. Cycles are refused. Keep the original issue link. On edit, supply a pipeline name to select it or `""` to resume automatic routing. Omit `pipeline` to keep the selection unchanged. An active snapshot stays fixed. |
| `card.take`, `card.release` | Hold for operator conversation, then explicitly return to automation after work and queued messages finish. |
| `say`, `discard` | For a controlled card, queue `text` for a `session` ID or discard a queued `message` ID. `session` is different from the individual `run` ID used for log reads. |
| `card.park`, `card.unpark` | Release checkouts while reserving the issue, or return to eligibility with clean checkouts and any retained thread history. |
| `card.terminate`, `card.retry` | Request cancellation of the active turn, or retry a blocked or interrupted step after resolving the cause. |
| `card.quiet_host` | Move a [blocked benchmark](CARDS.md#wait-for-a-quiet-host) into a CPU wait. Pass the top-level `quiet_host_run` from `detail` as `run` and the [Worker CPU limits](PIPELINES.md#request-a-quiet-host) as `limits`, for example `{"max_busy_cpus":0.5}`. A null `quiet_host_run` means the action is unavailable. The write checks the same blocked result again and refuses a hold, active turn or linked question. |
| `card.route` | Request revision at a delivery decision or reassessment of an umbrella. To choose a step, use `card.restart`. |
| `card.repair` | Replace an interrupted pipeline with `pipeline` and optional `worker`. This clears ordinary acceptance. A report discussion stays with the Architect. Repair can restore that assignment without bypassing the decision. Repairing an invalid entry before the first reservation keeps the card in the live queue. |
| `card.accept`, `card.close` | Local cards only. After review, approve without remote delivery (`delivery: false`). Close after verification. GitHub-linked cards require approval and closure through the external process. |
| `card.restart` | Clear sessions and approval, save the previous nonempty card scratch directory and queue the latest workflow. Omit `step` to use the entry. To select a starting step, use a key from `detail` → `restart.steps`. Pass `restart.pipeline` as `pipeline` alongside `step` to reject a changed pipeline name. The `workspace.saved` event identifies the recovery folder and checkouts. |
| `card.delete` | Clear session associations, remove active checkouts and release the issue for fresh intake. Neither restart nor deletion undoes a published change. |

For these decision controls, refresh `detail` after a transition and let the operator confirm any new choice. For example, an earlier `card.ci` request with `{"generation":1,"ignore_failed_ci":true}` now requires `{"generation":1,"decision_revision":4,"ignore_failed_ci":true}` if the displayed revision is 4. A delayed request cannot mark the next decision read or change its CI setting, even if the PR URL and generation stay the same.

If `card.park`, `card.restart` or `card.delete` reports a saved result or a running Ollama background command, the action did not take effect. Retry after the scheduler collects the reply and the card’s commands exit.

### Coding tool checks

A single-tool `check_tools` result includes `model`, `approval: "never"` and `access` (`dangerFullAccess` for [Codex](SETUP.md#how-codex-runs), `allow-all` for [Copilot](SETUP.md#how-copilot-runs)). Both CLIs return `models`, a map from available model IDs to effort levels supported by Galère. A custom Codex provider can supply a default outside this map. In that case leave the Worker’s model blank to use the provider default. An empty list means the model manages its own reasoning. For a mixed project the result is `{"harnesses":{"codex":{…},"copilot":{…}}}`.

At project creation the supplied `workflow` or `config.workers` controls the choice per Worker. With neither field, the starter team uses the first ready CLI. Starting a project rechecks every required CLI, model and reasoning level. A running project also checks newly selected tools, models and reasoning levels before committing a workflow edit. A tool needed by a started card must remain available until that card finishes or restarts.

## Worker sessions in a terminal

Use `hermes galere-session WORKER CARD [--take | --release]` as the default Hermes user. Match the Worker to the current card generation and use the card name, full ID or an ID prefix unique across projects.

| Mode | Effect |
|---|---|
| No option | Read or follow the Worker’s latest retained Galère run. |
| `--take` | Place the same hold as `card.take`, wait for the active turn on this card, then run `codex resume` or `copilot --resume` with the saved thread, local checkouts and Worker access. Requires a terminal. |
| `--release` | Perform `card.release`. A connected terminal, active turn or queued message prevents release. |

While a terminal controls the card, `say`, scratch directory removal, restart and project removal are unavailable. An interactive conversation uses no scheduled slot. It produces no workflow reply. Even an interrupted launch can leave a hold once `card.take` succeeds. [Connect and return a card](CARDS.md#connect-in-a-terminal).

## Key import and terminal

Use **Import .pem** or `hermes galere-import-key --help`. Only the interactive terminal accepts a path. For a pipe, give `--app-id` and send the PEM contents on standard input. `--replace` explicitly permits replacing that App’s key across all projects. A failed or cancelled import exits with a nonzero status. Declining a replacement leaves the current key unchanged. `hermes galere-pulse` is an internal scheduler entry point and can launch work.

The WebApp sends `POST /github-key` with `app_id` (decimal ID), `pem` (one unencrypted RSA PEM up to 64 KiB), `replace` (boolean) and the current `build` as JSON. Use localhost or HTTPS and the default profile. Start with `replace: false`. `ok: true, saved: false` requires operator confirmation before replacement. Only `saved: true` confirms the store read back the imported value. `ok: false` returns an error. Never persist the request, filename or path. [Verify access](SETUP.md#review-the-connection) separately.

## Forum

See [Talk to Staff in Forum](FORUM.md) for the operator workflow. Both the WebApp and `galere_staff` use the following actions. The server identifies the author. A project profile always uses its own project. Shared Staff can supply a project ID. Staff can list and read only topics they participate in, even with a known topic ID. The operator can browse all topics and join an open discussion before contributing.

The WebApp’s `overview` returns the operator’s installation-wide `forum` summary and a `project_forum` summary for the selected project (null without a project). Each counts `open`, `unread` and `closed_unread` topics involving the operator. Its `rows` include up to five open or unread topics in order of latest activity.

| Read action | Input and result |
|---|---|
| `forum.members` | Optional `project`. Returns `you`, available `projects` and `members` with `name` and `ready`. Include a project to address its managers. |
| `forum.list` | Returns `rows` in order of latest activity. Set `status` to `open` (default), `closed` or `all`. Optional `mine` and `unread` booleans, `project` (empty for installation topics), `card`, `run`, `repair` and `query` (up to 200 characters in the title or posts). Default 40 rows. |
| `forum.read` | `topic`. Returns participants, context links, `latest` and the latest 30 `posts` in chronological order. Each post has a `seq`, author, timestamp, body, mentions, delivery states and a closing flag. Each post also has a `reads` array of `{member, at}` entries, one per Staff role ordered by first fetch time (Unix seconds). The Staff tool records reads for exactly the posts returned on any page. Only the newest page marks the topic seen for the caller. The WebApp read has no side effects. |

For both paged reads use `limit` from 1 to 100 and pass the returned `before` cursor to read older records. A null cursor means the end. The `overview` summary counts the operator’s open, unread and closed unread topics across projects.

| Write action | Input and effect |
|---|---|
| `forum.create` | `body` (1–8,000 characters) and at least one recipient. An optional `title` can contain up to 180 characters. For a missing or blank title, Galère uses up to 100 characters from the opening line after leading mentions. Optional `project`, `card`, `run`, `repair` and HTTP(S) `url`. Context must match the project. Returns the topic ID. An identical open request from the same author returns the existing ID. |
| `forum.reply` | `topic` and `body`. Optional recipients. To invite a manager to an installation discussion, also pass `invite_project`. This binds the topic to that project. |
| `forum.close` | `topic`, optional final `body` and `through` set to the last `seq` read. A newer reply prevents closure. Ends the discussion and cancels pending mentions. |
| `forum.join` | Operator only. `topic`. Join an open Staff discussion. |
| `forum.seen` | WebApp only. `topic` and `through`, the sequence of the latest post displayed to the operator. |

Address participants using `@Operator`, `@GitHubManager`, `@ProjectManager`, `@Technician` or `@RepairService` in the message, or supply `mentions` as an array of names. A mention in a new topic or reply adds that person with access to previous posts. Mentioning Staff can start a model turn. Replies without mentions remain visible without requesting a turn. Closing notes never request turns. Forum actions cannot approve delivery, change a card or install a repair.

Earlier `question`, `card.question`, `resolve`, `escalate` and `intervention` calls have been retired. Use a topic for a question, a reply mentioning the next participant for a handoff, and `forum.close` to finish. [Storage upgrades](CONTRACTS.md#ownership-and-persistence) preserve the last stored requests.

## Staff tool

The registered `galere_staff` tool resolves the active Hermes profile. [Edit its descriptions and action help](CONFIGURATION.md#installation-staff-and-shared-tools) independently of the allowed actions. Start with this input.

```json
{"action":"help"}
```

On success the decoded tool result contains `ok: true` and `result`. Help includes `role`, `project`, `actions` with field descriptions and `first_read`. The Project Manager starts with `configuration`. The GitHub Manager starts with `cards`. Shared Staff start with `health`. On a Forum turn, `first_read` supplies `forum.read` with the assigned topic ID. Read the topic and respond there. Use card names or full IDs for Galère actions. Ordinary commands run through the Hermes terminal. A failure returns `ok: false` and `error`.

Before a regular GitHub Manager turn, Galère checks pending report decisions and refreshes umbrella plans. The Manager uses the supplied `gh api --paginate` command for each repository to list open issues with the configured intake label and exclude pull requests. The `intake` action checks the issue state, label and authorization again before creating or reopening a card.

Compare the results with `cards`, including active cards whose label has changed. Each card includes its `source`, `links`, `destination`, `reason`, `acceptance`, `dependencies`, `require_closed` and `waiting`. Use `forum.list` with the card name or ID to find related discussions. A Forum mention only requests work on its topic. Both regular and Forum turns get App-specific `gh` commands for reads. Direct chats receive no App configuration.

Both the GitHub Manager and the Technician can supply card names, IDs, full GitHub issue URLs or current delivery PR URLs in `dependencies` and its optional subset `require_closed`. PR URLs and new Technician selections must identify exactly one card in the project. Galère resolves references and validates the graph in the same transaction. A tracked prerequisite uses its card ID. The Manager can also record a configured repository’s issue URL before it has a card.

- **GitHub Manager** can include these fields in `intake` for a new or reopened issue. Repeating intake for an open card leaves it unchanged. To reconcile a tracked card, call `dependencies` with `card` and the complete prerequisite list. Omitting `require_closed` preserves this requirement for retained edges. Use `require_closed: []` to allow stacking on all dependencies. Check `waiting` before calling `retry` once for a Worker blocked solely on those prerequisites.
- **Technician** reads the Worker’s `reason`, `active_pipeline` and `node` in `health.problems` and checks `cards` for the project. Use `dependencies` with `project`, `card` and the reported prerequisites. It adds requirements and retries the blocked step into a [dependency wait](CARDS.md#priority-and-dependencies) in one transaction. It preserves existing edges and closure requirements. The card must have no hold or linked operator question. At least one supplied prerequisite must still prevent dispatch. Verify `waiting` with `cards`. No separate retry is needed.

For example, the Manager can submit this intake request when issue 37 was delivered before installation.

```json
{
  "action": "intake",
  "data": {
    "issue": "https://github.com/acme/widget/issues/42",
    "dependencies": ["https://github.com/acme/widget/issues/37"],
    "require_closed": ["https://github.com/acme/widget/issues/37"],
    "merge_evidence": {
      "https://github.com/acme/widget/issues/37": ["https://github.com/acme/widget/pull/40"]
    }
  }
}
```

For an issue without a card, `require_closed` requests verification of the integrated result. Use `merge_evidence` on `intake` or `dependencies` to identify every delivery PR. New intake rejects evidence for an issue outside the selected merge requirements. On reopening, you can update the PR list without repeating the prerequisites. Omission retains the selected PRs for an unchanged merge requirement. An empty PR list clears the previous evidence and leaves the merge unverified. Changing only the capitalization of a repository name preserves the wait and its PRs. The Manager checks [completion and integration](CARDS.md#prerequisites-from-before-installation) using GitHub. Direct chat edits can leave checks pending until the next scan.

The canonical issue URL appears in `dependencies`, in `require_closed` for a merge wait and in `waiting` while unresolved. The card’s `issue_dependencies` maps each URL to its status, merge requirement and PR links. Successful checks include `verified: true`, the target branches and any verified merge commits. When a local card takes over, its ID replaces the URL in the lists.

A [Developer report without a PR](CONTRACTS.md#report-discussions) transfers the card to the report discussion pipeline. Use `active_pipeline` and `node` to locate the configured step. Its links include `report`, `proposal`, optional `feedback`, final `approval` and verified `plan` links after closure. The link map is locked during this discussion. The `proposal` notice opens the latest Architect comment. When `destination.wait` is `proposal`, supply the operator’s latest issue reply to `feedback` as `evidence` or to `confirm` as `comment`. The Architect handles revision and closure. `card.route` and local acceptance are unavailable.

For objective operations, `catalog.publications` includes [two choices for further work](CONTRACTS.md#worker-publications). Use `publish: worklist` for a signed checklist with outstanding tasks and `publish: gaps` for a review requesting changes. The preview validates the required `links.plan` or `links.report` field. Source lookups and signature checks happen during execution. Neither publication supplies evidence for the next approval.

Umbrella cards expose an ordered `plan.children` list of source links and `plan.remaining` from the last signed checklist. `subtasks` maps each required link to its latest outcome. `unfinished` identifies unresolved links. The `plan` object is empty until a matching plan is read. Members expose `parents` (card IDs), `position` and `effective`. Galère refreshes plans before each scheduled Manager turn. `card.route` on an umbrella card requests reassessment and invalidates the current closure decision. [Planning and evidence](CARDS.md#umbrella-issues) explain the contract.

When `destination.wait` is `objective`, use `links.report` for the latest independent review and `source` for the umbrella. The optional `objective_closure` shows the last observed closure or a `reason` it cannot establish consent. Call `confirm` with just `card` for a qualifying completed closure. Otherwise supply the permalink of a fresh operator approval as `comment`. Use `close` at the closure step even if GitHub already shows the issue as closed.

### Local state repair

Only the managed Repair Service can call the following `galere_staff` actions. They are unavailable during a YAML merge proposal.

1. Call `state.inspect` without data for the supported objects, key fields and writable fields. Supply a `kind` and exact `key` object to get current values and a revision. For example, use `{"kind":"cards","key":{"id":"<card ID>"}}`.
2. Call `state.propose` with that kind, key and revision, a `changes` object containing only the new field values, and a `reason` with evidence, impact and rollback. This records a `repair.requested` event and returns the ID of an operator review topic. Identical pending requests reuse it.
3. After the [operator authorizes the proposal](SETUP.md#review-a-local-repair), call `state.apply` with only `topic`. The latest post must be the operator’s exact authorization in that open topic. The service rechecks the object and build, updates local state, records the authorization post and change in `repair.applied` and closes the topic in one transaction. Repeating an applied request returns `{"changed":false}`.

The operator can override ordinary workflow transitions. A card revision includes its generation and expanded saved workflow. Held and running cards cannot be edited. Setting the phase to `closed` uses normal local closure bookkeeping. No GitHub reads, writes or automatic delivery verification occur here. Credentials, profile grants, audit events and arbitrary SQL are outside the tool.

### Project configuration repair

The managed Repair Service can edit an existing project through `galere_staff` with the operator’s project editing permissions, including merge checks and generators. Template proposal and automatic patch reassessment turns have narrower permissions and cannot save project settings.

1. Supply `project` to `configuration` for the current config and revision. Use `documents` with the same read and preview operations as the WebApp for YAML.
2. After testing, call `configure` with `project`, the current `revision` and one of `config` (complete object), `files` (both YAML documents) or `changes` (complete replacements for selected top-level fields). For instance, `changes.resources` replaces the entire repository list. Keep the other repositories, commands and identity mappings.
3. The normal project save validates settings, checks changed access and rejects stale revisions. It returns the saved Git revision and records `config.updated` with actor `RepairService`. Verify and report the change in Forum.

A missing generator stops the [merge queue](CARDS.md#merge-queues) with `missing_generators` in the run metrics. The scheduler retries that step only when the approved PR head and destination still match the run and the destination has all those names. Other blocks need a separate retry after verification.

### Galère code repairs

Only the managed Repair Service uses these `galere_staff` actions. Each checkout has normal terminal access to the host. The owner-side [publication action](SETUP.md#review-a-local-repair) is separate.

| Action | Data and effect |
|---|---|
| `repairs` | Read the latest 50 repairs, one record by `id`, or all matches for a `status` such as `postponed`. Each includes evidence in `details` and a decision `history`. |
| `prepare` | Supply `title` and optionally `project`. Returns a new repair `id`, checkout `path`, baseline and build. For an update correction pass the earlier ID as `replaces`. For a postponed fix also supply the newer incident `topic` mentioning Repair Service. |
| `propose` | Supply `id`, `diagnosis`, `test`, distinct `before` and `after` observations and `rollback`. A Galère proposal with `install: true` or a linked replacement activates automatically. Other proposals remain drafts. No publication occurs. |
| `assess` | For a pending review, send the original `id`, `decision` of `closed` or `postponed` and the test evidence in `assessment`. A verified replacement instead marks the original `superseded`. |
| `retain` | Send a draft or investigation `id` and `assessment` to archive it for reference. |

During a post-update turn, `help.first_read` points to the assigned repair. The `repairs` action requires the assigned `id` during that turn. A list request such as `{"action":"repairs"}` must use `{"action":"repairs","data":{"id":"<assigned ID>"}}` instead. The turn can inspect health and history, prepare and propose a linked correction or record a decision. State overrides, publication and Forum writes are unavailable in that turn. A summary alone leaves the review pending.

If automatic installation fails, the proposed candidate is retained for reference. Suppose the assigned repair is `R1` and the failed candidate is `C1`. Repeating `propose` with `id=C1` will fail. Call `{"action":"prepare","data":{"title":"Retry the correction","replaces":"R1"}}`. Apply the correction in the new checkout, rebuild with `npm run build --prefix ui`, repeat the tests and call `propose` with the new candidate ID and updated evidence.

### Hermes repair pull requests

These actions belong to Repair Service and are disabled during template merges. The [operator review](SETUP.md#publish-a-hermes-repair) is independent of local patch review and card approvals.

1. Call `prepare` with `title`, `source` set to `hermes-agent` and the `project` configured for `NousResearch/hermes-agent`. The result includes the repository, branch and fetched baseline. Omitting `source` still copies the installed Galère plugin. Test in the returned checkout, then use `propose` with `id`, `diagnosis`, `test`, `before`, `after` and `rollback`.
2. Call `upstream.review` with `id` and separate public strings for `title` (160 characters), `problem`, `fix` and `tests` (2,000 characters each). The result is a Forum topic ID. An identical open request reuses the topic. Close it before changing the text.
3. After authorization call `upstream.publish` with only `topic`. The owner profile checks the App grant and creates a single commit from the reviewed changes. The service verifies the remote tree, parent, commit message, PR author, branches and text. It returns `url` and `head` and saves them as `pull_request` and `upstream_head` on the repair. Repeating a completed request returns the saved result.

The audit trail records the proposal in `repair.upstream_requested`, each attempted GitHub write and authorization post in `repair.upstream_write`, and the verified result in `repair.published`. A partial attempt can leave a public branch. Retry the same topic to check for that branch and any existing PR, including closed ones. The service refuses conflicting evidence and never force-pushes, reopens or merges.

For exact schemas and transition checks see [configuration](../galere/config.py), [operator services](../galere/service.py), [card commands](../galere/cards.py) and [Staff roles](../galere/staff.py).
