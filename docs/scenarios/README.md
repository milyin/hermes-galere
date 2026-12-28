# Writing a Galère scenario

These are runnable fixtures for the [testing harness](../TESTING.md). The [JSON Schema](scenario.schema.json) describes the common structure. The fixture supplies the vocabulary at the edges of the system. The names below are test observations and inputs, independent of the implementation's API spelling.

## Reading the steps

In the [restart case](gateway-restart.yaml), the following steps open a card, find the actual Developer request and answer it eight virtual seconds later. The full file interrupts the gateway between these steps.

```yaml
- {at: 0, send: operator.create}
- {at: 0, expect: worker.request, match: {worker: Developer}, count: 1, as: dev}
- {at: 8, send: worker.reply, with: {request: $dev.request, result: ready}}
```

The second step is an assertion. It cannot start a Developer. If Galère dispatches twice, the case fails before the simulated Worker can answer.

- Use one document per scenario. The filename matches its unique `id`. Use plain YAML with JSON-compatible values. Reject duplicate keys, executable tags and unknown fields. Resolve references in memory. Treat origin references as citations and never fetch them during a run.
- Each entry in `cases` runs the whole scenario in its own empty environment. With no entries, run once. A whole value like `$case.available_mib` takes the named parameter's type. No expressions or arbitrary commands. Only the fixture’s fixed link tokens expand in comment text.
- `at` is elapsed virtual time in seconds, with optional fractional seconds. Times cannot decrease. At the same instant, preserve file order. A check reads the current state without advancing time or consuming a record.
- `send` delivers an external input with optional `with` fields. `expect` counts matching records. Omit `match` to count all. Supplied fields require exact typed equality, including list order. Require `count` even for zero.
- `as` binds exactly one observed record for later steps. `$dev.session` uses that record's session. Reject duplicate, forward or missing references. Reserve `case` for parameters. A reply is addressed to one still-pending request. Only explicit redelivery can reuse a completed request.
- The fixture validates the operation, available fields, payload and actor. A pending request may be observed at the end of a test. Any pending request must have been checked. The last step ends the case. Tear down the fixture without advancing to future jobs.

## Version 1 fixtures

Fixtures start on 5 January 2026 at 00:00 UTC. Defaults are one project, one Worker slot, healthy resources, a 1,024 MiB memory floor and the Developer → Reviewer pipeline. Use a fixed ID sequence that continues across restarts and no jitter. Track requests and effects in a test log outside the gateway. The test log and simulated harness survive a gateway crash.

**`card`** starts empty with no Staff jobs. `operator.create` submits one ordinary card with an opaque work link using the operator API. A new eligible card or a successful handoff wakes the scheduler. Supply periodic wakes explicitly in this fixture. A refusal must leave the card available for the next wake. No background retry is due before the wake in the memory case.

**`github`** adds one simulated repository, an operator, a collaborator, one App and a GitHub Manager job due every 60 seconds. It starts with no issues or PRs. The project selects the default pipeline for label `build`. The built-in merge check requires operator agreement. Identifiers `I`, `P` and `h1` refer to synthetic records in this fixture. The adapter translates them to ordinary project links and revision identifiers.

**`forum`** extends `github` with a managed Project Manager, Technician and Repair Service. The [Forum handoff](forum-handoff.yaml) starts with a reviewed PR. The Manager asks the operator about approval, invites the Technician and receives the final answer after a restart. Each Staff request runs with its own registered identity. Only the later source approval allows the merge.

**`scheduled`** has two Worker slots and a single Architect job called `plan` due every 60 seconds. The first occurrence is at second 60. A successful scheduled reply completes the occurrence without creating a card. The test checks session reuse by counting all prompts sent to the first session after the second run begins.

**`planning`** uses one Worker slot, a Manager scan every ten minutes and a daily Architect. The [umbrella replay](umbrella-tracking.yaml) starts with a reviewed breakdown. A simulated operator adds the required label and converts the card. The next pulse starts the Architect. The Manager's `reconcile` script reads the signed plan and intakes the selected issues. The harness checks which of two tasks starts first. `A` and `B` are distinct issue URLs. `effective` and `position` expose the priority and order used for dispatch.

**`polled-intake`** has a GitHub Manager job called `intake` due every ten minutes. In this fixture, the [delayed intake replay](delayed-intake.yaml) supplies each scheduler check explicitly with `scheduler.wake`. Reaching a due time alone cannot start the Manager. This lets a test separate when a job was due from when the gateway actually checked it.

### Custom project settings

Use the optional `project` block to run the fixture with your own Workers, shared `steps`, `pipelines` and `loop_limit`. The runner merges nested fields into the fixture before project validation. A list replaces the original list. Quote `"on"` in YAML so it is read as the name of the routes field. See [conditional testing](conditional-testing.yaml) for the Developer’s `needs_benchmark` choice, the Tester step and a missing-field correction. The [rework loop](rework-loop.yaml) follows repeated development and review through a gateway restart and checks the automatic pause before another turn. Do not copy real operator names, keys or repository details into a fixture.

To test a change made during work, send `operator.workflow` with the changed `workflow.yaml` fields. Galère saves the merged configuration through the operator API and Git. The [workflow at dispatch replay](workflow-at-dispatch.yaml) starts two cards in a single slot, changes Reviewer from Codex to Copilot, changes its model and reasoning level and adds a new result. After a gateway restart, the first card keeps its original review. Only the second card can return `missing_evidence`.

### Input vocabulary

| Input | Meaning |
|---|---|
| `operator.workflow` | Merge the supplied fields into the current workflow. Use `operations` for definitions and a matching `"on"` destination at every use of a new result. |
| `host.memory`, `health.sample`, `scheduler.wake` | Change the probe's `available_mib`, request a periodic measurement, or notify the scheduler. Only Galère can decide admission. |
| `gateway.crash`, `gateway.start` | Drop the running gateway without graceful cleanup, or boot a fresh instance. The simulated harness keeps its own time and result storage. |
| `merge.start`, `merge.finish` | Observe a native queue reservation, then deliver its successful completion after the simulated forge write. No Worker or model session is created. |
| `worker.reply` | Deliver either `raw` bytes unchanged or a fixture-encoded valid result for the specified request. A reply can include replacement links and a `reason`. Exercise a missing field by leaving it out. Omitted links keep the current links. `blocked` includes a synthetic diagnostic. |
| `worker.redeliver` | Deliver the saved completion again with the same identity, without running a Worker. |
| `github.open`, `github.approve` | A person opens an issue or approves a specific PR revision under the supplied account. |
| `github.label`, `operator.track` | Apply a source label and explicitly convert an existing card through the operator API. |
| `github.comment` | Post `text` at a positive comment `number` on `issue`. Supply a live `request` for a signed Worker comment or `actor` for an operator or collaborator. In comment text, `{A}` expands to issue A and `{I#1}` to the first comment on I. Named result links accept the same identifiers without braces. |
| `github.plan` | A scheduled Architect publishes a signed tracking comment with a priority and an ordered array of child issue references. |
| `github.publish`, `github.report`, `github.merge` | The Worker or queue run acts in the simulated repository under the identity it received. Only an active queue run can merge. Check that the request is live and its actor, links and revision fit the action. Record all attempts, including duplicates. |
| `operator.reply` | In the Forum fixture, post a `body` on a `topic` as the operator. Address a profile with an @mention. |
| `staff.post` | In the Forum fixture, use a pending Staff `request` and a `body`. Supply a `title` and optional `card` to open a topic during a Manager scan. In a turn requested by a mention, the actor reads and replies to the assigned topic. Use `close: true` for a final note. The next scheduler wake can deliver new mentions. |
| `staff.reply` | Supply scripted model responses to the active Manager turn. Require the registered tools to execute and check their returns. |

The Manager scripts read issues and PRs from the simulated GitHub service and obtain card state through `cards`. `intake` requests a card for I using the same source identity on both passes. Accept a reported duplicate or a reference to the existing card. `inspect` reads the collaborator's approval and makes no authorization request. `confirm` references the operator's approval of P at h1 and submits the Manager's confirmation. `close` verifies the landing and submits closure through the ordinary external and card interfaces. A missing source record or tool error fails the script. The test scripts supply the Manager's interpretation explicitly.

The [report discussion](report-discussion.yaml) uses `revise` to pass the latest operator correction to the same Architect and `approve_plan` to confirm the final proposal. The scenario runner sends these judgments through the real Staff tool. The replay verifies session continuity, each issue’s state and the absence of a code review or merge.

The [integrated baseline](integrated-baseline.yaml) uses `stack` to admit A with the reviewed change I as a prerequisite. A Developer discovers that a benchmark needs the merged result and publishes the reason. The `wait_for_merge` script reads the comment, sets `require_closed` for I and releases the block once. Repeating that scan across restart and approval must leave A waiting until I closes. The original Developer session then receives the next turn.

### Observation vocabulary

| Scope | Observations |
|---|---|
| All events through the current step | `worker.request` (request, Worker, run, `harness`, `model`, `effort`, session, purpose, links and alphabetically sorted `choices`), `worker.attach` (successful recovery of a live run), `staff.request` (one scheduled turn or Forum mention), `admission.refused` (exact reading and threshold), `result.applied` (committed result), `result.invalid` (reply validation error), `pipeline.captured` (card, generation, pipeline, first step and revision at reservation), `pipeline.transition` (source, result and destination), `github.writes` (App write attempts by action). |
| Forum fixture | `forum.topics` (topic ID, title, linked card, participants, number of posts, closed and unread flags) and `forum.posts` (sequence, topic, time, author, body, mentions and closing flag). |
| Current views | `cards` (one row per card, including `captured`, `active_pipeline` and the current `node`), `active` (current Worker runs), `slots` (one row per project), `timeline` (Stats entries), `samples` (resource history), `occurrences` (schedule history by job and due time) and `github.issues` (repository state). |

Every event has an `at` timestamp. `worker.request` counts distinct outgoing prompts, including repeated submissions, and excludes attaching a viewer. The fixture distinguishes a task prompt from a request to resend a result. Galère requests a resend for missing or malformed replies. `timeline` reads actual run start and finish times in elapsed seconds. A refusal has its own timestamp and consumes no runtime.

To extend a case, add parameter rows when the same observations should hold. Copy the shortest useful sequence into a sibling case when the expected outcome changes. For example, copy the restart case through the first disconnect and let the Worker finish before the first reconnect. Expect zero live attachments, one applied result and one Reviewer request. Keep the existing case so both orderings remain covered.
