# Galère unattended implementation brief

The goal is a working first release of Galère, installable as a Hermes plugin with a WebApp for the operator. A single implementation turn can include many build, test and repair cycles. Carry the work through the release checks and report what actually ran.

## What to read

1. [First-release design](../DESIGN.md) defines scope, role boundaries and operator decisions. Keep its **Later work** list deferred.
2. [Hermes integration notes](HERMES.md) explain the host constraints and distinguish experiments from verified integration.
3. [Testing design](TESTING.md), [fixture vocabulary](scenarios/README.md), [schema](scenarios/scenario.schema.json) and all five scenario files define the initial regression suite.
4. [Hermes Kanban Workflow](https://github.com/milyin/hermes-kanban-workflow/tree/e066441c5c4e180e69d7925824598fc90a59624b) supplies examples of prompts, publication evidence, session handling and operational failures. Galère owns its card store and state machine. Leave the predecessor's Kanban dependency, Coordinator, profile proxies and installer behind.

Use the design to resolve differences with the predecessor. Make routine implementation choices autonomously. Record choices that affect users or persisted data, and keep unresolved platform constraints visible.

## Build and verify in one turn

### 1. Prove the integration points early

Use disposable Hermes homes and project repositories. Verify package discovery, WebApp loading without Electron, one installation's shared state through two different Staff profiles, and a schedule that can be changed and removed. Confirm that a normal plugin can start and recover an authorized Codex or Copilot invocation under the host's approval and credential rules.

Start with one installation owner for project records, one card API and one scheduler. Exercise reads and writes after switching the focused Hermes profile. A second empty board or a second dispatch is a failure. Make session viewing and operator input work through authenticated plugin routes with a polling fallback when sockets are unavailable.

Use public Hermes interfaces. If a capability is unavailable, investigate supported alternatives and continue independent work. Document a missing host capability, the affected path and a reproducer. Keep the limitation visible in the product and completion report.

### 2. Establish the contracts and exercise one complete delivery

Write down and test the card commands and transitions, result format, persistent identities and migrations as they are implemented. Use an opaque work link in core tests. Keep GitHub interpretation in the project layer. Route WebApp and Staff mutations through the same transition checks.

Preserve the distinction between a card, its current pipeline execution, an individual invocation and its harness session. A result must identify the invocation it answers. Retried requests and late replies cannot advance the card twice. Reserve the first Worker run and capture the reachable pipeline, operations, prompts and Worker settings together. A leading operator acceptance can also fix the definition. **Restart Card** queues a new generation. Resolve live access, memory and evidence on each invocation.

Build the deterministic runner alongside the real engine. Run [issue to delivery](scenarios/issue-to-delivery.yaml) through that engine, then verify the same interfaces with the native plugin and local substitutes for external services. A passing simulation establishes routing under the supplied agent decisions. It cannot establish prompt quality or live provider access.

### 3. Complete the remaining first-release paths

| Area | Evidence to collect |
|---|---|
| Cards and dependencies | Independent project slots, priorities, cycle rejection, dependency changes during a run, missing Worker recovery and late results after operator actions. |
| Staff and Workers | Managed profiles, passive PM conversation, separate Developer and Reviewer workspaces, scheduled project-wide checks, per-card Architect assessments and independent whole-goal reviews, Technician recovery and Repair Service escalation. Show that Workers operate through project tools and the result protocol. |
| GitHub | One App and distinct Apps, signed work, author checks, label intake, operator approval for reports and code, stacked work, coordinated repositories, mechanical integration and rework. Exercise a lost acknowledgement without a duplicate publication. |
| Sessions and scheduling | Observe, take control, return to workflow, park, unpark, delete and restart. Demonstrate gateway recovery during a turn and after offline completion. Verify skipped cron occurrences, bounded retries and repair after repeated misses. |
| Configuration and repair | Use the WebApp to edit the team, prompts, schedules and pipelines. Verify Git backup, an upstream conflict, per-Worker project memory, project pause and reinstall, and a local repair proposal that leaves catalog code untouched. |
| WebApp and operations | Exercise all pages in a browser. Check the Forum handoff, invitation and closure rules, access across two projects, action links, timeline lanes, refusal markers, per-project and combined Stats, cleanup by age and disk budget, and continued work after closing the browser. |

### 4. Check the package that users would install

- Run the five initial scenario documents, which expand to eight cases, twice in fresh stores. Compare traces. Add regression cases for the failure paths above. Verify that a deliberately wrong outcome is detected. Do not weaken the fixtures to get a pass.
- Exercise native installation, upgrade with existing data, removal, recovery and browser-only operation against a disposable Hermes instance. Include Linux and macOS checks. Record unavailable environments and untested behavior precisely.
- Run `hermes plugins validate <plugin-directory> --install-deps` against the deliverable. Check the [catalog requirements](https://github.com/NousResearch/hermes-agent/blob/main/apps/docs/content/en/developer-guide/plugins/catalog-submission.md#before-you-submit) and document the minimum verified Hermes version, capabilities, credentials, background processes and external effects.
- Update the English, French and Russian introductions. Provide reproducible setup and troubleshooting instructions for Hermes, Codex, GitHub Copilot, an existing GitHub repository, App permissions, operator identity, target branch, intake label and a first delivery. Include commands for running the tests.
- Report the build and test commands, versions, results, surviving limitations and material decisions. Distinguish deterministic simulations, real local processes and external services. Catalog submission and maintainer acceptance are separate from implementing a submission-ready package.

Keep test traffic in disposable fixtures. Use existing live installations, paid providers, real repository writes or external publication only if the implementation request authorizes that activity.
