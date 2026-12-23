# Galère usability review and test plan

The first question at each decision is “What am I trying to do?” The operator should be able to predict what a control will do, what information to supply and where to get it. After using it they should know what changed, who can see it, where to go next and how to recover.

## Method and acceptance criteria

Review the complete path, including the handoff between the terminal, the Hermes profile, GitHub and the WebApp. Start from the shipped revision `1566af3` and replay the same tasks after changes. Treat unexpected external work, lost input, credential exposure and inability to complete setup as blockers. Treat a misleading state, wrong destination or inaccessible operation as a major failure. Record copy and layout friction separately.

- Apply [Nielsen's usability heuristics](https://www.nngroup.com/articles/ten-usability-heuristics/) to status visibility, familiar vocabulary, error prevention and user control. Prioritize a correct next action over a tour of the product.
- Use [GOV.UK question pages](https://design-system.service.gov.uk/patterns/question-pages/) to group related decisions. Keep required facts visible. Reserve [disclosures](https://design-system.service.gov.uk/components/details/) for exceptions, examples and infrequent choices. Keep the next step on screen when moving to another service.
- Follow W3C WAI guidance on [form instructions](https://www.w3.org/WAI/tutorials/forms/instructions/), [error recovery](https://www.w3.org/WAI/tutorials/forms/notifications/) and [modal focus](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/). Check labels, descriptions, focus return, keyboard operation and meaningful status text. Review [WCAG 2.2](https://www.w3.org/TR/WCAG22/) contrast, focus visibility, target size and reflow at 320 CSS pixels. A data table or timeline may scroll inside its own labeled region.
- Apply the [Command Line Interface Guidelines](https://clig.dev/) to discoverability, examples, prompts, cancellation, exit codes and safe failure. Keep the [Hermes plugin contract](https://hermesagent.com/docs/developer-guide/plugins) and [WebApp SDK](https://hermesagent.com/docs/developer-guide/desktop-plugin-sdk) intact.
- Use disposable profiles, a simulated GitHub installation, temporary RSA keys and local scripted model replies. Block unexpected network access from browser tests. Inspect rendered controls, outgoing actions, stored state and logs. No real repository write, sign-in or model spend is needed.

## Task matrix

Test from a new install, a returning operator, a managed profile and an installation with multiple projects. In every task try a wrong value, go back, cancel and retry where applicable. Check that the selected project is still the target after a refresh.

| Task and entry point | Risk found in the initial walk-through | Observable pass condition |
|---|---|---|
| Install and open Galère | Generic settings invite a secret before the App exists. A sidebar entry can be missing. | Installation finishes without asking for GitHub keys. The setup guide explains which profile to use, how to enable Desktop and where to check prerequisites. |
| Update or reinstall on a running gateway | A successful install can leave the WebApp showing ten dashes and an unknown command. An automatic reload can lose a draft. | The table displays a result for each prerequisite. When the plugin cannot verify a matching build, it gives a recovery step, preserves draft text for copying and blocks writes. The operator can [check the installation](SETUP.md#verify-an-update) from a terminal. |
| Understand a term without leaving setup | Staff, Workers and the gateway sound like three accounts to create. | Omit role names until the operator configures a team. Open contextual [documentation](README.md) in another tab, then continue with the same draft. No form values travel in the link. |
| Copy interface text for a support request | Dragging can activate a button or link. Leaving a form to change preferences can lose the draft. | Enable selection from the command palette with the form open, copy the exact text and continue editing. Dragging over a label leaves its control unchanged. |
| Meet the prerequisites | A tool can be installed but unusable. An imported key can belong to a suspended or limited App. | Distinguish presence from configuration. Show the next action. Refuse connection when required checks fail and allow one working App among several. Cover either CLI alone and both together. A user can keep personal permission settings unchanged. Explain command access before starting automation. Test missing and revoked permissions at submission. |
| Connect a repository or restore | The same long form asks for unfamiliar identifiers. The guide hides inputs. | Each decision has a reason and an example. Back preserves earlier answers. An invalid repository cannot be submitted. Restores identify what stays on the old machine. |
| Register a personal or organization App | Create App opens a blank third-party form with no return path. | The operator can explain the separate identity and permissions before leaving. The link preselects only the advertised permissions. A person with an App can skip registration. |
| Install the App, import and verify | Several IDs look alike. A saved key can be mistaken for verified access. | The operator can locate or discover IDs, reject a wrong file, cancel rotation, verify the grant and correct a bad target without restarting. No private value, filename or local path reaches project Git or model traffic. |
| Start, pause and recover | Scheduler enablement can resume a paused project. A disabled job can appear active. | Show affected projects, permissions and costs before launch. Distinguish machine scheduling, project pause, an unavailable gateway and a skipped turn. Keep a paused project paused when enabling the scheduler alone. |
| Check repository access | A green App badge can hide a missing label. | Each assigned App shows a checklist. Disable creation on missing or unknown labels. Follow the label link, correct it and recheck with the same draft. Repeat with access revoked after a good check. |
| Start automation | A slow profile setup can look frozen. | Hold one response. Confirm the current step, earlier successes and remaining steps. Read the log without leaving the dialog. Recover from a failed check and verify completed startup. |
| Follow a labeled issue to approval | Empty boards give no intake path. All metrics navigate to an unfiltered board. | The operator can find eligible issues and the next scan, select the relevant cards, follow the source to approve and distinguish external and local decisions. |
| Edit a card and dependency | Duplicate link names can silently drop data. Priority, snapshots and waiting are unexplained. | Prevent silent overwrite and loops. Show who can unblock work, when changed settings apply and what is retained by park, restart and delete. |
| Inspect or join a Worker | Opening a session, taking control and returning have different effects. | Trace the same thread, identify queued messages, wait or discard, explicitly release. A viewing action never takes control. |
| Manage the team | Similar controls hide the difference between Staff, Workers and installation-wide edits. | Find the correct role, chat or memory. Explain the scope and persistence of a change before saving. |
| Define a pipeline and route | Rule order and duplicate labels are easy to miss. | Use named Workers and a Merger, see the approval gate, predict the first matching rule and reject duplicate routes. |
| Edit a workflow in two representations | Changing tabs may discard an edit or appear to have already changed running work. | Edit a role and an operation, inspect YAML, introduce and locate a duplicate, correct it, undo across tabs and compare the saved file byte for byte. |
| Reuse a workflow | A template can include unfamiliar instructions or an invalid field. | Before creation, load a local file or paste its text. Correct the error, revalidate and check that only the workflow travels to the new paused project. |
| Merge updated defaults | It can be unclear which side belongs to the project or whether an agent can save for you. | Force a real conflict. Verify labels, markers, keyboard navigation, disabled save and both manual choices. Request a proposal and check that Git changes only on explicit save. |
| Investigate a skip | Repeated events for one job can obscure the cause. | Open History on a job. Compare the rows for one execution, a busy skip and a disk skip. Open the appropriate diagnostic record. |
| Schedule an agent | UTC expressions, local run times and inactive jobs are ambiguous. | Preview a valid time, correct invalid syntax, understand a disabled Run now control and identify a skipped occurrence. |
| Choose a tool per Worker | Switching one Worker could change a colleague’s settings or send a model ID to the wrong service. | Choose Copilot for Reviewer and keep Codex for Developer. Check the Copilot model list, a failed login and reasoning choices. Save and reopen the workflow. Compare the selected tools with the YAML. |
| Resume a specific Worker in Codex or Copilot | Picking the wrong session or forgetting a hold can disrupt work. | On a card with two Workers, copy the right command with clipboard access allowed and denied. Confirm that only running it takes control, and that exiting the CLI leaves the card held until explicit return. |
| Answer a Staff question | A dismissed notification can leave Staff waiting for an answer. | Find the topic in Overview, follow the linked card, invite the Technician, trace a mention to the run and find the final reply after closure. |
| Diagnose Runs and Stats | Hover-only chart readings, markers and unexplained totals hinder diagnosis. | Trace an event to a session, identify refusal or skip reasons, inspect usage and time range by keyboard and recover from empty filters. |
| Set up backup, edit settings and repair | Raw edits and polling can silently erase drafts. Local, remote and shared changes look alike. | Safely switch between forms and YAML, retain stale edits, separate project and shared controls, identify sync direction and review local repair proposals. Explain removal before confirmation. |
| Use CLI, scoped API, Staff help and documentation | Generic errors and terse option names provide little recovery guidance. | Help works without secrets. Invalid input gets a field or action and a correction. Role boundaries hold. Examples and on-screen terms agree in all three introductions. |

## Configuration and history on 20 December 2026

The [configuration walkthrough](../tests/document_browser.py) switches between forms and YAML, including after a rename. It verifies that the editor never applies a change just because the operator switched tabs. A persistent Hermes notification covered a save action in an installed test. The save bar now sits on the left. A simulated notification checks that the editing actions stay reachable at desktop width.

The [activity walkthrough](../tests/usability.py) follows a scheduled job to a successful run and two skipped starts. The operator can compare a skip with its event, switch to Stats and return to the same filtered list. At 320 pixels the rows stack to keep outcomes and links visible without scrolling sideways.

## Repository setup on 19 December 2026

The [connection test](../tests/usability.py) checks for an unavailable repository, a wrong branch and a missing label. It follows the label link, retries with the same draft and simulates a permission change after the earlier result. An early build refused creation correctly but collapsed the failed checklist in Chromium. The test now checks the visibility of the error in the table after submission.

The startup walk holds a response while the Technician profile is being prepared. It opens the diagnostic log, returns to the running checklist with Escape, finishes startup and verifies that the retry log excludes previous failures. **Show all operations** still exposes the earlier attempts.

## Update regression on 19 December 2026

A returning operator installed the new WebApp while Hermes still had an earlier HTTP API loaded. A new browser showed the same failure. The [live upgrade test](TESTING.md#live-installs-and-upgrades) reproduces the failure with the earlier releases, then installs the candidate on the same gateway. The test checks the actual results, the enabled **Set up GitHub App** button and the disabled project actions while a key is missing.

The [operator walk](../tests/usability.py) includes an unavailable gateway update, incomplete installation, stale browser, incomplete check results and an update with a draft open. It checks recovery on a narrow screen, keyboard access and copying the draft. The same project tasks run separately with an older dashboard and a working gateway connection. These are automated observations. Comprehension still needs a human walkthrough.

## Results on 18 December 2026

### What went wrong

In a scripted walk of `1566af3` at 1280 × 860, the welcome page, form and eight project pages passed the selected automated accessibility rules. That walk still exposed serious problems. Opening the registration link left the operator at a blank GitHub form. An incomplete submission returned a validation pattern. Leaving Settings with a new project name, or editing the same name as JSON and returning to the form, restored the old value without asking. **Enable** in scheduler settings opened a project activation dialog. At 320 × 700 the Stats scroll region also failed the keyboard access check.

The highest priority was preventing unintended work and silent loss. The second priority was giving the operator enough information to make the next decision, including when leaving Galère for a different product.

| Where | Change and evidence |
|---|---|
| Terminal → WebApp | The optional secret prompt now points to file import before asking for a value. In an 80-column terminal the original revised label clipped the result of skipping the field. Shortening it made **unchanged** visible. [Terminal test](../tests/terminal.py) checks installation, skipping, help, correction, cancellation, masking and key retention. |
| WebApp → documentation | The starting page used to introduce team roles before the operator needed them. [Prerequisites](SETUP.md#prerequisites) now shows the tools and App checks, with focused help for each problem. Team settings explain [who does what](TEAM.md). A [browser test](../tests/native_browser.py) follows help with a draft open and verifies the exact public URL. |
| WebApp → GitHub → WebApp | Check the [bot and its permissions](images/prerequisites.png) before opening the [repository form](SETUP.md#enter-repository-details). Show the bot's purpose and the reason for each permission beside the [prefilled link](images/setup.png). Leave the step open while GitHub is in a new tab. Given the numeric App ID and key, Galère can discover the slug and installation. Manual entry still verifies the selected repository. The form preserves repository details when a permission changes during review. The [Hermes browser check](../tests/native_browser.py) followed the link to an intercepted destination and checked the retained answers on return. |
| Errors and activation | Return short corrections keyed to inputs. Preserve drafts and focus the first invalid field once it is editable. Separate key storage, access verification, creation and activation. Starting the machine scheduler alone left a paused test project paused. Limited permissions and disabled automatic GitHub checks were visible before the decision to start. |
| Operating a project | Metrics open filtered lists. Source approval, local attention and taking control of a session have separate actions. Follow an intake label, answer a blocked Worker, return the session, park or start over. Team, routing and schedule controls identify their scope, dependencies and next possible run. [Browser tasks](../tests/usability.py) inspect state after actions including rejected edits, a stale draft, failed activation, sync and restore. |
| Settings and API | Keep a common project draft for fields and JSON. Call out shared changes, remote writes and recovery limits. A string such as `"false"` could previously act like an affirmative choice. [Contract tests](../tests/test_guidance.py) exercise invalid values, [documented examples](API.md), scoped help, GitHub errors and retry paths. |
| Save confirmation | Opening another editor immediately after saving showed the old confirmation inside a new draft. Success messages now clear on the next action or edit. The walk checks this on Worker memory and a new schedule. |
| Slow and offline gateways | Holding an overview response for five seconds produced two simultaneous reads and made the first response unusable. Polling now waits for completion. The test sees one read, a stale-data notice and recovery after the delayed response. A disconnected gateway offers a retry. |
| Responsive navigation | Firefox at 840 pixels clipped Settings and a long project name forced the header onto three lines. The project selector now truncates a long name and the tabs rearrange earlier. The layout walk checks 92 navigation widths in both browsers. |
| Layout and keyboard | During the revision, a crowded timeline produced nine undersized targets. A lane now opens a list of its runs and the same events can be read as text. Another test caught focus leaving the App slug after typing one character following a failed check. [Layout tests](../tests/layout.py) enter the full correction and tab through short dialogs, checking where focus appears. |

### What passed and what remains unknown

- [Reproduction commands](TESTING.md#operator-tasks-and-accessibility) cover **95** task checkpoints and **36** additional layout checks in each of Chromium and Firefox, plus **5** [gallery views](CATALOG.md#webapp-gallery) in Chromium. The selected axe-core WCAG A/AA rules reported no violations on these views. The checks found no unexpected overflow in the tested containers or uncaught browser errors. They exercise light and dark modes, widths down to 320 CSS pixels, long identifiers and setup as short as 320 pixels high.
- The [installed plugin run](VERIFICATION.md) uses real Hermes, Git, `gh`, Codex and Copilot with temporary homes, local GitHub and model fixtures. It covers the operator approval gate, gateway recovery and a complete delivery. No test registered a live GitHub App, published work to a user repository or verified account-specific policies. The checklist remains available if GitHub ignores a field.
- Draft protection covers navigation within Galère. Save before switching Hermes profiles or leaving the plugin through the host sidebar. Browser unload prompts depend on the host. A stored key is an immediate, separate action and survives cancellation of the project draft.
- These results describe observed actions, data and rendering. They establish neither accessibility conformance nor how quickly a new operator can complete a task. No user participants were recruited. The script below is for a subsequent study with people, including assistive technology users.

## Moderated follow-up

Use [moderated usability testing](https://www.gov.uk/service-manual/user-research/using-moderated-usability-testing) with both a first-time GitHub App owner and a maintainer who already has one. Give the goal in their own terms. Avoid naming the controls. Use the same synthetic repositories and sample issue for each person. Ask them to think aloud, predict effects before risky actions and show how they would reverse an error.

1. “Make it possible to review work on this repository from your own account. Leave it ready for tomorrow without starting any work.”
2. “Start just this project. Find out why a change hasn't reached review. Show where you would approve it.”
3. “Ask the person who authored the change for an explanation. Resume the process when you have an answer.”
4. “Give expensive tests a separate path. Make one run on a weekday and show how you know when it will start.”
5. “Free space without losing the task. Recover your settings on a second machine and keep it paused.”

Record completion without hints, first incorrect action, time to recover, assistance, unexpected effects and each participant's account of what will happen next. Stop before a live destructive operation. Fix any unintended activation, exposure, loss or unrecoverable failure first. Repeat misunderstood tasks after each change. Automated checks and an expert walk-through cannot measure human comprehension.
