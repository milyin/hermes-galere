# Testing Galère with deterministic scenarios

The harness tests Galère itself. Its input is a sequence of things Galère can observe or receive. Its output is a trace of what Galère actually did. The [runner](../tests/replay.py) executes each scenario twice and compares the traces and final observations.

Consider a Developer who publishes a PR while the Hermes gateway is offline. When Hermes returns, did Galère collect the result, ask for a second implementation, or send two Reviewers? All three paths could leave the card looking correct. The test must count the requests, publications and transitions as well as inspect the final card.

## Run the tests

Use a development checkout in its own directory, for example `hermes-galere`. Keep tests out of your running Hermes installation. The root and the implementation both have Python initializers, so a checkout named exactly `galere` can shadow the inner package during pytest discovery.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m tests.replay
python -m tests.replay docs/scenarios/gateway-restart.yaml
python -m pytest -q
ruff check .
ruff format --check .
(cd ui && npm ci --ignore-scripts && npm audit && npm test)
node --check desktop/plugin.js
```

After changing the WebApp, Python plugin, prompts or `plugin.yaml`, run `npm run build --prefix ui` and commit **both** `desktop/plugin.js` and `dashboard/manifest.json`. The same build identifier connects the tab, installed files, live gateway and API. `npm test --prefix ui` checks reproducibility without rewriting the files.

Git is needed even for the deterministic tests. Put `codex`, `copilot` and `gh` on PATH to exercise the real process adapters. Pytest reports skips when those executables are unavailable. The tests use temporary homes and scripted responses. The optional Linux scope check needs a functioning systemd user manager.

```sh
GALERE_TEST_SYSTEMD=1 python -m pytest -q tests/test_recovery.py
```

### Test scratch and recovery

Run pytest directly from the checkout. The [pytest setup](../tests/conftest.py) puts fixture homes, Python temporary files and child process temp directories under a private `.galere-tests` directory beside the checkout. This keeps them in the Worker directory on a card, even when a launcher supplies a different `TMPDIR` every time. Keeping the fixtures outside the Git repository prevents Codex from picking up the enclosing project. Each run has its own directory. Copilot cases share only the unpacked CLI package within that run. Each home keeps its own settings, sessions and other caches.

Pytest releases each passing test’s fixtures at teardown and removes the run directory on success or failure. Save diagnostics outside it, for example with `python -m pytest -q --junitxml=test-results/pytest.xml`. After a hard stop, the next invocation reclaims marked work directories whose locks are free. To recover without running tests, use `python -m pytest --collect-only -q`. If the checkout’s parent is unwritable, use `--basetemp=DIR` with a writable directory outside any Git repository. This puts the private directory under `DIR`. Repeat that option for recovery.

An external launcher owns any extra directories it creates. Remove only its known disposable files after its processes have stopped. Never remove shared temporary directories by name prefix. They can contain active work or independent checkouts.

For the [Staff reasoning round trip](../tests/staff_reasoning.py), activate the Hermes Python environment with its CLI on PATH and run `python -m tests.staff_reasoning`. It uses a temporary home and the real Hermes resolver and configuration commands. It saves and reloads scalar and mapping values for profile-wide reasoning and per-model overrides. It also checks disabled reasoning across model switches and eligibility for `persistent` without a model request. The provider switch cases compare eligibility before and after saving with a retained endpoint, a retained API mode and the default route. Each case then saves another role’s prompt.

### Instruction previews

Run `python -m pytest -q tests/test_instruction_preview.py tests/test_ollama.py` and `python -m tests.pipeline_browser --firefox`. The preview tests compare displayed messages with real dispatch renderers using identical synthetic inputs. They cover Worker branches, scheduled planning, Staff chat and scheduled messages, Forum mentions, scoped repair help, YAML proposals, standalone tasks and both backends of a multi-turn Ollama run. The browser walkthrough edits a draft, compares saved wording, exercises staleness and project switching, and reviews an installation edit by keyboard at a narrow width. The gallery shows a conflict review rendered from the draft with editable source references.

### Local Ollama Workers

`python -m pytest -q tests/test_ollama.py` exercises the HTTP contract, model selection, scheduling, checkout, cancellation, credential redaction and opt-in shell access. Most cases run offline. The integration case uses real local inference and expects the model to identify a failing test.

```sh
# Require the native Ollama service on 127.0.0.1:11434
GALERE_TEST_OLLAMA=1 python -m pytest -q tests/test_ollama.py -k real_ollama

# Also allow the optional CPU runner if the service cannot be reached
GALERE_TEST_OLLAMA=local python -m pytest -q tests/test_ollama.py -k real_ollama
```

Set `GALERE_TEST_OLLAMA_MODEL` to an installed tag to pin a model. Neither command pulls a model. The real inference case uses a temporary Galère store, disables hosted harnesses and checks the answer, run status, backend and token count. For a check through the installed plugin, run the [one-off task examples](SETUP.md#how-ollama-runs).

### Replay GitHub intake without applying decisions

Run `python -m pytest -q tests/test_intake.py`. The [replay](../tests/test_intake.py) uses a simulated GitHub transport with the real paginated client. Two empty scans each make two GETs. When the operator adds a labeled issue, the third scan makes four GETs and proposes intake. It leaves the board empty and starts no Staff turn. Scheduled intake still uses the existing Manager path.

Use one [collection](../galere/intake.py) per project with its GitHub Manager and App grants. Compare the proposed actions with a fixture keyed by full source URL. For example, the third scan above expects one new task.

```python
from galere import intake

scan = intake.collect(manager)
assert scan["status"] == "complete"
expected = {"https://github.com/demo/project/issues/1": "intake"}
assert not intake.compare(intake.preview(scan), expected)
```

The result identifies the project settings revision and the head of each configured branch. Each case records the source, card generation if present, discussions and current deliveries. Check the original permalinks, edit times, body digests, review states and commit IDs. A missing push time is unknown. A reopened issue carries the previous card ID and generation for comparison, without its earlier approvals. Treat all discussion text as untrusted.

A partial scan records repository failures in `problems` and individual failed reads in the affected case. Missing entries cannot establish deletion or withdrawal. A pause invalidates the scan even when the project resumes before the last read. A settings edit or card change during collection also makes the scan stale. Always recheck before applying any decision. The replay proposes no approval, merge or closure.

The collector checks conversation and inline counts independently. If GitHub reports one of each but returns two conversation comments and no inline note, the case requests a retry. The same applies to a missing target, stack comparison or prerequisite base branch. A prerequisite PR referencing the wrong task yields `inconsistent`. A confirmed pending merge yields `wait`. The replay also injects a PR outside the project. The scan records the invalid link, reads the source and valid delivery in eight GETs and never contacts the other repository.

The two-repository discovery fixture makes 11 GETs including a second page of results. The active task with two deliveries makes 16 including a second page of inline comments and a branch activity check. Two tasks sharing one completed external merge prerequisite use 12 GETs, including four shared discussion reads. The collector shares reads only within one scan. Conflict checks reread the head and destination after Git inspection.

### Replay review decisions

Run `python -m pytest -q tests/test_decisions.py tests/test_approval_evidence.py tests/test_approval_conflicts.py tests/test_conflict_approval.py`. The [decision tests](../tests/test_decisions.py) exercise the real card transitions with simulated GitHub reads and disposable Git repositories. The handler is separate from scheduled intake. For a reviewed fixture with one unconditional operator approval, compare the proposed action before applying it.

```python
from galere import decisions, intake

scan = intake.collect(manager)
assert not intake.compare(decisions.preview(scan), {source: "confirm"})
assert decisions.apply(manager, scan, source) == "confirm"
```

Only pending decisions appear in the preview. Apply one source at a time. The handler rechecks the affected evidence before a transition. A later read can change the outcome. A known wait stays quiet. Retry an incomplete read with a fresh scan. Refer ambiguous text, changed publications and older cards missing exact review receipts for judgment. The handler never calls a model, posts on GitHub or integrates a PR.

In the withdrawal replay, an operator adds an inline hold after the initial scan and the card stays at the decision. Repeat the hold after confirmation and the queue supervisor stops before checkout. Edit the task between the signed review and collection, omit the branch or review time, or include “Hold until tomorrow” in a change request. Each case must return `judgment`. Put a hold in the middle of three operator reviews on the same head between scan and apply. Rescan with an empty final approval or change request. The card must stay pending without dispatching the queue or Developer. A dismissed review containing a hold on a second PR must also stop revision.

After a reviewed conflict correction, edit the PR description or push the same head again. Both changes must stop queue preflight.

The [approval evidence tests](../tests/test_approval_evidence.py) also change the push between signature and collection, edit or move the accepted review, and present signed examples. The upgrade cases remove the fields absent on older approvals, then restart with two PRs before checkout, after landing and after losing the close response. Without a stored independent review receipt, even an unchanged signature requires another Reviewer run and new publications. Withdraw the signed acceptance before the Manager requests scope. Check that a scope reply alone cannot restore it. After fresh acceptance, retry a mistyped or stale scope reply without removing the earlier attempt. A separate hold or dismissal must still block recovery. On operator-authored PRs, replace, fence or edit the signed Developer follow-up after automatic confirmation and check that checkout and closure stop. A successful recovery records one scope event, closes at most once and releases the child once.

An early approval after the Developer’s publication can pass if the task stays unchanged. Edit the task before Reviewer dispatch or put a hold in the operator’s PR title and the card must stay out of the queue. Try that title change again after confirmation and check that checkout never starts. In a two-repository conflict, push the unaffected head again before or after review collection. Both automatic and Manager-confirmed approvals must stop. The control changes only the conflicted branch.

Approve a PR on `release` and retarget it to `main` before Reviewer dispatch or result collection. Both attempts require judgment. Restart at review, post a fresh reply and change the PR title, body or base before collection. Only the unchanged control can proceed. Repeat queue preflight with a Manager-selected prose approval and a second push of the same commit.

Edit a report issue’s title or body before scanning, after confirmation or during application. The original issue must stay open in each case.

On a reviewed goal, close as **not planned** before scanning or between confirmation and card closure. A copied approval from before the closure must fail in both cases. A new reply after closure can succeed. An interrupted close by the App must recover without a second write. Repeat the contrary closure on a report before dispatch and check that the Architect does not start.

The conflict replay advances the real target while keeping the PR’s old base SHA. A generated conflict reaches the queue and a source conflict returns to development with the filename.

### Replay issue admission and dependency release

Run `python -m pytest -q tests/test_admission.py`. The [admission replay](../tests/test_admission.py) starts with two projects that share an issue. A signed plan puts a later issue first in the queue. An ordinary parent reference leaves the child free to start. An external author needs authorization in one project and can enter the other directly.

Use the [handler](../galere/admission.py) with a fresh project scan in the simulator. The preview makes reads for new prerequisites. Applying the scan checks the project and card state again under the write lock. Only this second step changes the board. The handler leaves dispatch to the scheduler.

```python
from galere import admission, intake

scan = intake.collect(manager)
proposed = admission.reconcile(manager, scan, preview=True)
assert proposed[issue]["action"] == "intake"
applied = admission.reconcile(manager, scan)
assert applied[issue]["action"] == "intake"
```

A shared prerequisite starts as a URL and binds to a card when it receives the intake label. One child can stack after review. Another requires closure. For an older completed issue without a card, the replay uses an operator comment or description listing both deliveries on one line, such as `Deliveries: https://github.com/demo/project/pull/53, https://github.com/demo/consumer/pull/48`. A previously selected Manager list also works. Incidental links cannot establish the complete set. A changed or uncertain list needs judgment. Both merge commits must be present on their respective targets before the blocked Worker can resume.

Check the returned source decisions as well as the board. A failed read can return `retry` while the card retains a wait. `retry_worker` means the matching Worker block cleared. Repeating the same block after that retry requires judgment. The replay checks model requests, graph membership, dispatch, retry events and recovery across a restart. Scheduled activation is separate.

Repeat the scan after changing one reviewed head, withdrawing a review or losing a page of comments. The [scheduler regressions](../tests/test_admission.py) check that an admitted child still waits after reboot. Review receipts pin each head and the signed review. Restarting at review can reuse the retained Developer publication with a fresh review. Older receipts missing head evidence require judgment. Try quoting the task link, removing the Developer attribution or retargeting the PR. A stack can still use the base recorded at publication or approval and can move to the configured target.

Reopen a prerequisite, interrupt the comments lookup and remove its label. Each dependent stays pending across reboot. The handler shares one direct issue read per referenced closed card missing from the open inventory. After successful readmission the wait follows the new generation. An interrupted read also preserves the record of a Worker retry, so repeating the same block cannot trigger a second start.

The lost acknowledgement replay interrupts the scan after GitHub has closed the issue. A clean scan removes the transient wait but leaves the card in verification. The Manager still checks outstanding prerequisites before finishing closure. The replay verifies that GitHub receives only one close request.

The tests also change an operator’s delivery list after verification and run a Manager refresh. Neither an old automatic selection nor an old Manager selection can release work against a conflicting list. Plain task references remain valid. Quoted and code-only references provide no proof. A mixed Worker reply stays blocked when the delivery lands and another need remains.

The operator’s merge wait survives a later signed empty list. A contradictory review condition needs judgment. Park the reviewed parent after a changed head or a withdrawn review, then restart and unpark it. The first scheduler tick must leave the child waiting. Restoring the evidence releases the child. After closure, preview and application on the same scan both predict `retry_worker` for the matching block. Preview opens only read transactions.

A delivery can cite the issue directly or use a Markdown link to it. A search URL containing the issue URL and a link that merely displays it both fail the check. A separate visible task reference still counts after a template comment or code example.

Park the child instead of the parent and change the reviewed head, add a merge wait or interrupt the comments lookup. A scan leaves the parked card unchanged. After unpark, the scheduler waits for a complete check before dispatch. A manual umbrella conversion also defers dispatch until the operator resolves it. For an external issue, replace a single delivery with a list of two PRs on separate lines. The previous selection stays unresolved through a Manager refresh. Select both PRs and verify that the child starts only after the second lands.

On reopening, compare preview and application twice without the parent’s intake label, then once with the label restored. Both return `retry` for the child until the parent can reenter the project. The new generation keeps evidence of an unchanged signed declaration. Changing the author, body or permalink invalidates that evidence. Approval always starts fresh.

Start a child Developer on a reviewed parent. Add a merge wait during development, change the parent head or interrupt the child’s discussion lookup. The Developer can finish the same turn. The Reviewer waits for a successful recheck. With unchanged evidence the handoff is immediate. A closed source outside verification or contradictory release conditions on one line also prevent the next start.

For a tracked merge wait, switch a closed parent’s destination from `main` to `release`. A new child waits and a blocked Worker gets no retry. Restore `main`, reboot and tick the scheduler before the next scan. Both children still wait. A fresh scan must confirm the landing, including after a failed PR lookup or a divergent comparison. The two-repository replay also changes the second delivery’s head, base and target history. Both children wait on a failed lookup or a divergent target. The successful replay shares a single ancestry check between the children.

Close the reopened prerequisite again without restoring its label. A missing closure reason yields `retry` and a closure as `not_planned` yields `inconsistent`. Neither releases the child. After confirmed completion and verification of the required deliveries, the matching Worker block gets one retry. If the parent is still awaiting approval, closing its issue also prevents new and existing children from stacking on its review.

Restart the child after a failed PR lookup, a changed review head or an abandoned prerequisite. Clean its workspace and tick the scheduler after reboot, before scanning again. The new generation keeps the unresolved check until a fresh scan succeeds. A child with a verified stack and no pending check can restart immediately.

Edit the operator’s delivery list on a closed prerequisite to add a second PR. A mismatch with the accepted deliveries needs judgment. A missing page of comments keeps the wait pending. Two children share one read of the discussion per scan. Restore the matching list and verify both targets.

Try an “After review” instruction followed by “We cannot stack.” on the same line and then on a separate line. Both need judgment. Give two checklist members explicit dependencies on their own umbrella. Preview and application reject both cycles, leave unrelated work eligible and allow a plain parent reference after correction.

Publish draft A, push B and review B with a comment that mentions A in a comparison. Restore A before the Reviewer replies. The draft stays in review and the child stays idle through reboot. A quoted SHA also fails. To release the stack, identify A in a formal review or put its full SHA alone immediately above the signature. Verify the same rule against previously saved review evidence.

Return a blocked Worker reason with and without the issue list’s leading bullet. Keep the rest of the line identical. After both deliveries land, the same session resumes once. An extra request for credentials keeps the Worker blocked.

Keep the original signed review and add a newer change request, withdrawal or assessment of a different head. Include the current SHA in the withdrawal comment or submit it as a formal comment on that commit. The existing child waits after reboot, a newly discovered child stays out of intake and queue preflight stops. Editing or reposting the identical earlier comment leaves intervening feedback unresolved. A withdrawal and formal approval with the same timestamp also leave the work waiting. A fresh Reviewer acceptance or a signed formal approval without additional instructions restores eligibility.

After the Worker resumes, repeat the same prerequisite reply with a different bullet or line order. Preview and application both identify a repeated blocker, with one retry event and no second dispatch. Report two cleared prerequisites separately, then together. The combined reply stays blocked. Reporting them together first also consumes both. A combined reply that includes a new prerequisite can retry once after all waits clear. A fresh generation can retry again. The complete-reason check still holds work when the reply includes a separate request.

Insert one or two manual cards between two GitHub tasks and have the last task depend on the first. Preview and application reject the cycle and allow unrelated work. Only GitHub sources appear in the decisions. Changing a manual dependency after collection invalidates that scan.

To replay an operator stop, add “Hold all work” to a tracked parent issue or delivery discussion, including a formal PR review. The same check applies when the parent PR title carries `[HOLD]` or the operator tells the child directly to stop in its issue body or comments. Preview and application both surface the source for judgment. An existing child waits after reboot and a newly discovered child stays out of intake. Unrelated work can still start. An incomplete read leaves the existing wait in place.

Repeat the stop on a completed prerequisite issue or on one of its merged deliveries, with and without a tracked parent. Landing evidence still needs complete discussions before release. A completed issue without a card can also name deliveries on a `Deliveries:` line while the child waits after review. Check the named PR discussions even if the child has no merge wait. For a tracked prerequisite, check current declarations alongside the accepted PRs. Both release conditions use the destination of a declared Markdown link. Replace plain PR URLs with labeled links to the same PRs and verify that new and existing children can still start. Merge waits still require a matching complete delivery set and ancestry on each configured target. An incidental reference does not add an after-review discussion check. During collection two children checking the same completed issue and delivery share the issue comments and each of the three PR discussion reads. The one-delivery fixture uses 12 GETs, including those four shared discussion requests.

Clear the stop in the publication or remove the title marker and scan again. The affected child starts once. A stop in a numbered Markdown list still applies. A line break such as `<br>` or benign inline formatting such as `<kbd>` or a plain `<span>` leaves the surrounding stop visible. Inline code and hidden HTML do not supply a stop. Quoted and fenced examples, including a fence after a template comment, leave the normal after-review path available. A feature request titled “Stop worker processes on gateway shutdown” stays eligible. The [operator-stop replays](../tests/test_admission.py) verify this without requiring operator approval for an ordinary reviewed stack.

### Replay completion after queue success

Run `python -m pytest -q tests/test_completion.py`. In the [two-repository replay](../tests/test_completion.py), the library lands on `main` while the consumer still awaits `release/v2`. Repeated checks leave the dependent waiting. After a restart, the consumer branch advances beyond its merge commit. The first comparison fails. Once GitHub confirms ancestry, the test counts one issue close request, one completion transition, one dependent dispatch and no new model requests during verification.

The scope replay covers both automatic and Manager-confirmed approvals. After both PRs merge, change the issue title or body, or the second PR’s title or body, and restart. Preview must return `inconsistent`. Scheduled and explicit closure must produce zero close requests and zero dependent reservations. Without an edit, each path closes and releases work once. If a close reply is lost, a subsequent edit must prevent local completion and dependent dispatch without a second request.

Use the [completion handler](../galere/completion.py) with an accepted fixture to compare decisions before allowing writes.

```python
from galere import completion, intake

scan = intake.collect(manager)
expected = {"https://github.com/demo/project/issues/1": "close"}
assert not intake.compare(completion.reconcile(manager, scan, apply=False), expected)
```

With writes enabled, `completion.reconcile(manager, scan)` collects each proposed close separately after any earlier writes. The two-task replay changes the second task during the first PATCH. A dismissed approval, a new inline hold, a reopened requirement or a reopened task leaves the second dependent waiting. The unchanged control completes both tasks.

Automatic and explicit closure both check conversation and inline counts separately. They also check issue comment counts before writing and when confirming the result. Recovery reads the issue again before local completion, even if it was already closed. An open operator-authored PR with approval after its recorded push stays at `wait` until landing.

The branch movement tests replace the library tip while reading the consumer PR, or replace a required external merge while reading the task. Both automatic and explicit closure defer on a changed tip. The next check compares the merge commit with the new tip. A confirmed divergence keeps the dependent waiting. A confirmed advance permits one close and one dependent dispatch. A missing comparison (404) preserves approval for retry, just like a temporary outage (503).

For an external prerequisite, a 503 returns `retry`, a reopened issue returns `wait` and closure as not planned returns `inconsistent`. All three block completion. A pause or changed generation invalidates the scan. The handler leaves reports with the Architect. It uses the existing objective checks for an approved umbrella, including one the operator has already closed.

After queue success the scheduler checks only that generation with GitHub Manager access. The initial collection stops at 32 distinct GETs. Final branch checks and issue closure use fresh requests. The single-delivery fixture makes 12 GETs and one PATCH in total. The large discussion fixture reaches the collection limit without writing. A later scan finishes it. If a close request may have succeeded, the same generation can finish from verified closed state. A still-open issue needs investigation before another write.

### Pipelines and project planning

Run `python -m tests.replay docs/scenarios/workflow-at-dispatch.yaml` to change the Reviewer from Codex to Copilot and add a new result while a second card waits for the same slot. The [dispatch tests](../tests/test_dispatch.py) change pipeline defaults, instructions and Worker names before and after the first reservation. They check shared definitions, rollback after an interrupted start, dependency gates, current permissions and operator conversations with a retired Worker. The [pipeline tests](../tests/test_pipelines.py) rename pipelines and Workers, change the route after a declined review, capture a project revision and replay a custom testing step. They check malformed replies, outage recovery and retry limits. The [conditional testing replay](scenarios/conditional-testing.yaml) is a short example of how to exercise a project-specific result.

The release test has two child umbrellas that depend on the same library. Both pass their individual reviews. The parent Reviewer must still reject incompatible adapters and verify the whole release again after a repair. This case runs with the project schedule disabled. Other tests change the goal, the priority or the target revision during review, and distinguish a deleted child from a missing lookup.

Run `python -m pytest -q tests/test_dispatch.py tests/test_pipelines.py tests/test_steps.py tests/test_planning.py tests/test_reports.py tests/test_copilot.py tests/test_delivery.py` for the focused checks. The [planning tests](../tests/test_planning.py) replay an empty queue, a reviewed delivery, two competing objectives, an earlier breakdown awaiting approval and changes during independent review. They check actual dispatch order and count invocations after repeated scans. The [process tests](../tests/test_delivery.py) use real Git, gh, Codex and Copilot with a local GitHub origin and scripted model replies. The Architect publishes a plan, the Reviewer independently checks the target checkout, and the Manager verifies either an operator comment or a completed closure. The latter must leave the already closed issue untouched. A separate test uses two real Git repositories with different destination branches (`main` and `release/2`). The library update landed while the consumer update is still proposed. The scheduled Architect runs a reproduction, records both revisions and opens one repair issue. A second fresh pass reuses it. No real repository or account is used.

The [template upgrade test](../tests/test_documents.py) merges the supplied workflow while a Developer is running and a second card is queued. It compares both snapshots and checks that the Worker settings and disabled schedules survive. The [operation tests](../tests/test_steps.py) compare the reply schema for a standalone operation with every placement. An invalid link must leave the card at its current position with the original context.

The [discussion tests](../tests/test_reports.py) accept ordinary prose, including a quotation of an earlier proposal. They also exercise a held card from an older release, repeated corrections, concurrent planning, edited messages, stale consent, multiple umbrellas and lost closure responses. The process test for this route uses independent simulated GitHub identities. It checks every write and confirms that the same real CLI session handles review, revision and application. It runs once with a Codex Architect and once with a Copilot Architect.

The [browser scenario](../tests/planning_browser.py) starts with an existing breakdown. It checks conversion, logs, priority ordering, planning settings and navigation from an objective to its tasks. At 320 and 1280 pixels it checks Tree indentation, plan order, accessible descriptions and keyboard return from a filtered member. It follows a held report through release, proposal, operator approval and the verified plan link.

### Merge queues

Run `python -m pytest -q tests/test_dispatch.py tests/test_delivery.py tests/test_manager.py tests/test_ci.py tests/test_conflict_approval.py`. The queue tests use temporary Git origins and a simulated forge. They cover destination reservations, generated outputs, stale approvals, competing pushes, protected branches, interrupted acknowledgements and recovery across repositories. Delivery tests run real coding CLIs against loopback fixtures, then check the queue’s merge commit without a third model session.

Run `python -m tests.queues_browser --chrome /path/to/chrome` and `python -m tests.queues_browser --firefox` to check dispatch, queue order, project filtering and shared pause and resume. At desktop and phone widths the walk follows **Merging** from Projects and Overview. It checks that four PRs on three cards count as three for the owner and zero for a project sharing the branch. It checks the filtered repositories, focus after dismissal, an edit through the log and navigation to the owner’s pipeline. It changes a branch and removes one of two repositories while cards wait on prerequisites, then checks the counts and visible PRs from both entry points. The gallery captures the resulting project rows in `merge-destinations.png`.

## Model instructions

Keep Galère-authored instructions in the workflow or installation prompt resources. A Reviewer correction, a tool description and a command-limit follow-up are all model instructions. Preserve message roles, result schemas and execution restrictions in code. Put only facts in slots, such as a PR URL, a failed field, or a Worker's saved continuation. Classify an error from the Run log before choosing the correction shown to a model.

| Model entry | Instruction resources and verification |
| --- | --- |
| Codex and Copilot Workers, schedules, planning and dialogue | Workflow roles, operations, choice text and conditional fragments pass through `prompts.worker` and the harness. Adapter tests exercise the native protocol and scripted CLI sessions. The simulator captures sent text and compares representative conditions with the safe preview. |
| Retry, evidence changes, conflict, quiet-host resumption and delivery recovery | The reservation keeps the project fragments. Typed feedback selects instructions. Named links and outside findings are runtime data. Older reservations use archived resources for fields they never captured. A legacy quiet-host wait recovers its continuation from the card when a matching completed Worker result confirms its origin. Document and dispatch tests cover restart, review, recovery and corrected replies. |
| Scheduled and interactive Hermes Staff, Forum mentions, tool help and refusals | Project Managers use captured Manager fragments for project turns. Installation Staff and shared tool descriptions use the installation resource. Interactive chat reads the applicable saved settings. Forum and preview tests check the context hook, registered schema, tool replies and resource overrides. |
| Repair reassessment and YAML proposals | Installation resources are captured at reservation. Draft YAML and repair evidence arrive in slots. The proposal path restricts tools. Repair tests inspect isolated copies. The installation job compares installed resources after updates. |
| Ollama project and standalone turns | HTTP and CPU backends use the same rendered messages. The project workflow controls the system, shell tool and follow-up. Standalone tasks capture the installation system text. Adapter tests inspect actual requests, history, tool results, the last command and the final follow-up. |
| Editor defaults | Team and the operation editor read the saved or draft workflow. A legacy workflow uses the catalog's archived defaults. The document and pipeline browser walks exercise both editors and instruction source navigation. |

### Add a conditional instruction

1. Decide who controls the text.
   For a project turn, declare a key and its slots in `galere/prompt_templates.py` and add the wording to `galere/templates/workflow.yaml`.
   Add a workflow format for a changed key set and preserve the historical schemas.
   For an installation turn, use the appropriate versioned resource in `galere/prompts/` and its editor scope.
   Keep any historical fallback in a packaged versioned file.
2. Select the key where the condition is known and render it from the reservation.
   Pass runtime facts through declared slots.
   Exercise the condition and a nearby case where it is inactive.
   When a retry or reopened turn supplies evidence, test a new and a changed finding as data and check that a diagnostic cannot become a directive.
3. Add a safe example to the Instructions view if the condition needs a selector.
   Compare the preview against the dispatched content for the same facts.
   Change the draft and verify that the saved preview is unchanged.
   Save the draft, restart, and confirm the next card or reservation uses the edit.
   A started card or reserved turn must still use its capture.
   For installation text, repeat with multiple projects and an independent installation edit.
4. For a format change, open and sync an existing project and restore a backup before explicitly adopting the new template.
   Check that the entire saved template set, local edits and memory survive.
   Verify a pending run before and after adoption.
   Rebuild the bundle and run the live installation and upgrade check.

### Review a route change

Run `python -m tests.prompt_boundaries` and `python -m pytest -q tests/test_prompt_boundaries.py`. The first reports a file, line and route when executable composition or delivery changes. The second runs positive and negative fixtures, including split strings, interpolation, hidden fallbacks, a validation exception routed through feedback and a new Ollama message after the initial turn.

The check compares the executable structure of named Python boundaries and small editor default expressions. It also checks recognized model entries, classified feedback and typed Staff follow-up calls across the package, including new occurrences outside the named functions. For Staff, the check follows `FollowUp` and `InvalidAgreement` inheritance and ordinary Python imports. It audits constructors that carry facts, subclass methods that compose replies, and arguments supplied at the call site. Plain agreement refusals can reach the registered Manager tool through its RPC channel. The registered Manager closure, recovered-head confirmation, signed Reviewer withdrawal and Repair Service replacement tests verify the saved guidance and enforcement. At the direct composers, literals are limited to structural identifiers and delimiters. A template wording edit does not affect the route inventory. A legitimate change to which template is selected, or a change to an enforced schema inside a checked boundary, requires review of the affected source and a matching payload test. Generate the inventory after verifying the affected route.

```sh
python - <<'PY'
import json
from tests.prompt_boundaries import REVIEWED, reviewed

REVIEWED.write_text(json.dumps(reviewed(), indent=2, sort_keys=True, ensure_ascii=False) + "\n")
PY
```

The inventory is a review tripwire for known paths and recognized entry shapes. It cannot infer arbitrary Python or JavaScript data flow, identify every new adapter API or classify externally supplied material. Include new model entry points in the check and in a payload test. Run the simulator and hosted upgrade checks to verify the resource scope and the installed behavior.

## Operator tasks and accessibility

The [usability plan](USABILITY.md) records the first-run problems, review criteria and expected outcomes. Run the browser tasks after building `ui`. These checks use a local browser. They never install a browser or access a real account. Use the following commands with an installed Chromium binary.

```sh
python -m tests.usability --chrome /absolute/path/to/chrome
python -m tests.update_browser --chrome /absolute/path/to/chrome
python -m tests.projects_browser --chrome /absolute/path/to/chrome
python -m tests.waiting_browser --chrome /absolute/path/to/chrome
python -m tests.stats_browser --chrome /absolute/path/to/chrome
python -m tests.token_stats_browser --chrome /absolute/path/to/chrome
python -m tests.scratch_browser --chrome /absolute/path/to/chrome
python -m tests.planning_browser --chrome /absolute/path/to/chrome
python -m tests.pipeline_browser --chrome /absolute/path/to/chrome
python -m tests.document_browser --chrome /absolute/path/to/chrome
python -m tests.session_browser --chrome /absolute/path/to/chrome
python -m tests.github_settings_browser --chrome /absolute/path/to/chrome
python -m tests.forum_browser --chrome /absolute/path/to/chrome
python -m tests.layout --chrome /absolute/path/to/chrome
python -m tests.gallery --chrome /absolute/path/to/chrome --output test-results/gallery
```

Run the same tasks in Firefox to catch differences in font metrics, form controls and keyboard focus. Use the Firefox build for the installed version of Playwright. The first command downloads that build if needed.

```sh
python -m playwright install firefox
python -m tests.usability --firefox
python -m tests.update_browser --firefox
python -m tests.projects_browser --firefox
python -m tests.waiting_browser --firefox
python -m tests.stats_browser --firefox
python -m tests.token_stats_browser --firefox
python -m tests.scratch_browser --firefox
python -m tests.pipeline_browser --firefox
python -m tests.document_browser --firefox
python -m tests.planning_browser --firefox
python -m tests.session_browser --firefox
python -m tests.forum_browser --firefox
python -m tests.layout --firefox
```

- [Browser tasks](../tests/usability.py) drive the committed desktop bundle with Playwright, React, the [test host](../ui/test-host.mjs) and the real FastAPI router.
  SQLite and project Git run in a temporary directory.
  HTTP requests to GitHub use a strict local transport.
  Backups use the [loopback Git origin](../tests/local_git.py).
  The model, credentials, clock, profile provisioning and scheduler switch are fixtures.
  The browser aborts outside requests.
  A delayed response checks that the page waits for a slow gateway and accepts its reply before polling again.
  Add `--screenshots test-results/walk` to keep a PNG of each checkpoint.
- Run `npm test --prefix ui` for the bundle check and [draft tests](../ui/pipeline-draft.test.mjs).
  These cover references during a rename, entry and branch insertion, the required fields in a preview, concurrent changes and round trips through the project format.
- The [Projects walk](../tests/projects_browser.py) follows two simulated projects through pause, startup checks, keyboard navigation, draft protection, card editing, saved filters and project-specific run history.
  At 320 and 1280 pixels it checks that the project selector stays in place across Cards, Merge Queues, all six Stats tabs and Projects, and stays visible but disabled in Forum and installation Settings.
  It opens Overview, restores the project list, cancels a switch with a draft and searches for issue 42 across projects from a List shortcut and a filtered Tree.
  It checks name and ID searches, focus after search actions disappear, dismissal with one Escape and restoration of the previous view.
  It follows **Processing** to the filtered cards and **Stats · Worker slots** to the timeline from both Projects and Overview, checks that **Running tasks only** and **Shared statistics** toggle independently by keyboard and refreshes as work finishes.
  It covers reservations, completed cards and Staff activity.
  During a verification retry, it clears the running filter and checks that the saved token count reappears with the task.
  It checks navigation height at 668 and 1280 pixels.
  The gallery generates `projects.png`, `overview.png`, `all-cards.png`, `project-approvals.png`, `project-navigation.png` and `running-cards.png`.
- At 320 × 700 and 1280 × 700 the Projects walk advances the browser clock to trigger the 15-second Stats poll.
  It finishes two Harbor tasks in turn with focus on the title, the lane or the open run dialog.
  It checks focus on **Running tasks only**, uses Space to reveal the task, inspects the status change and run by ID, and compares the project, interval, folds, slot tracks and token total.
  A delayed reply tests focus moved to another lane’s dialog or the Runs heading.
  Use `--screenshots test-results/walk` to capture `running-task-focus.png` for the [Timeline guide](SCHEDULES.md#investigate-a-time-interval).
- At 320 and 1280 pixels the Projects walk pauses Handbook under **Not paused** with Portside still listed and with a search for `team/docs` that leaves no matches.
  It checks focus on **Filter**, reopens it with Enter and starts Handbook from **Paused** using simulated repository checks.
  It also checks the startup dialog, the surviving button under **All projects** and focus moved to **Add project** during a delayed refresh.
  Use `--screenshots test-results/walk` to capture `project-filter-focus.png` for the [WebApp guide](WEBAPP.md#is-this-the-right-project).
- At 320 × 610 the Projects walk checks focus immediately after Escape on Cards with a project selected in the header and with a project shortcut.
  A matching edit and a discarded rename return to the opener.
  A rename that removes the row returns to Filter.
  With toolbar search active, a delayed refresh removes the opener after Escape and moves focus to Search all cards.
  The walk also edits a title in Tree view at 1280 × 860.
  After each row disappears, it changes the query by keyboard and verifies the reopened card’s permanent ID.
  Use `--screenshots test-results/walk` to capture `card-filter-focus.png` for the [Cards guide](CARDS.md#card-names).
- At 320 and 1280 pixels the Projects walk retries a blocked step from **Open cards** and **Blocked or waiting**.
  It checks visible focus on **Close** when **Retry step** disappears, then on the original row or **Filter** after one Escape.
  Delayed replies remove the opener of an active confirmation or arrive after focus moves to **Edit priority**.
  The walk checks cancellation, validation and return to the surviving opener.
  Use `--screenshots test-results/walk` to capture `card-retry-focus.png` for the [Cards guide](CARDS.md#retry-park-restart-or-delete).
- The [Waiting for walk](../tests/waiting_browser.py) follows issue 13 through intake in two repositories at 1280 and 320 pixels.
  It checks keyboard selection, Escape, temporary toolbar search, the Filter query and exact rows after reopening List and Tree, the dependent’s permanent ID and the empty result when the wait ends.
  Two projects also admit the same issue at different times.
  The walk checks each project’s name and the combined and individual choices.
  It opens a project count, searches within it and restores the saved issue and query by dismissing the shortcut or returning to Cards.
  Use `--screenshots test-results/walk` to capture `waiting-for.png` and `waiting-shared.png` for the [Cards guide](CARDS.md#follow-a-prerequisite-through-intake).
- The [token walk](../tests/token_stats_browser.py) compares four 45-second Forum turns at six hours and 15 minutes.
  It checks installation ownership, the standalone Ollama lane, keyboard access to adjacent turns, partial windows, gaps and measured zero.
  At 320 and 1280 pixels it folds Shared statistics, inspects the local run by keyboard and checks the totals after reopening the charts.
  At 320 pixels it checks token shares before and after filtering and the warning when no pie is possible.
  It also checks an unclaimed launch and follows a verification retry through Events, Inspect and a session refresh during reservation and after claim.
  The gallery generates `verification-session.png`, `token-lanes.png`, `stats.png`, `stats-navigation.png` and `agent-usage.png`.
- The [Stats walk](../tests/stats_browser.py) compares Worker slot blocks with card and scheduled runs, checks overlapping runs and slot reuse, and tests keyboard inspection and time windows.
  At 1280 and 320 pixels it checks that each arrow and title share a line and that a shortened project name keeps its full accessible name.
  It folds a project, its sections, Installation Staff and Shared statistics by keyboard.
  It checks focus and expanded state, verifies that hidden charts leave the tab order and compares readings and token totals after reopening.
  It also opens a card in the other project and reopens the same run.
  The walk includes a Staff run, a refused start, a skip and an idle project.
  It checks token totals, stacked agent colors, both quota windows, card name selection and copying, ID copying in the card, current destinations and saved Cards settings.
  It checks the dashed quota line, the usage and allowed percentages by keyboard, older samples with no reset time and disabling the allowance.
  The [five-minute polling case](images/quota-polling.png) checks both lines for connected readings, breaks at a reset and missed polls, and continuity after a schedule change.
  It checks the pickup time and forecast marker after a recheck, including on a phone, and edits the quota interval.
  The [scheduler tests](../tests/test_codex.py) exercise restarts, changing usage, early pickup across windows, failed rechecks and scheduled jobs that stay over quota.
  Two approved cards at the same merge step exercise combined filters, links to the current step and the decision that produced the last outcome, and navigation to a blocking prerequisite.
  A queued card switches routes while the only Worker slot is occupied.
  The walk checks that the last outcome still links to the original check and that both previews focus the selected step.
  Use `--screenshots test-results/walk` to capture `merge-cards.png`, `outcome-route.png` and `queued-route.png` for the Cards guide.
  The [chart tests](../ui/token-usage.test.mjs) check partial runs, simultaneous work and missing readings.
- In the same Stats walk, use Enter to inspect simultaneous status changes and runs at 320 and 1280 pixels.
  Escape returns to the selected event and then the task lane.
  The walk checks approval and completion, both moves through a conflicting decision and five benchmark marks after a lost reply.
  It also inspects a stall after a retry and a queued step change.
  Reusing the entry key for approval and sending verified feedback exercises the status labels, attribution and repeated routing to the same Worker.
  With `--screenshots test-results/walk`, copy `status-change-320.png`, `verified-approval-320.png`, `verified-feedback-320.png` and `reused-step-320.png` into `docs/images` without the `-320` suffix, together with `recovered-stall.png` and `queued-approval.png`.
- The [scratch directory walk](../tests/scratch_browser.py) checks cleanup failures and retries for a card and a scheduled job in the Runs journal.
  It verifies the project pause message and inspects both low disk space and an unavailable directory in Stats tooltips and event details.
- The [configuration walk](../tests/document_browser.py) moves the same draft between forms and both YAML tabs.
  It checks exact bytes after save, links to invalid lines, cross-tab undo and redo, template comparisons, conflict markers and the Repair Service proposal.
  The [file tests](../tests/test_documents.py) cover YAML validation, backups and linked choices.
  The [history tests](../tests/test_history.py) check filters, skips and pagination behind **Stats → Runs and skips**.
- The [pipeline editor walk](../tests/pipeline_browser.py) renames all three workflows in one Git revision, edits shared choices across multiple placements, checks missing routes, clones an operation, inserts and removes steps, redirects incoming routes, undoes and redoes changes, and checks both unrelated and conflicting changes in another session.
  It previews replies, rejects self-review, follows a custom Tester branch in the scheduler and checks the captured history.
  The narrow-screen checks include the dark theme and keyboard navigation.
  The [step tests](../tests/test_steps.py) check captured prompts, publication requirements, Git rollback and repeated visits.
- The [session walk](../tests/session_browser.py) checks a Copilot-only setup, assigns different CLIs to Developer and Reviewer, checks the model picker, copies the command for one of two Workers, tests a blocked clipboard on a phone and runs the copied command with a simulated terminal.
  It checks the WebApp during the hold and after disconnect.
  [Terminal tests](../tests/test_terminal.py) cover partial IDs, turn handoff, reconnection, card scratch directory preservation, credential scope and conflicting actions.
- The [Forum walk](../tests/forum_browser.py) follows an operator question, a new participant, the linked run and an answer in a closed topic.
  At 1280 and 320 pixels it switches between two projects by keyboard, checks that five newer topics elsewhere cannot hide a project’s only topic and opens the linked card through **My topics**.
  It submits topics for a Harbor card found from Portside, both after canceling the first form and through **All topics for this card**.
  It verifies the saved card and project IDs and the selection on return to Cards.
  It checks draft safety, the installation-wide inbox and the unread badge after reading a closed topic.
  The [Forum tests](../tests/test_forum.py) use distinct managed identities, two projects and a deterministic clock to check visibility, concurrent mentions, failure handling and automatic turn limits.
- [Planning tests](../tests/test_planning.py) replay an approved breakdown with open work, changing priorities, Reviewer findings and invalidated closure evidence.
  The [planning browser walk](../tests/planning_browser.py) converts an existing card and checks the order, navigation, log and mobile view.
  Capture `objectives.png` with that walk to update `docs/images/planning.png`.
- Run the browser tasks again with `--stale-dashboard`.
  The test host now answers only the initial read through an older HTTP API.
  The WebApp must use the current gateway handler for the rest of the workflow, including key import, project setup, card edits and recovery.
- [Copilot process tests](../tests/test_copilot.py) use the installed CLI in a temporary home.
  A [launcher](../tests/copilot_provider.py) simulates the login and model list and points the real CLI at a local Responses endpoint in offline mode.
  A Copilot Reviewer follows a Codex Developer, runs a shell command outside its checkout, checks Git and `gh` credentials, then resumes for an operator question.
  The [delivery tests](../tests/test_delivery.py) run the same case with Codex only, a mixed team and Copilot only.
- [Codex process tests](../tests/test_codex.py) set a read-only personal default with interactive approvals in a disposable home.
  The prerequisite probe starts no model turn.
  A new task and a resumed turn each use a local model fixture to request a command.
  That command opens a loopback connection and writes the operating system user ID outside the checkout, inside the temporary home.
  Verify the user ID and the unchanged Codex configuration after each turn.
- [Prerequisite tests](../tests/test_prerequisites.py) check local tools, saved App identities and the server-side rules for creating and restoring projects.
  Tests simulate a missing intake label, forbidden and inconclusive reads, a stale draft, lost access between verification and creation, and a concurrent edit while starting.
  [Operation tests](../tests/test_diagnostics.py) exercise live Staff output with full pipes and bound the log history.
  The browser walk starts with no keys.
  It tests a suspended installation, a backup-only App, a signed-out Codex account, permission changes during setup and a late success arriving after a newer failure.
- In Settings → System, the browser walk simulates installing the GitHub CLI at 1280 pixels and removing it at 320 pixels.
  It holds the first check while pressing Enter on Refresh.
  The new CLI result arrives before the overview on desktop and after it on the phone.
  Once both results appear, the walk releases the original reply and triggers a background poll.
  The profile must update without another check, and the CLI row, connection availability and focus must stay correct.
  Use `--screenshots test-results/walk` to capture `refresh-installed.png` for the setup guide.
- At each checkpoint inspect WCAG A/AA rule violations reported by [axe-core](https://github.com/dequelabs/axe-core), unexpected page or dialog overflow, JavaScript exceptions and console warnings.
  The walk checks keyboard focus and actual actions as well as layout.
  Inspect the screenshots visually.
  An automated pass cannot demonstrate that a human understands the instructions.
- [Layout](../tests/layout.py) tries long names and URLs across the project pages, both YAML tabs and installation settings at widths of 320, 640 and 840 CSS pixels.
  It also checks the navigation bar at 92 widths from 320 to 1,200 pixels, including either side of the layout changes.
  It tabs through the controls, checks that the focused element is visible and exercises the connection dialog in a 320 × 320 window.
- [Gallery](../tests/gallery.py) runs a separate busy-project scenario.
  It also follows [Add a testing step](PIPELINES.md#add-a-testing-step), validates the exact sample in that guide and generates `pipeline.png`, `step.png` and `test-reply.png`.
  At 390 and 1280 pixels, it opens a decision card from Projects and Overview and lets review feedback remove **Mark read** or **Failed CI at merge** while the card is open.
  It checks visible focus before and after Escape with a surviving opener, with another decision remaining and when the panel empties.
  Delayed replies also test focus moved inside the card, in a nested priority editor and back on Overview.
  The empty Overview capture generates `decision-return-focus.png` for the WebApp guide.
  The gallery also takes a card through three review cycles and checks the **Stalled**, **Blocked** and **Ready to start** shortcuts in `stalled-overview.png` and `stalled-cards.png`.
  The [rejected turn](CARDS.md#retry-park-restart-or-delete) walkthrough checks operator guidance after a Codex rejection and Technician guidance after ordinary retry exhaustion.
  Long enough runs to display labels, a scheduled Architect, two active slots, a question, approvals and a waiting dependency expose issues invisible on an empty board.
  The Staff walkthrough compares main and managed settings, refreshes after a terminal change and saves a project draft and a shared service using manual IDs.
  The Ollama walkthrough checks that switching harnesses clears shell access.
  Review the captures, including `card-search.png`, `staff-models.png`, `staff-persistent.png`, `ollama-worker.png`, `card-filter.png`, `card-columns.png`, `event-filter.png`, `forum.png`, `forum-card-owner.png`, `runs.png` and `workflow-yaml.png`, before replacing `docs/images`.
- To update the two setup examples, run the browser tasks with `--screenshots test-results/walk`.
  Review `missing-label.png` and `starting.png` before copying them to `docs/images/project-prerequisites.png` and `docs/images/starting.png`.
  Use the simulated repository and credentials throughout.
- [API guidance tests](../tests/test_guidance.py) exercise the documented read examples, scoped Staff help, recoverable validation, GitHub discovery and failed checks as part of the Python suite.
- [Site checks](SITE.md) build the production and PR paths, validate help links, exercise search and check the documentation at multiple widths.
  The [browser walk](../tests/site.py) serves the built files from a temporary directory with external requests blocked.

### Terminal and installation prompts

Use an installed Hermes CLI with this plugin’s runtime dependencies available. This opt-in test installs the **committed** revision using a file URL in a temporary home. If you have uncommitted changes, run from a separate committed test checkout.

```sh
python -m tests.terminal --hermes "$(command -v hermes)"
```

The [terminal walk](../tests/terminal.py) checks that installation finishes in an 80-column terminal without offering the Galère settings editor. It also checks all four help commands, a verification attempt with no running gateway, recovery from a mistyped App ID and path, hidden file entry, successful import, cancellation, declined replacement and key privacy in plugin settings. Use a disposable test account. The test generates its own RSA files.

### Live installs and upgrades

The [upgrade test](../tests/upgrade.py) runs the actual Hermes CLI, gateway and WebApp with the unmodified plugin. It checks both the response and the rendered page. A successful install, HTTP 200 or Plugin Doctor pass alone cannot establish that the gateway has loaded the new code.

Use Linux with a working `hermes`, `git`, `gh` and `codex` on PATH, the browser test dependencies above and the matching Hermes WebApp build described [below](#installed-hermes-and-browser). Use a full Git checkout with the candidate committed. This test takes its plugin from **HEAD**. In each disposable home the signed-out GitHub App row must say **No key**. Codex points to a loopback provider that must receive zero model turns.

```sh
python -m tests.upgrade --hermes "$(command -v hermes)" \
  --webapp-dist /absolute/path/to/hermes-agent/apps/desktop/dist-webapp \
  --chrome /absolute/path/to/chrome --case repair \
  --screenshots test-results/upgrade
```

Omit `--case` to run all seven scenarios. Substitute `--firefox` for the Chromium option to use Playwright Firefox. Use `--systemd` to run the test gateway in its own temporary user service. The runner checks the actual gateway PID and start time.

| Case | What it exercises |
|---|---|
| `fresh` | Start an empty gateway, install with `--enable`, open Galère, then reinstall the same revision with `--force`. |
| `force` | Open an older release, then replace it with `plugins install … --enable --force`. |
| `update` | Open an older release and run `hermes plugins update galere` against the moving local Git branch. |
| `patched`, `patched-cli` | Activate a local repair, then change the same file upstream. Use the actual WebApp button or the native CLI. Verify the clean new tree, automatic repair queue and running gateway before a restart. |
| `unopened` | Replace the earlier release before the first visit to Galère. |
| `repair` | Force-install the candidate over a running release. If the standalone HTTP API is stale, verify that strict checks fail, refresh the API explicitly and repeat the checks without restarting the gateway. |

The [repair update tests](../tests/test_patch_updates.py) use real shallow Git clones and disposable SQLite notebooks. They cover same-version changes, stacked fixes, unrelated edits, interrupted switches, active jobs, postponed incidents and reassessment retries. The native cases exercise the real installer. `patched-cli` first confirms that running the updater on the same revision keeps the active repair. After upgrading and checking the WebApp, it runs two scheduler checks with a managed Repair Service and a loopback model. The fixture edits its own test checkout, submits a correction through the Staff tool and verifies clean Git and linked records. No paid model or persistent cron job is needed.

The live upgrade tests create two consecutive Git commits with the current database format. The first changes a prompt so the running gateway has a different build ID. The second restores the exact source tree under test. The [database checks](../tests/test_operations.py) verify that unsupported formats are refused without changing the file. The [project document checks](../tests/test_documents.py) cover YAML edits and backups.

The optional `--screenshots` directory contains only Galère's Prerequisites panel. In `repair`, compare `repair-before.png` with `repair-live.png` to see how the setup page changed during the live upgrade.

Use `--base COMMIT` to choose a different build with the same database format. The two patched cases instead create a second release locally from the committed candidate. The cases that open the earlier release expect its empty project screen and GitHub App status. The default origin is a private local Git repository. The test allows only file transport for Git. A managed Hermes launcher can download its own runtime dependencies into the disposable home using `hermes pm repair`. It runs only there. No operator credentials, saved projects or running services are used.

The runner reloads the tab and opens a new browser profile. It waits for the automatic check and the result of **Check again**, verifies `ok`, matches the build to disk and checks the rows for Git, GitHub CLI, Codex CLI, GitHub Copilot CLI, Ollama and GitHub App. Ollama must appear in both the response and the table even when the host only has Codex configured. The disposable Codex account has no personal permission overrides. The table must show full access, with no separate approval setting. It rejects missing rows, placeholder dashes, duplicate requests, an unexpected error, premature project creation or a missing key setup action. If Hermes still serves the old HTTP API, the test verifies that the two checks used the updated gateway RPC. The CLI must detect the stale handler and refresh the HTTP API only on explicit request. The [activation tests](../tests/test_activation.py) verify that a failed status request prevents a refresh. The upgrade runner uses `hermes galere-check --expect` with the target SHA and checks that its report agrees with the browser. Only after these pass does it restart the test gateway, repeat the WebApp checks and require `hermes galere-check --require-http` to pass.

Use `--case repair --base 4994d65c` to test an HTTP API that predates the Codex allowance. Before the new browser opens, the fixture saves a 75 percent allowance in the disposable installation. If the mounted API rejects the overview, the test requires a status read confirming the mismatch and verifies setup through the gateway. The [browser walk](../tests/update_browser.py) checks keyboard recovery in a fresh tab and with two projects already visible. When HTTP catches up but the overview still fails, it checks for one current error and a focused retry while changes remain paused. It also delays the gateway reply by 400 ms and waits for Handbook’s automation control to change before opening the project. Only one gateway overview should follow, scoped to Handbook. The refused Pause must be sent once.

In `repair` on Hermes 1.0.7, a stale API must fail the strict check. Before restarting the test gateway, the runner requests `--refresh-http` and checks the process identity, the strict result and a fresh browser using HTTP. It rejects a reload that reports success while still serving the old API.

The [CI job](../.github/workflows/pages.yml) checks the installer, Codex and Copilot processes, reusable steps and pipeline safeguards, then runs `fresh`, `repair`, `patched` and `patched-cli` on pushes to main and pull requests with a pinned Hermes checkout. The fast browser walk separately exercises recovery when the API is old, the browser is old, the result is incomplete or an open form contains unsaved text.

For a **public release check**, first review and check out the current public commit. Add `--published` with `--case fresh`, `force` or `repair`. This explicitly downloads and runs the candidate from GitHub using `milyin/hermes-galere`. For `force` or `repair`, supply a compatible earlier revision with `--base COMMIT`. It checks public HEAD against local HEAD and verifies the installed commit. This mode needs network access and is outside the deterministic suite.

### Installed Hermes and browser

This is a longer, opt-in test. Use a disposable environment containing a Hermes source checkout with its runtime dependencies, the packages above and matching `hermes`, `codex`, `gh` and `git` executables on PATH. The Python interpreter running the test needs to be able to import the Hermes modules. Commit changes first. This test clones **HEAD** into a temporary directory. If running Hermes directly from source, ensure its launcher can still find the checkout with a clean environment and an unrelated current directory.

From the Hermes source tree, install its supported Node toolchain and desktop dependencies. Run `node apps/desktop/scripts/build-webapp.mjs` to produce the browser renderer. Back in the Galère checkout use absolute paths for an installed Chromium executable and the renderer.

```sh
python -m tests.native --hermes "$(command -v hermes)" \
  --chrome /absolute/path/to/chrome \
  --webapp-dist /absolute/path/to/hermes-agent/apps/desktop/dist-webapp
```

Add `--copilot` with GitHub Copilot CLI on PATH to use both coding tools. The first card has a Codex Developer and a Copilot Reviewer. The test switches the Developer to Copilot in the live workflow while preserving the started card. The next card opens in Copilot. With a browser this also exercises Copilot’s real terminal. Add `--live-upgrade` to check a pinned reinstall with a tab open.

To check an update during a real Worker turn, run the test without a browser.

```sh
python -m tests.native --hermes "$(command -v hermes)" --live-upgrade
```

The local model holds the Developer’s first reply. The test activates a repair from the managed Repair Service’s checkout, then advances the local upstream branch to a revision containing the fix and another change. It runs `hermes plugins update galere` and checks automatic closure. The original process, session and slot must survive the update and gateway restart. The test then releases the reply and checks that Galère collects it once and completes delivery.

Replace `--chrome /absolute/path/to/chrome` with `--firefox` to try the same path in Playwright’s Firefox. Omit both the browser and `--webapp-dist` to exercise installation, profiles, restart, delivery, removal and reinstall without a browser. Add `--systemd` on Linux to launch the gateway in a temporary user service with `KillMode=mixed` and check the independent Worker scope. Use `--keep` only when diagnosing failures. The temporary root then retains logs, test-only keys, temporary browser sign-in data and the synthetic project. Keep it private and delete it when finished.

The runner clears inherited account settings, starts local model endpoints, installs a disposable Git clone via Hermes, provisions four profiles and drives the real cron script. It imports a synthetic GitHub App PEM with `hermes galere-import-key`, deletes the download and checks the stored App ID and key through Hermes. It checks that plugin settings omit the key and Staff cannot import one. The [import tests](../tests/test_keys.py) also cover interactive file selection, cancellation, invalid files, malformed settings and multiple App IDs.

In that private clone only, [the fixture](../tests/native_external.py) redirects the GitHub HTTP client and Git clone URL to loopback servers. The checked-in plugin has no switch for substituting an origin. The interactive Project Manager changes the active configuration in Git through the registered tool. The Technician reads health data. During a Developer turn, the test changes both the Developer and Reviewer prompts and restarts the actual gateway. The Reviewer must still use the original instructions. A scheduled review and a second card parked before its first dispatch must see the edit. The test stops the gateway again before the Developer replies and starts it after the response is ready. It checks the original PID, thread, slot count, offline result, review gate, operator approval, one merge and closure.

The Technician also escalates a synthetic incident and the Repair Service prepares a local checkout. After delivery, two manual runs of the Architect schedule and one of a fixture-only Reviewer schedule check fresh threads, checkout cleanup and role-specific memory. Browser mode verifies the same-thread operator conversation, explicit release, card controls, navigation, statistics and a narrow viewport. In the installed WebApp the browser creates a step and previews its prompt. It adds that step to a copy of the development pipeline, tests the destination with a sample reply, saves, leaves the page and reopens the copy. It then removes the step, checks the restored destination and deletes the copy and the now unused definition.

With a browser, the [terminal check](../tests/native_session.py) opens the same Developer conversation using the installed `hermes galere-session` command and the Worker’s real Codex or Copilot terminal in a pseudo-terminal. The local model must receive the earlier WebApp question and the new message together. It requests a shell command that checks the existing checkout and the test App’s access without printing credentials. The test exits the CLI, confirms the hold and uses `--release`. Only the local model and disposable GitHub fixture receive requests.

The Technician opens a Forum topic and requests Repair Service. The browser checks the answer, follows the run log and returns to the archived discussion. A GitHub Manager asks a question about a card, reads an operator reply and closes the topic. The card must still wait for approval in the simulated repository.

The Prerequisites table tests Git, GitHub CLI, both coding tools and the imported App using the installed plugin. App setup opens the GitHub registration link in a separate tab. Playwright intercepts it before any external request and verifies the owner, privacy and permissions. Back in the wizard, the test rejects an invalid file, cancels a key replacement, confirms a second attempt and verifies access with the new key. The second project must have an existing label. The fixture removes it after verification and refuses creation until the operator rechecks. During startup the fixture separately revokes permissions and deletes the label. Both failures leave the project paused. The browser opens the log, checks the failed item, retries after repair and confirms every completed step before pause and removal. The entire exercise uses temporary credentials. The local GitHub fixture reports permission metadata and implements only the operations needed by these tests.

With a browser, add `--live-upgrade` to replace the plugin while the gateway is running, while an unsaved card is open. The browser checks that the operator can still copy the draft, reloads the tab, then takes control of a Worker. The two test builds differ only in a Python comment and their generated identifiers. This scenario starts with a deliberate pin. It verifies that `--expect` detects when `--force` retains the old revision, then moves the pin explicitly with `--ref`. This exercises an update that keeps the same version number, the existing project and previously saved credentials. The next scheduler check refreshes the four managed profiles. The runner asks each profile for its in-memory build and compares it with the updated files. Both builds redirect external services to loopback. The disposable installation disables only the CPU threshold so unrelated builds cannot skip test jobs. The deterministic scenarios exercise resource limits with a controlled probe.

When removing the second project, the browser waits for the completion notice and checks the removal log. Closing the confirmation dialog only starts the operation.

Before removing the first project the runner force-installs the same plugin again. It checks that the original project, pause setting, Git revision, closed card, archived discussion with its run link, managed profiles, Worker memory and GitHub App key are intact.

### How GitHub is simulated

| Level | Real code | Substitute |
|---|---|---|
| Deterministic scenarios | Staff tool registration, Manager logic, transitions, persistence, scheduler and views | [Stateful repository fixture](../tests/fake.py) with named users, issues, labels, comments, commits, reviews, published artifacts and explicit time |
| API contracts | App JWT signing, repository scope, access checks, pagination and acknowledgement recovery | Generated RSA keys and scripted HTTP responses in [test_github.py](../tests/test_github.py) |
| Delivery and installed plugin | Codex app-server, Copilot CLI, shell commands, Git, `gh`, staff tools and GitHub REST clients | [HTTPS server](../tests/local_github.py) bound to loopback with an ephemeral certificate, App registration and installation checks, installation tokens, REST and selected GraphQL queries. A [Git HTTP server](../tests/local_git.py) backs branches with a real bare repository. |

The local server validates the App signature, short lifetime and scoped repository request in the native run. Test Workers push real commits, publish a PR, inspect its exact revision, sign a review and merge only after the fixture operator approves. The test compares the final Git tree and commit, all write operations and Manager closure. A lost-acknowledgement case checks that a successful write is discovered before a retry. Unsupported routes fail the fixture. The simulation makes no claim to reproduce all of GitHub's permissions, merge methods, CI or branch protection behavior.

## Starter scenarios

| Scenario | What it should catch |
|---|---|
| [Issue to delivery](scenarios/issue-to-delivery.yaml) | A duplicate intake, a review treated as operator approval, a premature merge or a second delivery. |
| [Forum handoff](scenarios/forum-handoff.yaml) | A lost escalation during a gateway restart, a duplicate Staff turn, or a reply mistaken for permission to merge. |
| [Gateway restart](scenarios/gateway-restart.yaml) | A duplicate turn on reconnect, a lost offline result, a double transition or an incorrect slot count. |
| [Memory pressure](scenarios/memory-pressure.yaml) | A refused launch counted as work, a leaked slot or a later reading that erases the original reason. Based on [four observed refusals](https://github.com/milyin/hermes-kanban-workflow/issues/217#issuecomment-7779883438). |
| [Conditional testing](scenarios/conditional-testing.yaml) | A change that needs benchmarking reaches review too early. A missing reason must trigger a correction in the same session before the Tester is dispatched. |
| [Malformed review](scenarios/malformed-review.yaml) | A broken reply treated as a verdict or a second full review in place of a correction. Based on [a Reviewer returning invalid JSON](https://github.com/milyin/hermes-kanban-workflow/issues/119). |
| [Overlapping schedule](scenarios/overlapping-schedule.yaml) | A skip counted as a failure, an unwanted catch-up run or reuse of the previous scheduled session. Based on [item 9 of a deployment report](https://github.com/milyin/hermes-kanban-workflow/issues/54). |
| [Delayed intake](scenarios/delayed-intake.yaml) | A healthy Manager skipped because the next Hermes check entered Galère just over a minute late. The case also checks repeat wake-ups, a genuine missed occurrence and an overlapping turn. |
| [Integrated baseline](scenarios/integrated-baseline.yaml) | A benchmark keeps restarting because its prerequisite is reviewed but still unmerged. The Manager records a wait for closure. A restart, another scan and approval leave the Worker idle until the prerequisite closes. |
| [Report discussion](scenarios/report-discussion.yaml) | A report goes to the Architect. The operator corrects the proposal and approves a revision after a gateway restart. The approved update closes only the investigation. |
| [Rework loop](scenarios/rework-loop.yaml) | A change request sends a task back to development repeatedly. The budget must survive a gateway restart and pause the card before another Worker turn. |
| [Umbrella tracking](scenarios/umbrella-tracking.yaml) | A reviewed breakdown mistaken for completion of a project goal. The same card becomes a plan. The second task to enter the system starts first because the Architect ranked it higher. |

The Forum, restart and delivery cases are constructed examples. The memory, review and scheduling cases use selected observations from the earlier workflow. The delayed intake case uses the relative check times and skipped occurrence from Galère 0.1.3. It replaces the project and identities and simulates the subsequent checks.

[Writing a scenario](scenarios/README.md) defines the time model, fixtures, actions and assertions. The [versioned schema](scenarios/scenario.schema.json) checks document structure. The runner must also validate the order, actors, bindings and allowed operations before replay.

## From a real failure to a regression test

Start from a Runs entry, a Stats interval or a case the Repair Service is investigating. Keep a bounded, local record of structured facts with the ordinary run history. Use the existing records and a synthetic reconstruction. Galère does not record every provider exchange or automatically send incidents upstream. Run the tests in a disposable checkout of the candidate repair, leaving the installed copy and live project untouched.

### What to keep

| Part of the local record | Contents | Use in a test |
|---|---|---|
| Starting conditions | Build and fixture versions, relevant configuration revisions, pipeline snapshot, active sessions, dependencies, occupied slots and due times | Recreate the smallest equivalent setup through normal commands. |
| Inputs from outside Galère | Operator actions, actor identities, schedule occurrences, probe values, external reads, agent replies and process exits | Supply these as inputs at the corresponding time or request. |
| Requests and effects | Worker prompts by purpose and link set, Staff tool requests, outbound writes, acknowledgements, state transitions and visible outcomes | Compare with actual behavior. Never feed an observed transition back as a command to force the same outcome. |
| Ordering | Relative time, sequence within each source, actor, card, session, invocation, request and the event each reply answers | Reconstruct the order that mattered, including overlapping work. |

Store references, status codes and selected structured fields. Exclude credentials, environment dumps, raw prompts, transcripts, repository contents and personal data. Replace identities, URLs, paths and revisions with consistent local aliases. Preserve equality, distinct actors and permission relationships. When the bug depends on text or malformed bytes, create a small synthetic equivalent and verify it reproduces the failure.

### How to build the case

1. **Find the first wrong effect.**
   Follow its request back to the last known good state.
   Include relevant earlier events, such as a different project consuming a resource.
   A screenshot or a final card alone can suggest a case but cannot establish event order.
2. **Reconstruct the inputs.**
   Match a recorded reply to the observed request by role, task, session, attempt and relevant arguments.
   Do not assign responses by global call number.
   If a changed request makes the recording inapplicable, show the difference.
   Never substitute the next convenient reply.
3. **Write an independent expectation.**
   Keep the observed failure in the incident note.
   Derive the assertion from the agreed rule.
   A recording in which two Reviewers started should yield an assertion requiring one.
   If the correct behavior is unsettled, keep the case as a reproducer until the operator settles it.
4. **Reduce and vary.**
   Remove unrelated events one at a time, keeping each request with its reply and preserving the same first failing assertion.
   Move one relevant event across a boundary or change one data value to create a control.
   Preserve the original reproducer.
5. **Verify and retain.**
   Where an affected build is available, demonstrate the intended failure there, then repeat against the proposed fix in clean environments.
   A scenario that fails to load on the old build has not reproduced the incident.
   Keep the case and the tested versions with the local repair.
   Rerun it when assessing a newer upstream release.

Use `recorded` only when the relevant inputs and order are known. With missing data, explicitly reconstruct the gaps, label the case `adapted` and describe the assumptions. Use `constructed` for a new hypothesis. If a portable case needs another external behavior, add a small fixture operation and a contract check, leaving existing cases intact. A contract change that alters the meaning of older data needs a new fixture version or an explicit migration.

Before sharing, run the sanitized case without the original capture. Inspect the scenario and its failure report for identifying content and secrets. Keep private recordings outside Git. Only a reviewed, self-contained example belongs in the shared scenario library. The Repair Service can do this as part of the same repair, without starting a second development pipeline.

### Worked example from the previous workflow

In [the memory incident](https://github.com/milyin/hermes-kanban-workflow/issues/217#issuecomment-7779883438), four attempted starts had less than 1,024 MiB available. A later periodic sample showed 1,291 MiB. The report establishes the readings but leaves the precise scheduling history incomplete.

The [adapted case](scenarios/memory-pressure.yaml) preserves each reading in its own row. It supplies available memory to the probe. Galère must decide to refuse the start, release the slot and preserve the original measurement on the timeline. A later sample must leave that marker intact. The final scheduling opportunity and successful launch are a synthetic control. A fresh incident with the same shape needs only one additional parameter row.

## What executes

Use the production entry points and a fresh instance of the production store in a temporary directory. Inject dependencies only where the process interacts with the outside world. The runner and fixtures ship as source for reproduction. The plugin never imports or runs them.

| Exercise Galère's real code | Supply from the test |
|---|---|
| Card commands, pipeline snapshots, validation, eligibility, priority, slot accounting and retries | WebApp operator actions, clock, timer delivery, resource readings and controlled ID generation |
| Staff tool registration, identity checks and handling of card commands | Scripted Hermes model responses, including tool calls from the assigned profile |
| Prompt assembly, Worker dispatch, result decoding and session recovery | A harness double that accepts requests, reports progress, holds a session open, returns bytes or exits |
| Project integration, credentials selection and external effect checks | Synthetic App identities and a local simulation of the GitHub operations used by the scenario |
| Durable run records, restart reconciliation, scratch directory cleanup and configuration updates | Disposable directories, local Git repositories, disconnects and process failures |
| Runs, Forum, health, Stats and WebApp data | A reader of the real views plus a separate test log at the boundaries |

Keep the role boundaries intact. A scripted Worker sees the instructions and links Galère sends. It cannot change a card. A scripted Staff member proposes a tool call through the same interface as a real profile. The test must observe the tool's actual response. A rejected call cannot make the requested change. The fake GitHub service knows about users, issues, reviews, commits and PRs. The card engine sees only its usual links and administrative data.

The simulation proves what happens **given** a particular judgment. For example, it can check what happens when the Manager reports an operator's approval. Checking whether the Manager understood an ambiguous comment requires a separate evaluation of its prompt and model. Keep those results distinct from repeatable regression tests.

## One run

1. Validate the scenario and resolve its fixture version.
   Create a fresh home, project, store and local checkouts.
   Start from known configuration, memory and synthetic identities.
   Deny external connections and inherited credentials.
   Local integration tests can open only their own loopback endpoints and sockets.
2. Set virtual time.
   Advance directly to the next input or due timer.
   Drive the real scheduler through its usual wake-up path.
   Give the harness control over wall time, elapsed time, random values, generated identifiers and completion order.
   There are no sleeps in a scenario.
3. Deliver one input.
   Run all immediately runnable work until every remaining operation is waiting for time, a reply or an explicit release.
   A Worker can remain active at this point.
   Check assertions at that instant, before delivering the next input.
4. On a simulated gateway failure, discard gateway memory and pending callbacks.
   Preserve only actual durable state, independent Worker processes represented by the double, and external state.
   Boot a fresh gateway component against that store.
   Let Galère discover survivors itself.
5. Compare the observed actions and views with the assertions.
   Run once more from an empty home with identical inputs.
   Compare normalized traces and final views.
   A repeatable wrong outcome still fails the assertions.

At equal timestamps, deliver already due timers in stable registration order and then scenario steps in file order. Run newly due work after each input. To test the reverse order, hold an observable event at its boundary and release it after the competing action. For example, deliver the old Worker's reply just before and just after **Restart Card**. Save the chosen order with the case. A random seed alone cannot reproduce a race.

Unexpected external calls fail the case. No double falls back to a live provider. An unmatched reply, an ambiguous request, missing input, exhausted step budget or unsupported fixture version is a test error. Report it separately from a product assertion failure. Cap simulated time and event count so an immediate retry loop produces a useful failure.

## What to compare

Record each external request at the point it leaves Galère, even if the caller times out. Record committed state changes separately. Count attempts and effects independently. A lost acknowledgement can produce two attempts and one actual write. Check the external state to establish which happened.

Use stable names for generated IDs and paths while preserving identity, actor, ordering and multiplicity. A second session must receive a second name. Keep the measured values, revision identities, elapsed times, outcome codes and links that affect the test. Compare structured fields and relevant prompt inputs. Exact prose comparisons belong only in cases about wording.

Check these properties after every settled step and examine the entire trace for prohibited actions.

- A card step has at most one active owner.
  A stale reply cannot progress a restarted, parked, deleted or operator-controlled card.
- Worker slots equal the active card and scheduled Workers per project.
  The installation total also includes standalone Ollama Workers.
  Staff, refusals and skipped occurrences contribute zero.
  A gateway outage preserves the occupancy of surviving Workers.
- No dependency cycle is committed.
  A dependency can stop a transition after a successful Worker reply.
- A missed cron occurrence leaves no pending run.
  A refused card stays eligible for a later attempt.
  Neither event creates a runtime block.
- In GitHub cases, require evidence of the operator's agreement before closure and verify delivery where a merge is required.
  Inspect the simulated external records as well as the card.

On failure, show the first divergent step, virtual time, triggering input, expected and actual observation, relevant card and run IDs, active sessions, occupied slots and pending timers. Include a short surrounding trace and the exact scenario revision, parameters and event order needed to repeat it.

## Where to run the scenarios

| Check | Environment | Evidence |
|---|---|---|
| Every change | All deterministic cases, twice in fresh stores, without a network or model account | Same normalized traces and passing expectations. An intentional duplicate dispatch, ignored threshold or stale reply must break the corresponding check. |
| Integration changes | Disposable Hermes home, scripted local provider, real plugin entry points, Codex and Copilot with local responses, temporary Git repositories and a browser | Replay the relevant interactions through the real adapters. Compare observations with the simulation. Exercise profile switches, the card controls and Stats through the WebApp. |
| Release candidate | Installed plugin on Linux and macOS, with a gateway and Workers isolated from the operator's installation | Check install, update and recovery with [real process lifetimes](HERMES.md#reconciliation-rules-to-test). Verify cleanup of test processes, sockets and scratch directories, including after failure. |

The earlier workflow's [Hermes fixture](https://github.com/milyin/hermes-kanban-workflow/blob/e066441c5c4e180e69d7925824598fc90a59624b/doc/HERMES_FIXTURE.md) is a useful precedent for a local model and disposable home. Real processes use readiness signals and bounded waits. Compare causal ordering and counts across platforms. Exact wall-clock duration belongs only to the virtual clock tests.

## Additional regression cases

| Variation | Decisive observation |
|---|---|
| Reply arrives after takeover, parking, deletion or **Restart Card** | Old work cannot advance the card. Only Restart Card loads the latest pipeline for the same card and clears all of its sessions. |
| Review is retried after a valid delivery, as in [issue 123](https://github.com/milyin/hermes-kanban-workflow/issues/123) | A routing retry preserves the delivery links. A new delivery supersedes them. |
| A dependency appears as a Worker finishes | The engine can wait despite a successful result. A cycle is rejected. A later Manager correction unblocks the right step. |
| Two projects share a busy machine and one scheduled Worker outlives its next occurrence | Each project respects its slots. No catch-up job appears. Repeated skips across services trigger repair. |
| Two installations share an issue, or a stack receives approval out of order | No early closure or merge. Removing an intake label leaves an existing card intact. |
| An external write succeeds but its acknowledgement is lost | The next attempt discovers the existing delivery. Exactly one external artifact exists. |
| The Worker never returns a usable result | Retries stop at the configured bound. The Technician receives the case and can call the Repair Service. |
