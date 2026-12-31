# Configure the team and pipelines

Open **Workflow** to edit [one Git file](CONFIGURATION.md#edit-and-save) and preview the instructions it supplies.

- **Team** defines named agents, their models and overall goals.
- **Operations** defines reusable Worker instructions and the choices each Worker can return. It also lists the inputs and outcomes of built-in checks and waits.
- **Pipelines** places operations in order and decides what happens after each outcome. The same operation can lead to different destinations in different pipelines.
- **Schedules** defines [recurring work](SCHEDULES.md#set-a-schedule).
- **Instructions** previews the draft or saved instructions for a simulated turn.
- **workflow.yaml** shows the editable workflow file. Use it to compare, copy or [merge an updated template](CONFIGURATION.md#merge-a-template-update).

Open **Cards** to follow a particular task. **Stats → Runs and skips** shows what actually ran.

## Follow the three supplied pipelines

| Pipeline | When it starts | Where to make a decision |
| --- | --- | --- |
| `develop` | An ordinary issue enters the project. | Review the proposed changes on GitHub. Approve the current PRs or ask for revisions. |
| `report` | A Worker finishes an investigation without a mergeable delivery and returns `report`. | Discuss the Architect’s proposal on the original issue. Approve the latest plan or explain what to change. |
| `umbrella` | An open issue has your intake label and `umbrella`. | Read the independent review of the **whole goal**. Close the umbrella as **completed**, approve in a comment or explain the gap. |

**Development** follows `develop → review → decision → merge → close`. The Developer returns `ready` with the proposed delivery. The Reviewer can `decline` it for rework or `accept` it for your decision. After your approval the [merge queue](CARDS.md#merge-queues) waits for prerequisites to close. Galère verifies what landed before closing the task. Documentation and measurement PRs follow the same path.

**Report** follows `propose → decision → apply → close`. A Developer can send the **same card** here by returning `report` with the signed comment link. The Architect reads the findings and explains the impact, alternatives and proposed plan changes. Questions, corrections and rejection repeat the discussion with the same Architect session. Approval lets the Architect record the decision in the affected plans, including an agreed decision to keep the current plan. The Architect decides when all agreed changes are in place. Galère verifies the signed comments the Architect links, rechecks your approval and closes only the investigation. See [decide what to do with a report](CARDS.md#decide-what-to-do-with-a-report).

**Umbrella** follows `tasks → assess → review → decision → close`. When every required subtask is closed or deleted, the Architect checks the original goal on the integrated project. An empty list triggers that check immediately. To return `more_work`, the Architect must publish a signed checklist with at least one outstanding task. If a decision prevents progress, the Architect returns `blocked` with a reason. To request independent review, the Architect publishes evidence and returns `ready`. The Reviewer checks every acceptance criterion, including requirements that span several child umbrellas. A gap sends the card back to the Architect. Your final decision applies to the reviewed goal and revisions. See [umbrella issues](CARDS.md#umbrella-issues).

**Editing an umbrella?** In **Workflow → Operations**, keep **Outstanding subtasks** on the choice that adds work and **Review requesting changes** on the choice that rejects completion. These settings follow a choice when you rename it or insert another step. A rejected review needs a fresh assessment and independent review before the operator can approve closure.

See [configuration updates](CONFIGURATION.md#upgrading) before updating an existing project.

The separate [project-wide Architect job](SCHEDULES.md#scheduler-and-schedules) coordinates priorities, dependencies and integration checks. Turning that job off leaves individual umbrella cards running.

## Edit a Worker step

In **Workflow → Operations**, search for an operation name or a Worker. In the diagram, **Open operation** takes you to the same place. Under **Edits affect**, each link leads to a pipeline and the position where it uses this operation.

1. Choose **New operation**, **Clone** on a similar operation, or select an existing one. Give a new operation a name such as `measure`. A clone starts unused. Existing routes keep their original operation until you explicitly replace it.
2. Select a **Worker** from [Team](#choose-a-model-and-instructions). In **Operation prompt**, describe the task, scope and output. Place `{{choices}}` exactly once where the possible replies should appear. Write `\{{choices}}` to show a literal example. Galère inserts the choice instructions as plain text.
3. For each choice, explain **when to select it** and **what to publish**. Choose **GitHub publication** if the result needs one. For example, **Proposal** requires `links.proposal` automatically. Leave the selector at **None** for a result that needs no verified publication. In **Required fields**, enter any additional fields such as `reason, links.benchmark`. The supplied `blocked` choice requires a reason.
4. Choose **Preview prompt**. Check that the Worker can tell which result to return and what links it must supply. Rewiring a destination leaves the reply format unchanged. At dispatch, Galère also supplies shared instructions, project notes, links, approval evidence where applicable and the JSON reply format.
5. Follow each **Choose a destination** link to connect new choices. For a new operation, switch to **Pipelines** and place it in the diagram. Choose **Save changes** when the routes are complete.

[![Developer operation with its prompt, choices and link to the affected pipeline](images/step.png)](images/step.png)

**Edits affect every use listed above the prompt.** Renaming a choice preserves its destinations. Removing it removes that route from every use. Adding one leaves its destinations empty. Galère checks all affected pipelines before saving. For example, if `review` runs in two pipelines, both need a route for a new `inconclusive` reply. Each can choose a different destination.

Use **Clone** when you want to change just one use. Replace the operation at that position with the copy. **Delete** becomes available when the last use is removed from your draft. You can save the removal and deletion together. Cards that have [started](#change-a-running-pipeline) retain the original instructions.

## Results and destinations

In **Workflow → Pipelines**, select a pipeline name. Start at its **Entry step**. Each row shows the position, the outcomes, their current destinations and any required fields. A bent arrow goes to an earlier position or repeats this one. **Open** follows a transfer to another pipeline. A transfer keeps the same card, source, dependencies, priority, history and sessions.

[![The develop pipeline sends ready to review and report to the report pipeline](images/pipeline.png)](images/pipeline.png)

| To do this | In the diagram |
| --- | --- |
| Change a destination | Choose a position, another compatible pipeline or **Wait for resolution** beside a Worker choice. Select a choice to read its instructions. |
| Add one step to a branch | Choose **+ Step** on that branch. Select an operation and choose which outcome continues to the old destination. Choose **Insert step** and fill any missing destinations. Use **+ First step** to insert at the start. |
| Replace a step | Select its title, choose a different operation and inspect the affected outcomes. **Replace step** keeps matching destinations. Set the destinations for new choices. |
| Reuse a step twice | Give each use a different **Position name**. The instructions are shared. Destinations, stacking and prerequisite rules belong to each position. |
| Remove a position | Select the title and **Remove step**. Redirect the incoming routes and choose **Remove from pipeline**. The definition stays available in Operations. |
| Create a different pipeline | **Copy** duplicates the selected diagram. **New pipeline** starts from the default. Change its name, edit the routes and connect it with a handoff or select it as the [default](#route-issues-by-label). |

Use **Undo** and **Redo** across all Workflow tabs. Outside text fields, use Ctrl or ⌘ with Z to undo and Shift+Z to redo. Escape closes an inline editor and keeps draft changes. **Save changes** validates the whole draft and commits one revision to project Git. **Discard** drops the unsaved changes. Galère can keep an independent pipeline edit across a refresh that only changed a schedule, model or shared role prompt. If you see a revision warning, copy text you want to keep, choose **Reload** and review the saved version before reapplying your edits.

### Step types

| Type | How it advances |
| --- | --- |
| Worker step | The Worker returns a choice. The diagram determines the next action. `blocked` normally waits for a decision, then retries the same position. A finished investigation can return `report`. |
| Operator decision | The GitHub Manager checks for your decision on a specific delivery, proposal or objective. The card waits without occupying a Worker slot. |
| Wait for subtasks | Galère checks whether every required task has closed or been deleted. An empty list passes immediately. |
| Merge approved deliveries | The queue checks all PRs together. `ready` goes to closure, `decline` to development, `stale` to the decision and `blocked` waits for resolution in the supplied pipeline. |
| Close the source and card | Galère confirms that approval is still current, checks the relevant links, revisions and dependencies. |

Open **Inputs & outcomes** to inspect a built-in step. Its inputs, identity, behavior and outcomes are fixed. Configure its destinations in the diagram. A pending check waits for a change. Successful closure finishes the card.

**Example** — An Architect posts a proposal on the original issue and returns `ready` with the new comment URL in `links.proposal`. Galère checks that the right App and Worker signed a new comment on that issue. It then follows the `ready` route to **Proposal decision**. The operator judges the recommendation and can ask the Architect to revise it in the issue discussion.

A missing required field, wrong author or broken publication link goes back to the same Worker for correction. A temporary outage during verification keeps the reply for another check. Galère rechecks the relevant consent before applying a plan or integrating a delivery.

Galère rejects missing destinations, unreachable positions, incompatible inputs, unknown references and cycles of immediate operations. It checks paths to protected actions and requires different Workers for independent reviews. Two Workers may share an App. See the [operation contracts](CONTRACTS.md#built-in-operations).

## Choose a model and instructions

Open **Workflow → Team** and choose **Edit** beside a project agent. Choose **Apply to draft** and **Save changes**. Staff and scheduled work use the new settings on their next run. Card work uses the settings saved when the card starts. For the shared Technician and Repair Service, use **Settings → Services → Installation Staff**.

- **Role** selects scheduled duties and the default goal. **Role prompt** describes what the Worker should achieve across assignments. Choose **Use default role prompt** to follow the [project’s default for the role](CONFIGURATION.md#conditional-prompts).
- **Harness** selects how a Worker runs. Choose [Codex](SETUP.md#how-codex-runs), [GitHub Copilot](SETUP.md#how-copilot-runs) or [Ollama](SETUP.md#how-ollama-runs) independently for each Worker.
- **Model** accepts a model ID available to that account. Leave it empty for the default. Choose a supported **Reasoning** effort. Higher effort may increase cost and run time.
- For a Staff member, **Prompt override** adds to the profile’s base instructions. For a Worker, **Operations → Operation prompt** defines what to do on that step. Keep task requirements in the issue. Galère generates the [result format](CONTRACTS.md#worker-protocol).
- A Worker can use its own [GitHub App](SETUP.md#several-repositories-or-apps). A repository’s assignment for that agent takes precedence.

**Check a Staff model.** **Galère turns** shows the provider, model and requested reasoning for the next turn with these settings. A draft takes effect only after saving. **Hermes chat** appears separately when the managed profile differs. For example, the GitHub Manager below uses a different provider from the main profile. Galère requests `high` reasoning even though direct chat uses `low`.

[![GitHub Manager with separate Hermes chat and main profile settings, provider and model selectors, reasoning and the profile setup command.](images/staff-models.png)](images/staff-models.png)

Choose **Keep** or leave a manual field blank to use that profile’s current value. New profiles start with the main provider and model unless overridden. Later changes to the main profile do not replace a Staff member’s own choices. **Copy main provider and model** fills both overrides once. Saving explicit choices also updates the managed profile for new chats. After switching providers, check the model and [set up access](SETUP.md#give-staff-access-to-models) for that profile.

**Reasoning for Staff.** Hermes chat uses the selected model’s override before the profile-wide effort. Galère passes the saved Staff level on every turn. Choose `none` to disable reasoning in both. Saving updates the selected model’s override if one applies. Otherwise it updates the profile-wide effort. Galère always saves `persistent` for the selected model only.

The editor offers `persistent` when the installed Hermes version supports it for the selected provider, model and endpoint. When you switch providers, Galère checks which endpoint and API mode Hermes will keep. If you need to change them, run the displayed `hermes -p NAME model` command on the gateway, then choose **Refresh profiles** before saving. The check is local. Your account can have further limits.

[![GitHub Manager switching to a Codex route with persistent reasoning while the current Hermes chat has reasoning disabled.](images/staff-persistent.png)](images/staff-persistent.png)

If a value is unknown, check the profile on the gateway and select **Refresh profiles**. With `auto` routing, Hermes chooses the provider at run time. A provider can limit reasoning or route a request to a different model. Check the run details for the model Hermes reported.

**Check a Codex model.** Edit the Worker and choose **Load Codex models**. Galère asks the gateway’s Codex CLI for its visible models without sending a prompt. Select a model and a supported reasoning level, then choose **Apply to draft → Save changes**. If a custom provider’s default is missing from the list, leave **Model** blank to use it. Galère can’t check the reasoning levels of an unlisted default.

**Use Copilot for review.** Sign in on the [gateway](TEAM.md#gateway) with `copilot login`. In **Workflow → Team**, edit **Reviewer**. Choose **Copilot** under **Harness**, then **Load Copilot models**. Choose a model and a supported reasoning level. Use **Apply to draft → Save changes**. Leave **Developer** on Codex. The next card to start can run both tools in sequence without changing the pipeline.

**Use Ollama for a routine.** Choose **Add Worker**, name it `Librarian` and keep **Role → Custom**. Set **Harness → Ollama**, choose **Load Ollama models** and select an installed tag. Leave **Allow shell commands** off. Write a narrow goal such as “Summarize the five most recent commits in three bullets. Include commit hashes for reference.” Choose **Apply to draft → Save changes**. Assign this Worker to a [routine](SCHEDULES.md#set-a-schedule) when the project needs it. Reasoning effort is managed by the local model.

[![The Add Worker form with Ollama, the local Qwen model and shell access turned off.](images/ollama-worker.png)](images/ollama-worker.png)

**Reuse or refresh a list.** After you load models, Galère saves the list, default model and reasoning levels on the gateway for all Workers and projects using that harness. The next time you open a Worker or switch harnesses, **Saved list** identifies the stored choices. Choose **Check models again** at any time, especially after changing accounts, providers, defaults or locally installed tags. A failed refresh leaves the last list available for the same harness version.

For Ollama, Galère checks the local service version through curl. The optional offline CPU runner uses the installed client version. If Galère detects a different harness version or can’t verify the version, it clears that harness’s list. Load the models again or enter a model ID manually. The other lists stay available.

**Enter a model manually.** A saved list marks missing model IDs and reasoning levels as **(not listed)**. You can still edit the Worker’s prompt and keep those settings. Choose **Enter model ID** to type an ID or a local Ollama tag, even after a failed refresh. **Choose from list** returns to the picker. Switching between the two keeps your model and reasoning level.

A running project checks new harness, model and reasoning settings before saving. On a paused project, you can configure a tool first and sign in before starting.

[![Reviewer using the saved Copilot list with options to check models again or enter a model ID.](images/copilot-models.png)](images/copilot-models.png)

Switching tools clears the model field so a model ID from one account won’t carry over to another. For an empty Copilot model, Galère uses the CLI’s saved selection if available. Otherwise it chooses the first available model, preferring a specific model over a router. Set an explicit model if you want to keep it fixed. If a model manages its own reasoning, the run signature shows `none` and Galère omits the effort option.

If a Worker cannot use a model, open the run log to check which model was selected. If the ID is wrong, correct it in **Team** or clear it for the default. Started cards keep the previous model selection. [Restart the card](CARDS.md#retry-park-restart-or-delete) to use the corrected workflow, or ask the Technician to repair a stalled card. **Retry step** uses the saved model again and is appropriate when you restored access to that model.

Use **Projects → project name → Settings → General → Project instructions** for shared guidance, such as a test command or coding convention. Use **Scheduled prompt** for one recurring job. Keep credentials and private keys out of all prompts.

For help choosing settings, open **Workflow → Team → Project Manager → Chat**. Ask for a proposal such as “Review recent retries and suggest changes to the Reviewer instructions. Leave settings unchanged.” Check the resulting configuration after requesting an edit.

## Add a testing step

Suppose only changes to a hot path need a benchmark before review. Give the Developer a way to request one. The benchmark can run alongside other work, so choose a repeatable test that tolerates concurrent jobs.

1. In **Workflow → Team**, add a Worker named `Tester` with the **Custom** role. Give it your benchmark command and instructions for publishing results. Choose **Apply to draft**.
2. In **Workflow → Operations**, choose **New operation**. Name it `measure`, choose `Tester` and enter “Measure the proposed revision. {{choices}}” in **Operation prompt**. Set **Prompt for ready** to “Publish results tied to the exact revision.” Keep `blocked` for a machine or data problem.
3. Select `develop` in **Operations**. Check **Edits affect** and choose **Add choice**. Name it `needs_benchmark`. Set its prompt to “The change touches a hot path. Publish the proposed delivery and explain why it needs a benchmark before review.” Set **GitHub publication** to **Pull requests** and **Required fields** to `reason`. The publication adds `links.delivery` on GitHub tasks.
4. Under **Choose a destination**, select **develop / develop**. This opens the new route in **Pipelines**. If the operation has other uses, connect those destinations too.
5. Beside `needs_benchmark`, choose `review` as the destination, then **+ Step**. Choose `measure` with `ready` continuing to `review` and select **Insert step**. The `blocked` choice already waits for resolution. Check that the ordinary `ready` path still goes to `review`.
6. [Test a reply](#test-a-reply) on `develop` and choose **Save changes**. The [offline scenario](scenarios/conditional-testing.yaml) demonstrates this route across a gateway restart.

To remove the benchmark path, remove the `needs_benchmark` choice, remove the `measure` position and save. Delete unused operations in **Operations** if you no longer need them.

### Request a quiet host

Use this when temporary CPU contention is the only obstacle. The Worker saves partial evidence, returns its links and describes how to continue. A normal `blocked` reply with just a reason waits for resolution. Adding `quiet_host` asks the scheduler to [resume the same step automatically](CARDS.md#wait-for-a-quiet-host). Try this sample in **Test reply** at `develop`.

```json
{
  "request": "preview",
  "status": "blocked",
  "reason": "Eight pairs qualified. Resume at the fifth block and recheck load throughout.",
  "links": {"task": "work:example", "delivery": "work:partial-results"},
  "quiet_host": {
    "max_busy_cpus": 1,
    "per_cpu": {"ids": [1, 5], "max_percent": 10}
  }
}
```

The example allows at most one busy logical CPU across the host, equivalent to 12.5% overall on eight threads. CPUs 1 and 5 must each be at most 10% busy. Use the actual workload’s limits. Omit `per_cpu` for a host-wide check alone. On Linux, Galère matches logical CPU IDs across both counter readings and waits if the set changes. When the platform cannot identify individual CPUs, only host-wide checks can pass. The sample only determines when to schedule work. Keep the original benchmark and acceptance rules.

This option is available on Worker choices that require only `reason`, have no publication check and lead to **Wait for resolution**. Keep operator questions and missing prerequisites separate. Scheduled jobs and merge queues have their own rules.

## Review a complete prompt

Choose **Workflow → Instructions** to inspect a draft or the saved workflow. Select a Worker position for its actual reply choices and conditional instructions. For an already-started card, open **Pipeline → Review captured instructions**. [Review instructions before a run](CONFIGURATION.md#review-instructions-before-a-run) covers Staff turns, Ollama tools and how to find each prompt source.

## Test a reply

Choose **Test reply** beside a Worker in the diagram, then choose a **Sample choice**. Inspect the example and choose **Check reply**. For the testing step above, use this reply at `develop`.

```json
{
  "request": "preview",
  "status": "needs_benchmark",
  "links": {
    "task": "work:example",
    "delivery": "work:change-12"
  },
  "reason": "The parser now allocates a buffer on each call."
}
```

Expect `measure`. Remove `reason` and try again. The error should point to `/reason`. Restore it and change the status to `ready` to see `review`. Keep the sample task link and request ID intact.

[![A sample needs_benchmark reply in the pipeline editor routes the card to measure](images/test-reply.png)](images/test-reply.png)

The preview checks the draft and the JSON Schema. It runs locally without starting a Worker, creating a card or contacting GitHub. A live run separately verifies publications, target revisions and operator decisions. Expand **JSON Schema for this step** for the exact contract. See **Stats → Replies** for validation errors from real runs.

## Stop repeated work

In **Workflow → Pipelines → Defaults & limits**, set **Maximum visits to the same Worker step** (1–100, default 3). If development and review keep sending the card back to one another, Galère pauses it before a fourth development turn and alerts the Technician. Each position has its own count. Changing pipelines or restarting the gateway keeps the counts. A new operator decision or a wait for unfinished subtasks starts a fresh count. Repeated reads of one approval and pauses on a prerequisite keep the count. When a target change sends an umbrella back for assessment, its previous visits still count. Reply corrections have their own [retry limit](CONFIGURATION.md#installation-settings).

Open the stalled card. Compare the route in **Stats → Runs and skips** with the last replies. **Retry step** starts a fresh count on the captured workflow. If you fixed the workflow itself, use [Restart card](CARDS.md#retry-park-restart-or-delete) to capture the corrected version.

## Route issues by label

In **Workflow → Pipelines → Defaults & limits**, select the default task pipeline and the umbrella pipeline. Choose **Save changes**.

Apply the [intake label](CARDS.md#intake-label) to an open issue. Add `umbrella` for an objective. Other labels have no effect on pipeline selection. Changing the labels after intake leaves the existing card in its pipeline.

## Change a running pipeline

**A waiting card follows your edits until its first Worker starts.** Open a card and expand **Preview** to see what would run now. You can still change its route, prompts and models while it waits for a slot, machine resources, a prerequisite or an umbrella’s subtasks. A parked card that has never run stays in this group.

- **Automatic selection** follows the latest project default for the card’s type until work begins.
- **Choosing a pipeline by name** keeps that choice and takes the newest definition when work begins. Reassign waiting cards that explicitly name a pipeline before removing it, or rename it in the diagram. Remove incoming transfers before deletion.

**The first reservation captures the workflow.** This saved copy is the card’s **snapshot**. For a custom pipeline that starts with your decision, accepting that decision also fixes the workflow. A failed reservation leaves the card waiting.

| Stays with this execution | Checked again for each turn |
| --- | --- |
| Entry pipeline and all reachable transfers, operations, choice prompts, required fields, destinations and visit limit | Task links, new feedback, approval evidence, prerequisites, project slots and machine limits |
| Worker names, roles, harnesses, selected models, reasoning effort and role prompts, plus common and project instructions | Worker memory, current repository and App assignments, account access and short-lived credentials |

An empty model selection continues to mean the harness default. Specify a model ID to keep that choice explicit. After a Worker rename, existing cards can still use the old name and memory. That name uses the repository’s default App if its override was removed.

**Example.** A Developer is working on A while B waits. You change the Reviewer’s instructions and rename `accept` to `approved`. A’s Reviewer still receives the old instructions and returns `accept`, even if review begins tomorrow. B uses the new instructions and returns `approved`. [Replay a change during development](scenarios/workflow-at-dispatch.yaml) to see how this works with one slot and a gateway restart.

Expand **Current route → Instructions** to inspect the saved role, model, operation and choices. **Open project pipeline** opens the latest editable version if available. A retry, handoff, gateway restart or operator conversation keeps the saved workflow. To start over, preserve unpublished work and choose [Restart card](CARDS.md#retry-park-restart-or-delete). Keep the pipeline entry or choose another **Starting step** in the latest saved pipeline. Restart clears sessions and approval and returns the card to the queue. The next reservation captures the workflow then in force.

## Worker memory

Open **Workflow → Team → Memory** for a Worker. Review its notes, correct outdated advice and choose **Save to Git**. Keep reusable notes about the project, such as a test that needs a local service.

Each named Worker in each project has a separate `memory/<Worker>.md` file. A Worker can add notes with its result. Only the last 12,000 characters enter work prompts. The file can hold up to 256 KB. Notes enter the project’s Git history and [optional backup](SETUP.md#7-back-up-or-restore-configuration). Editing the current file does not erase older commits.

[Staff](TEAM.md#staff) use Hermes profile memory. A Worker’s notes are separate from its [per-card conversation](CARDS.md#sessions-and-card-scratch-directories).
