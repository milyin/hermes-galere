# Galère 0.7.0 verification

Use [Verify an update](SETUP.md#verify-an-update) to check your own installation. The following results come from isolated test homes on Linux under WSL2. See [Testing](TESTING.md) for reproduction and [Catalog preparation](CATALOG.md) for publication.

## Codex and GitHub Copilot on 21 December 2026

The [delivery tests](../tests/test_delivery.py) ran the same GitHub scenario three ways with real Git, `gh`, Codex CLI 0.178.0 and GitHub Copilot CLI 1.0.128. A team using only Codex, a Codex Developer with a Copilot Reviewer, and a team using only Copilot all reached the same approval, merge and closure. Model responses, repositories and GitHub identities were local fixtures.

The [installed Hermes test](TESTING.md#installed-hermes-and-browser) with `--copilot --systemd --live-upgrade` changed the Developer from Codex to Copilot during an active turn. The first card kept its original choices through a gateway restart. The next card picked up the change. The operator resumed the same Copilot conversation first in the WebApp and then through `hermes galere-session`. A shell command confirmed the original checkout and the test GitHub App identity. Disconnecting left the card held until explicit release.

[Process tests](../tests/test_copilot.py) also checked command execution outside the checkout, a loopback connection, sign-in failure, scoped credentials, a scheduled correction and memory across fresh sessions. Chromium and Firefox exercised a [Copilot-only setup and a mixed team](../tests/session_browser.py). The tests use a private model endpoint and a simulated account catalog. A separate signed-in Copilot smoke test verified an unattended command and a resumed turn in a disposable checkout. No user issue or pull request was needed.

## Direct Worker sessions on 21 December 2026

The [terminal tests](../tests/test_terminal.py) cover ambiguous card IDs, control during a running turn, interruption, a second terminal, queued messages, card scratch directory cleanup, a missing thread and release after a restart. A separate process retained both locks when its launcher stopped. The card stayed under operator control after the last process exited.

Chromium and Firefox passed the [session walkthrough](../tests/session_browser.py). The operator copied the Developer command on a card with two Workers. At a phone width of 360 pixels with clipboard access denied, the browser selected the entire Reviewer command for manual copying. Both browsers blocked conflicting actions while a terminal controlled the card. The [installer walkthrough](../tests/terminal.py) included the new command’s help.

The [installed terminal check](../tests/native_session.py) used a real Hermes CLI and Codex terminal with a local Responses endpoint and a simulated GitHub installation. The direct message carried the earlier WebApp question and answer. A shell command confirmed the original checkout and scoped App access without receiving the App private key in its environment. Exiting Codex kept the card on hold. Explicit release left its pipeline position intact.

## Forum and navigation on 20 December 2026

The [46-step Forum scenario](scenarios/forum-handoff.yaml) starts with a reviewed pull request. The GitHub Manager asks a question, gets the operator’s reply and invites the Technician. A restart occurs before delivery. The Technician brings in Repair Service. Seven posts stay in one discussion. The card still waits for approval on GitHub after the conversation closes. A later source approval allows exactly one merge.

The [Forum tests](../tests/test_forum.py) used two projects and four Staff roles. An uninvited profile could not read or change a topic, even with its ID. Concurrent scheduler calls claimed each mention once. A new request during a turn survived restart. A failed or silent response reached the next participant. The eighth automatic turn triggered the limit before a ninth could start. Concurrent migration preserved earlier requests, links and closure states.

The [installed-plugin run](../tests/native.py) used the Hermes CLI, gateway, managed profiles and WebApp with simulated model responses and GitHub. Repair Service received the Technician’s request, prepared a separate checkout and replied to the operator. The browser opened the archived topic, followed the delivery log and returned to the discussion. A forced reinstall kept the messages and run references. A separate [upgrade](../tests/upgrade.py) from 0.5.0 reached the new gateway from an existing tab and a fresh browser while Hermes still had an older HTTP reader. After restart the new HTTP API served the checks directly.

The [browser walkthrough](../tests/forum_browser.py) covers reply drafts, invitations, visible unread counts, closure during a reply, project selection and the repair record. **Runs**, **Stats** and **Forum** open directly from the main navigation. Switching between Runs and Stats preserves the run filter. Chromium and Firefox passed the Forum and keyboard navigation checks, including a 320-pixel layout. Python 3.11 and 3.14 each passed 580 tests. All 16 simulation cases produced matching traces on repeated runs. All seven systemd recovery checks passed.

## Shorter pipelines on 20 December 2026

This section records version 0.5.0.

A [report replay](../tests/test_reports.py) sent one card through `develop → propose → decision → apply → close`. The proposal quoted an old list of possible changes. The final update was a signed comment in French. Galère followed the Architect’s result and checked the supplied publication. The test rejected wrong authors, missing updates and withdrawn approvals in separate cases.

The [umbrella tests](../tests/test_planning.py) completed an independent review without requiring the participants to copy commit IDs into their comments. A change to the goal or integrated revision during assessment returned the card to the Architect. An invalid replacement checklist preserved the last valid task list until the next correction.

The [template upgrade test](../tests/test_documents.py) saved the shorter routes while a Developer was working. The running card kept the original checks. A queued card picked up the replacement operations at dispatch. A second merge produced the same file. All 14 [editor tests](../ui/pipeline-draft.test.mjs) passed. A [custom umbrella path](../tests/test_planning.py) inserted a summary operation between `more_work` and the subtask wait. The Architect ran that operation before the card began waiting.

The [process tests](../tests/test_delivery.py) ran the real Codex, Git and GitHub CLI programs with a local GitHub simulator and scripted model replies. The Architect revised a plain-language proposal, recorded the decision in the approved plan and closed the investigation under its own GitHub App. The independent Reviewer verified the actual checkout without copying commit IDs into the comment.

Both Chromium and Firefox completed the pipeline, planning, document and operator walkthroughs. The [installed-plugin run](../tests/native.py) retained a Developer’s session and slot across a gateway restart, collected one offline result, then completed review, approval and delivery. A [live upgrade](../tests/upgrade.py) from 0.4.0 passed in the existing tab, a new browser and after restart. A separate recovery test reproduced an old HTTP handler and verified its replacement on the same gateway.

Python 3.11 and 3.14 each passed 546 tests. All seven systemd recovery checks passed, and the 15 [simulation cases](TESTING.md) produced identical traces on two runs. Both browsers verified that removing the publication requirement from a draft proposal removed `links.proposal` from the required fields. Undo restored the requirement. No live repository was used in those tests.

## Project and workflow editors on 20 December 2026

This section records version 0.4.0.

The [configuration walkthrough](../tests/document_browser.py) edited a Worker’s goal and instructions in the forms, changed the same draft in YAML, navigated to a duplicate key and used Undo and Redo across tabs. Chromium and Firefox both preserved the saved comments and showed the updated values after reopening.

The same test installed a different template in the fixture. The workflow merged cleanly. The project had a real `git merge-file` conflict. Both browsers blocked saving it, exercised each side of the conflict and requested a simulated Repair Service proposal. The proposal changed neither Git file until the operator explicitly saved. The [native test](../tests/native.py) also collected a proposal through the installed managed Hermes profile using a loopback model provider.

The [document tests](../tests/test_documents.py) cover migration while a card is running, malformed files, stale revisions, independent template bases, recovery from local configuration drift and restoring a Git backup. The [history tests](../tests/test_history.py) cover skipped starts, completed jobs removed from the schedule, pagination and redaction.

## Reusable steps on 20 December 2026

This section records version 0.3.0.

The [step tests](../tests/test_steps.py) exercised independent prompts for the same Worker, shared definitions with different destinations, renamed outcomes, explicit publication checks and an interrupted upgrade. They checked linked choice protection in project edits and Git sync. Invalid publication links went back for correction or followed a configured alternate route. A transient provider failure retained the answer.

The [rework replay](scenarios/rework-loop.yaml) reached the configured visit limit through development and review with a gateway restart in the middle. It paused before another turn. Separate tests held and released a prerequisite, resubmitted the same approval, changed an integrated revision and waited for genuinely new subtasks.

The [documentation walkthrough](../tests/gallery.py) built the [testing branch](PIPELINES.md#add-a-testing-step) in the WebApp. It checked the published reply example, the missing reason and the ordinary path to review against a temporary project. Screenshots in the guide use fictional projects and accounts.

Python 3.11 and 3.14 each passed 480 tests. All seven systemd recovery checks passed, and the 14 simulation cases produced identical traces on two runs. The 12 [editor tests](../ui/pipeline-draft.test.mjs) and six [site tests](SITE.md) passed. Chromium and Firefox each passed the 29 pipeline checkpoints, including a draft with a missing route, a second edit during a refresh and recovery from a paused loop.

The [upgrade test](../tests/upgrade.py) updated an active Hermes 1.0.7 gateway from 0.2.0. It verified the installed build and all four prerequisites in the existing browser, a new browser and after restarting the gateway. In a separate [installed-plugin run](../tests/native.py), a Developer kept its session and slot across a gateway restart. Hermes collected the offline result once, then completed review, approval and delivery against a local GitHub simulator.

In the [installed WebApp](../tests/native_browser.py), the operator created a Worker step, previewed the rendered prompt and inserted it into a copy of the development pipeline. A test reply followed the selected branch. The operator saved the draft, left the page and reopened the pipeline. Removing the position restored the destination. After saving that change, the operator could delete the unused step.

## Configurable pipelines on 20 December 2026

This section records version 0.2.0.

The [pipeline editor walkthrough](../tests/pipeline_browser.py) changed all three pipeline names and all four Worker names, added a benchmark result, moved the review step and changed the rework destination. Chromium and Firefox each exercised the real bundled UI, API and scheduler against a temporary project and a simulated GitHub installation. The inline editor inserted a Tester, redirected two incoming routes on removal and restored both with Undo. A bad draft selected the offending step. Reply preview, correction history, an in-flight rename, a blocker, a proposal and an independent goal review all followed the configured graph.

| Check | Observation |
| --- | --- |
| [Shared subtasks and whole-goal review](../tests/test_pipelines.py) | A single shared task held two umbrellas open. After both passed, the parent Reviewer declined an incompatible integration. The parent required another assessment, independent review and a new operator decision after the repair. No project schedule was enabled. |
| [Conditional testing](scenarios/conditional-testing.yaml) | A missing reason returned to the original session. The corrected reply started the Tester. Redelivery after a simulated gateway crash caused just one review request. |
| [Partial cross-repository merge](../tests/test_delivery.py) | Real Git, Codex and GitHub CLI processes ran against loopback services. A scheduled Architect reproduced a version mismatch, recorded both revisions and opened one repair. A second fresh pass reused the issue. |
| [Upgrade and recovery](../tests/test_pipelines.py) | The converted configuration kept disabled jobs off. Existing holds, sessions and valid decisions survived a second startup. A review in flight under the old protocol could still finish. A prolonged simulated provider outage released the slot and retained the reply for rechecking. |
| [Changing the task list](../tests/test_pipelines.py) | A Manager scan finished during a split. The Architect’s signed lists kept both cards waiting on a shared task. Reversing the parent relation in one pass avoided a false cycle. A separate [approved report](../tests/test_reports.py) added required work before assessment could start. |
| [Native Hermes upgrade](../tests/upgrade.py) | A new WebApp installation, a live update from 0.1.8 and recovery from the earlier “Unknown operator command” failure each passed in a fresh browser and after gateway restart. The repair test also detected the old HTTP API and refreshed it without restarting the gateway. |
| [Browser checks](TESTING.md#operator-tasks-and-accessibility) | Chromium and Firefox each passed 23 pipeline, 19 planning, 111 operator and 38 layout checkpoints. The archive test opened an investigation completed under the previous version and followed links to the original findings, proposal, operator approval and revised plan. Both followed the public site and PR preview, including keyboard input during a delayed documentation search. |

A separate [intake regression](../tests/test_pipelines.py) distinguished an unselected issue from a selected one, then removed its label after intake. The existing card stayed active. Both browsers checked the instructions for unselected issues, pending intake and unavailable sources on wide and narrow screens.

Seven [editor tests](../ui/pipeline-draft.test.mjs) checked the saved references, branch insertion, required fields and revision handling. The browser walkthrough also kept a draft while another session changed a Worker prompt and schedule, then blocked a conflicting edit. A simulated activation failure rolled the rejected revision out of project Git and preserved Worker notes and other staged work.

Python 3.11 and 3.14 each passed the full test suite. All seven systemd recovery checks passed. Each of the 13 simulation cases produced identical traces on two runs.

The tests prescribe model replies and operator decisions. They check routing, evidence and side effects. An independent reviewer can still miss a real integration problem. The earlier records below refer to the workflows and versions in use at their dates.

## Cleaning up a closed card on 19 December 2026

The [card scratch directory regression](../tests/test_cards.py) reproduced a failure when a benchmark left nested read-only directories in two Worker checkouts. The closed card’s cleanup now retries once after restoring owner access on its directories. A symbolic link to an active card and a hard link to its input file left the active folder, content and permissions intact. An unrelated permission failure still stays queued for recovery and alerts the Technician once.

## Repair records during updates on 19 December 2026

The [repair tests](../tests/test_operations.py) simulated replacement of the installed plugin while the Repair Service was saving a new investigation, proposal or assessment. In each case the final build check rejected the write. The notebook, notices, prior patches and event history stayed intact. The tests retried the interrupted operations and checked that a candidate from another build could be reassessed but could not be proposed as a current fix.

## Restarting a report discussion on 19 December 2026

The [discussion tests](../tests/test_reports.py) reproduced a failure where a restarted investigation reused the same report, App and Worker signatures. Galère accepted the previous proposal and the old decision. The corrected version rejects that proposal after both a restart and deletion followed by fresh intake. It also requires a fresh review when the evidence changes during a turn.

Two recovery checks cover interruptions. If the Architect published a proposal and the reply was lost, a retry after a gateway restart recovered the same comment without posting a duplicate. Upgrading Galère during an open discussion preserved the proposal and session. The Architect could apply the subsequent decision with the new version in its signature.

Python 3.11 and 3.14 each passed 335 tests. Seven systemd recovery checks passed and all 12 simulation cases produced matching traces on two runs. Chromium and Firefox each passed the 15 planning and discussion screens.

## Waiting for an integrated result on 19 December 2026

| What we tested | What happened |
|---|---|
| [Integrated baseline](scenarios/integrated-baseline.yaml) | A benchmark started on a reviewed change and reported that it needed the merged result. The Manager registered the wait. The card used no slot through another scan, a gateway restart, operator approval and integration. Closing the prerequisite resumed the original Developer session once. |
| [Mixed dependencies](../tests/test_cards.py) | A card waited for one prerequisite to close while another remained available for stacking. A change during a run took effect before the next step. Cycles, invalid subsets and stale conditions after deletion were checked. |
| [Operator tasks](../tests/usability.py) | Chromium and Firefox each passed 111 primary checkpoints, including selection, removal and editing of **Wait for closure**. Each browser also passed 15 planning and discussion screens, 38 layout checks and the public site and PR preview tests. |
| Automated checks | Python 3.11 and 3.14 each passed 325 tests. All 12 replay cases produced equal traces on two runs. Seven process recovery checks passed under the systemd user manager. |

## Report discussions on 19 December 2026

| What we tested | What happened |
|---|---|
| [Developer report](CARDS.md#decide-what-to-do-with-a-report) | A scripted model drove real Codex, Git and gh processes against a local HTTPS origin. The Developer published the report. The same Architect thread posted the proposal and revision, updated the approved umbrella and closed the source issue using its own App. The fixture recorded those five writes and no merge. |
| [Decision checks](../tests/test_reports.py) | A held report kept its identity, generation and sessions. Earlier replies, other authors, edits, a later objection, missing plan updates and mismatched links prevented closure. A lost closure response completed without repeating the write. A report accompanying a PR retained the code pipeline. |
| [Operator tasks](../tests/planning_browser.py) | Chromium and Firefox each passed 15 planning and discussion screens, including narrow layouts, held report guidance, direct comment links, the decision count and the updated plan. Each also passed 110 main checkpoints and 38 layout checks. Both browsers passed the documentation and PR preview tests. |
| Automated checks | Python 3.11 and 3.14 each passed 321 tests. All eleven cases produced identical traces on two runs, including the [37-step report discussion](scenarios/report-discussion.yaml). Seven process recovery checks passed under the systemd user manager. |

The tests provide the operator’s decisions and scripted model replies. They verify the protocol, observed writes and identity checks. Natural-language judgment and the quality of each proposal depend on the configured models.

## Project planning on 19 December 2026

| What we tested | What happened |
|---|---|
| [Umbrella intake](CARDS.md#umbrella-issues) | Access checks distinguished a missing intake label from a missing `umbrella` label. Converting a reviewed breakdown preserved the card history, removed its old approval request and kept it open. |
| Ordering and scheduling | Two competing plans reordered real dispatch without interrupting active work. A one-slot project delivered its approved change first. The last delivery triggered a fresh assessment and repeated unchanged scans started no more work. |
| [Integrated verification](CONTRACTS.md#planning-and-final-verification) | Real Codex, Git and gh processes used a scripted model and a local HTTPS GitHub fixture. The Architect published a plan. QA checked a separate checkout and posted a report. A later simulated operator decision allowed closure. Separate tests withheld or invalidated approval after a target, plan, task or requirement changed. |
| WebApp and documentation | Nine planning checkpoints passed in Chromium and Firefox, including card conversion, ordered work, mobile navigation, settings and logs. On narrow or short screens the navigation now scrolls with the page to keep controls visible. The documentation browser check passed with the planning screenshot, PR preview links and search. |
| Automated checks | Python 3.11 and 3.14 each passed 288 tests. Ten replay cases each produced two equal traces, including the [29-step umbrella scenario](scenarios/umbrella-tracking.yaml). Seven recovery tests passed with the systemd user manager enabled. |

## Repository checks, startup and updates on 19 December 2026

| What we tested | What happened |
|---|---|
| [Project prerequisites](SETUP.md#review-the-connection) | A missing label, forbidden label lookup, unknown repository or insufficient grant stopped setup. Removing the label after verification stopped creation. The browser kept the draft so the operator could correct and retry it. |
| [Startup](SETUP.md#start-automation) | Holding a profile request showed completed steps, the running step and the remaining work. The log opened and closed during the wait. Earlier failures stayed out of the retry log. The project stayed paused on a failed check. |
| Recovery | A simulated Reviewer failed before starting. After a model correction the same session received the missing task under a new request ID. The card reached the operator approval step. |
| Hermes 1.0.7 with Chromium | The installed plugin completed a delivery against the local GitHub and model fixtures. Restarting the disposable gateway preserved the active process, session and slot. The next check collected the offline result once. The browser preserved a draft during an update. A forced reinstall kept project data and the imported App key. |
| [Delayed intake](scenarios/delayed-intake.yaml) | A check 63.9 seconds after the due time failed to dispatch the Manager on the previous scheduler. Replaying the same times with the fix started exactly one turn. Older occurrences and overlaps were still skipped. |
| Managed profiles | A simulated busy profile kept its original turn. After collection, the scheduler refreshed it before dispatch. The check command distinguished a stale profile from a current default gateway. Tests also rejected a mixed source copy during repair and writes from an older in-memory build. |
| [Standalone HTTP API](SETUP.md#refresh-the-http-api) | On Hermes 1.0.7 we reproduced the earlier HTTP 200 error. The updated WebApp recovered through the gateway. The strict check failed until `hermes galere-check --refresh-http` reloaded Galère. A new browser then passed both checks over HTTP on the same gateway process. |
| Automated checks | Python 3.14 passed 263 tests. Nine replay cases produced identical traces on both runs. Seven process recovery checks passed with the systemd user manager enabled. |
| WebApp and terminal | Chromium and Firefox each passed 109 primary checkpoints, 104 with a stale dashboard and 38 layout checks. All five gallery captures passed in Chromium. The 80-column terminal walk covered setup, help, an offline gateway and key import and rotation. |

These tests use generated credentials. Branch rules, model access and organization policies need a [first delivery](FIRST-ISSUE.md) on your own repository.

## Codex access on 19 December 2026

Galère 0.1.2 automatically requests the [Hermes account’s file and network access](SETUP.md#how-codex-runs). The Prerequisites table in that release showed four rows. The earlier screenshots below include a fifth row for the personal Codex approval policy.

The [process test](../tests/test_codex.py) ran Codex CLI 0.178.0 with a read-only personal default and interactive approvals. The probe sent no model turn. A new Worker session and a resumed turn both ran a command without prompting. Each command reached the loopback server and wrote the expected user ID outside the checkout in a temporary home. The Codex settings file remained byte-for-byte unchanged.

In a separate upgrade check, 0.1.2 resumed a thread created with writes restricted to its working directory in 0.1.1. The next turn retained the earlier response and could write outside the checkout. The account’s named read-only permission profile still applied to separate Codex sessions.

On Hermes 1.0.7, a clean installation and an update from 0.1.1 both showed Codex ready without personal permission settings. The Python suite passed on Python 3.11 and 3.14. Chromium and Firefox each passed 100 main browser checks, 95 with an old dashboard and 36 layout checks.

## Installation regression on 19 December 2026

On Hermes 1.0.7 we opened Galère at `605920f`, then installed `37de479` with `--enable --force`. Plugin Doctor passed. The new browser requested `check_prerequisites` and the old HTTP API returned `ok: false` with “Unknown operator command” inside HTTP 200. The Firefox capture below shows what the operator saw.

![Before the fix, all five rows contained dashes and the page reported an unknown operator command.](images/upgrade-before.png)

The [upgrade test](TESTING.md#live-installs-and-upgrades) installed 0.1.1 over that state. It checked the gateway process identity before and after the install. All five rows displayed a result on opening the page and again after **Check again**. Both the reloaded tab and a fresh browser used the updated gateway plugin. The missing App key disabled **Connect a project** and **Restore backup** while keeping **Set up GitHub App** available. No request reached the model. The second Firefox capture shows the same gateway before any restart.

![After the fix, all five rows show results and the remaining task is to set up a GitHub App.](images/upgrade-after.png)

The standalone HTTP API still served the old code at this point. `hermes galere-check` explained why the WebApp could continue. `hermes galere-check --require-http` failed until the test restarted the gateway, then passed.

| Check | Result |
|---|---|
| Hermes 1.0.7 and Chromium | Passed first install, same-revision reinstall, forced upgrade, ordinary update, replacement before the first visit and recovery from the reported failure. A separate clean build of Hermes passed the first install and incident replay used in CI. |
| Hermes 1.0.7 and Firefox | All five installation scenarios passed using a temporary systemd user service. The browser got complete results both before and after each deliberate restart. |
| Hermes 1.0.5 and Chromium | Fresh install, reinstall, forced upgrade, fresh browser and restart passed using the release's own CLI, gateway and renderer. |
| Open browser during a same-version update | The old tab showed a reload notice and preserved the GitHub App form input for copying. A reload restored the working table on the same gateway. |
| Negative control | Removing the gateway method from a disposable build caused the test to fail before the first check completed. |
| Populated installation | After a live upgrade, the WebApp preserved an open card draft and rotated a test App key through the updated gateway. Reinstalling preserved the project, Git history, cards, profiles, memory and replacement key. |
| Verification command | Checked matching installations and a stale HTTP API on running gateways. Tests rejected a wrong target commit, partial file replacement and inconsistent build identifiers. An offline gateway stayed offline. |
| Python | 219 tests passed on Python 3.11.17 and 219 on Python 3.14.9. |
| Browser tasks | Chromium and Firefox each passed 100 primary checkpoints, 95 with a stale dashboard and 36 layout checkpoints. All five gallery captures passed in Chromium. |
| Scenario replay and recovery | Eight scenarios each produced two equal traces on both interpreters. Seven recovery tests passed with the systemd user manager enabled. |
| Documentation | Six build and link tests passed. Chromium and Firefox passed the responsive layout, help, PR navigation, clipboard and search checks. |
| Terminal and plugin validation | The 80-column installer and terminal checks passed. Hermes Plugin Doctor and validation passed, including the SDK surface check. |

These tests use generated credentials and local services. [Deployment limits](#limits-and-checks-for-a-real-deployment) still apply.

## Earlier verification for Galère 0.1.0

The following installation and process results were recorded on 17–18 December 2026 in disposable Linux homes. Those installation runs did not exercise an already loaded HTTP API across a live update.

### What ran

| Check | Result |
|---|---|
| `python -m pytest -q` | 194 passed on Python 3.11.17 and 194 passed on Python 3.14.9. Both runs included the Codex, Git and GitHub CLI process tests. |
| `python -m tests.replay` | All five fixture documents, eight cases, two equal traces per case in fresh stores on each interpreter. A separate negative test deliberately changes the expected dispatch count and verifies failure. |
| `GALERE_TEST_SYSTEMD=1 python -m pytest -q tests/test_recovery.py` | Seven passed, including live cancellation, offline completion, ownership checks and the SQLite upgrade. |
| `ruff check .` and `ruff format --check .` | Passed. |
| `cd ui && npm ci --ignore-scripts && npm audit && npm run build` | Audit reported zero vulnerabilities. The build reproduced the tracked `desktop/plugin.js` byte for byte. `node --check desktop/plugin.js` passed from the repository root. |
| `hermes plugins validate "$PWD" --install-deps` and `hermes plugins doctor "$PWD" --ci` | Passed with the Hermes package manager runtime installed. Manifest, SDK surface, capability registration and security checks passed. The validator describes the CLI limitation in optional host isolation mode. |
| `python -m tests.terminal` | Fresh installation in an 80-column terminal. Passed optional settings, help, hidden key path, input correction, cancellation, rotation and masking checks. |
| [Operator tasks and usability](USABILITY.md#results-on-18-december-2026) | Chromium and Firefox each passed 95 task checkpoints and 36 layout checks. All five gallery views passed in Chromium. See [the reproduction steps](TESTING.md#operator-tasks-and-accessibility) for the automated checks and their limits. |
| Installed Hermes and browser | Passed with a foreground gateway and a transient systemd user service using `KillMode=mixed`. The [native runner](../tests/native.py) and [browser checks](../tests/native_browser.py) cover the paths below. |
| Catalog validator | The Hermes [pinned-entry validator](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/scripts/ci/catalog_validate_pinned_entries.py) accepted the generated entry using a local Git mirror. Public clone access and maintainer acceptance remain separate checks. |

### Environment

- Linux x86-64 on WSL2, kernel `6.18.58.1-microsoft-standard-WSL2`, systemd 249, Git 2.34.1.
- [Hermes v1.0.5](https://github.com/NousResearch/hermes-agent/tree/e84079c39520fd83a678a41cbeaab2c01dc4c114) is the minimum release verified in the original installation tests. The Prerequisites tests used the CLI, gateway and WebApp from [Hermes v1.0.7](https://github.com/NousResearch/hermes-agent/tree/v1.0.7) and Node 26.15.1. [Hermes integration notes](HERMES.md) also record the separate upstream contract tests.
- Codex CLI 0.178.0, GitHub CLI 2.4.0, Chrome for Testing 158.0.8127.88, Playwright Firefox 162.0, Node 26.12.1, npm 11.20.0 and esbuild 0.28.2.
- pytest 9.2.0 on both interpreters and Ruff 0.17.8. The standalone browser checks use React 19.3.1 and axe-core 4.14.1.

### Public installation and help

The [source install](SETUP.md) at `2165c92` ran in a disposable Hermes 1.0.7 home from the public GitHub repository. The WebApp bundle matched the source build, Plugin Doctor passed and `hermes galere-import-key --help` pointed to the published key guide. A separate installed run in each of Chromium and Firefox opened help in a new tab and kept the project draft. The URLs contained no form values.

The [site checks](SITE.md) covered the production path, a nested PR preview, local hosting, internal links, search results and the help targets for installed plugins. In a local Git fixture, the deployment actions published two simultaneous previews, updated one, published the main site again and removed the previews separately. These checks used no live pull request.

### GitHub App key setup

The interactive `hermes galere-import-key` command accepted a hidden `~/Downloads/` path containing spaces. The test deleted the synthetic download and verified a signature with the corresponding public key. Hermes held only the App ID and encoded PEM. Two concurrent imports preserved the existing key. A subsequent rotation changed one App's key and both signatures verified independently. A Hermes scope without credential administration rights could not write a replacement. A managed Technician profile also could not import a key.

A source update from `1566af3` using `hermes plugins update galere` preserved the paused project, Git configuration revision, linked card, Worker note and saved App key. The scheduler stayed off. The installed WebApp bundle matched the new build and `hermes plugins doctor galere --ci` passed.

An earlier upgrade from `841ce03` preserved a paused project and its single base64 key. Importing a second App after the upgrade retained the project's original App ID and key. Both Apps signed valid assertions.

Two installations upgraded from `605920f` using `hermes plugins update galere`. With an existing project, the new checks recognized its App and kept the project paused. With only a single base64 key, Galère refused to replace it with an unrelated key until GitHub confirmed the original App ID. Both installations then accepted a second App and retained the first key.

On a clean Hermes 1.0.7 installation in Chromium, **Connect a project** stayed disabled with no saved keys. The operator imported the first key through [Prerequisites](SETUP.md#prerequisites). The initial checks issued no repository token. Verification and creation each obtained a separate scoped token. The project started paused and Codex received no model request.

In Chromium and Firefox, GitHub App setup rejected an invalid file and let the operator cancel a replacement. A second upload replaced the key after confirmation. The local HTTPS fixture then accepted the new signature. The [key tests](../tests/test_keys.py) and [prerequisite checks](../tests/test_prerequisites.py) cover file handling, the authenticated route's input checks, older base64 settings and refusal to interpret stored values as paths.

## Installed process checks

The source installation and the delivery test exercise different boundaries. The native installer, validator and Doctor ran on the ordinary plugin. The end-to-end delivery test uses a disposable clone that [routes Git and GitHub requests to local servers](../tests/native_external.py). All GitHub App keys, operator decisions and repository data in that test are synthetic. Hermes and Codex talk to local scripted model endpoints.

1. Install through `hermes plugins install`, enable the plugin, provision four managed profiles and create, edit and remove the native no-agent cron job. The interactive Project Manager used its Hermes role context and changed shared settings in Git. The Technician inspected health and escalated to the Repair Service, which prepared a separate local candidate.
2. Run the GitHub Manager's registered tool. The gateway's own cron dispatched the Developer with no browser open. The supervisor signed a short-lived GitHub App assertion and requested selected repository access. The fixture verified the assertion and scope.
3. Stop the gateway during a Codex turn. Restart and check the same process, thread, one occupied slot and exactly one Developer request. Stop again, let the turn finish offline, restart and collect the saved result once. The service test also checked the Worker's independent systemd scope.
4. Push a commit to a temporary bare Git repository. The real `gh` executable published a PR against the local HTTPS fixture. A Reviewer checked the exact revision in its own checkout. The Merger remained idle until the fixture operator approved the head. The test verified one merge, the target commit, source closure, card closure and card scratch directory cleanup.
5. Run the Architect schedule twice and the test project’s separate Reviewer job once. Check three different harness threads and the absence of leftover scheduled job directories. Only the second Architect run received the first run's project note.
6. In the Hermes browser renderer, take control of a blocked card, send a message through the same Codex thread, inspect its reply and release it explicitly. Exercise the eight pages, configuration, statistics, card controls, project wizard, limited App permissions, activation, pause, removal and narrow layouts. The installed Prerequisites table checked the tools and GitHub App. App setup opened a prefilled registration in a separate tab and preserved input. The test intercepted the GitHub page before it reached GitHub. Separate profile-switch checks exercised the shared board from managed profiles.
7. Disable cron, remove a project and verify removal of its profiles. Remove the plugin and reinstall it through Hermes. The shared profiles and installation database survived. An additional update exercise preserved an existing paused project and upgraded the run records from schema 1 to 2.

### Additional failure and maintenance checks

- The deterministic and adapter suites exercise operator holds, priority inheritance, cycles, stacks, coordinated repositories, signed mechanical adjustments, current approvals, stale replies, reopened issues, report revisions, separate bot identities and lost acknowledgements. They also cover repeated misses, cleanup failures, age and disk pruning, conflict handling and restoring project Git.
- Separate real-process checks parked and restarted a card while Codex was running. They checked process termination, slot release, directory cleanup, preservation of a parked thread and removal of restarted session associations.
- A local repair exercise added a failing synthetic test in a candidate checkout, applied a prompt fix, reran the test, recorded a proposal and installed the candidate through Hermes. Reinstalling the original source restored the original prompt while preserving the project, profile links and repair notebook. The operator chooses which version to install.

## Limits and checks for a real deployment

- **Live accounts.** The delivery tests used no production repository or paid model. They verify routing for supplied agent decisions. Model judgment, real account access, token policies, GitHub protections, CI and project commands need a first small delivery under the operator's own settings. Follow [the first delivery procedure](FIRST-ISSUE.md).
- **Host behavior.** Use the default in-process plugin mode. Hermes 1.0.5 omits the plugin CLI hook in optional host isolation. A direct browser reload can show chat until the contributed page loads. Open **Settings**, then **Galère** in the Hermes sidebar to return. See [host reproducers](HERMES.md#host-limits-and-reproducers).
- **Process lifetime.** The Linux tests cover gateway restarts. A machine reboot can lose a live process. Recovery then uses durable results or bounded retries with retained harness history when available. macOS and the stock launchd gateway still require a native run. Windows is outside this release.
- **Access and costs.** Workers have the Hermes account’s full file and network access. Commands run without approval prompts. An unexpected request for human input still interrupts the turn. Stats record the usage reported by the harness. Monetary totals remain unavailable when an adapter provides no price.
- **Distribution.** The catalog file is a submission draft. Publish the exact reviewed commit and documentation, choose distribution terms and complete the [catalog review process](CATALOG.md) before advertising a public catalog install.
