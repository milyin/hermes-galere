# Configure the team and pipelines

Open **Pipelines** to trace the possible paths for one card. Open **Cards** and choose a card to see the path it actually took. A pipeline has one **entry step**. Each step does one job, then follows the route for the result it received. Changing a destination changes the next step.

## Follow the three supplied pipelines

| Pipeline | When it starts | Where to make a decision |
| --- | --- | --- |
| `standard` | An ordinary issue enters the project. | Review the proposed changes on GitHub. Approve the current PRs or ask for revisions. |
| `Report` | A Worker finishes an investigation without a mergeable delivery and returns `report`. | Discuss the Architect’s proposal on the original issue. Approve the latest plan or explain what to change. |
| `umbrella` | An open issue has your intake label and `umbrella`. | Read the independent review of the **whole goal**, then explicitly agree to closure or explain the gap on the umbrella issue. |

**Standard delivery.** The Developer returns `ready` with the proposed delivery. The Reviewer can `decline` it for rework or `accept` it for your decision. After your approval, Galère checks prerequisites, assigns the Merger, verifies the result and closes the task. The Merger can return work that needs substantive changes. A PR containing measurements or documentation still follows this path.

**Report.** The Developer’s `report` result transfers the **same card** to `Report`. The Architect reads the findings and explains the impact, alternatives and proposed plan changes. Questions, corrections and rejection repeat the discussion with the same Architect session. Approval lets the Architect record the decision in the affected plans, including an agreed decision to keep the current plan. Galère checks those updates and closes only the investigation. See [decide what to do with a report](CARDS.md#decide-what-to-do-with-a-report).

**Umbrella.** When every required subtask is closed or deleted, the Architect checks the original goal on the integrated project. An empty list triggers that check immediately. The Architect can add or reuse tasks and return `more_work`, or publish evidence and request independent review with `ready`. The Reviewer checks every acceptance criterion, including requirements that span several child umbrellas. A gap sends the card back to the Architect. Your final decision applies to the reviewed goal and revisions. See [umbrella issues](CARDS.md#umbrella-issues).

The separate [project-wide Architect job](SCHEDULES.md#scheduler-and-schedules) coordinates priorities, dependencies and integration checks. Turning that job off leaves individual umbrella cards running.

## Results and destinations

Select a pipeline name at the top. Each row shows a step, its possible results and where the card goes next. Follow the arrows from **Start**. A bent arrow leads to an earlier step or repeats the current one. **Open** follows a handoff to another pipeline.

[![The standard pipeline with an editable destination beside every result, including report and blocked](images/pipeline.png)](images/pipeline.png)

| To change the workflow | In the diagram |
| --- | --- |
| Redirect a result | Choose a destination next to that result. You can also send the same card to another compatible pipeline. |
| Insert a step | Choose **+ Step** on a branch. Only that branch changes. The new step sends `ready` to the previous destination. If the branch had no destination, choose where `ready` should go. |
| Start somewhere else | Choose **+ First step** to insert a step before the current entry. Use **Entry step** to start at an existing step. |
| Change a Worker, instructions or prerequisites | Select the step’s title. Change the fields that open in that row. **Done** collapses the fields. |
| Remove a step | Select its title, then **Remove step**. Check the incoming routes, choose their new destination and select **Remove from pipeline**. |
| Add or remove a branch | Choose **+ Result** on a Worker step. Select an existing result or define a new one. To remove an optional branch, select its result name and choose **Remove result**. |
| Rename or copy a pipeline | Select the pencil beside its name, or choose **Copy**. **New pipeline** starts with a copy of the default task pipeline. |

All pipelines, **Results** and **Issue routing** share one draft. Switch between them freely. **Undo** and **Redo** apply across the whole draft. **Save changes** checks everything and records one revision in project Git. **Discard** drops the unsaved changes. If someone changes a schedule, model or Worker prompt, your draft stays open and the next save keeps both edits. If the pipelines, routing, results, Worker names or roles change, Galère stops the save. Keep a note of your changes and choose **Reload** to review the saved version before reapplying them.

### Step types

| Step type | What happens | What you configure |
| --- | --- | --- |
| Worker assignment | A named Worker receives links, instructions and a list of allowed results. | Choose its assignment, Worker, step instructions, allowed results and destinations. |
| Wait for a decision | The GitHub Manager checks the operator’s identity and the evidence for this decision. | Choose delivery, proposal or whole goal. Route approval, revision and any other listed outcomes. |
| Built-in operation | Galère checks a condition or performs a verified action using the identity shown. | Choose the operation, review its inputs and route its declared outcomes. |

Changing the step type replaces its list of results. Check every new destination before saving. A transfer preserves the source, dependencies, priority, history and existing sessions. Only verified closure completes the card.

**Results** holds the project vocabulary. Each Worker step uses a subset. Select a result in the diagram to see its meaning and configure the evidence for that step. **Change shared definition** updates the instructions and requirements everywhere this result is used. **Results** shows which steps use each definition. Remove those uses before deleting a custom definition.

- **Required fields** apply wherever a Worker returns this result. **Extra fields** apply only at the selected step. Enter comma-separated names such as `reason, links.benchmark`. The editor also shows fields the assignment requires. For a built-in result, **Always required** lists the evidence you must keep. You can add fields. **Restore built-in definition** resets the shared instructions and fields. Extra fields on individual steps stay in place.
- **Blocked** means the assignment is unfinished. Every Worker step has a `blocked` route and requires a reason. You can change its destination. The default destination waits for resolution, then retries the same step. An investigation with published findings is finished and can return `report`. A missing reply or temporary shortage of machine resources is handled automatically.
- **Stacking** lets dependent cards start before this card closes. A specific dependency can still require closure. [See how stacking works](CARDS.md#priority-and-dependencies).

Galère checks for missing destinations, unreachable steps, incompatible inputs, unknown references and loops that can run indefinitely without a Worker or event. When a step has an error, the editor selects it and explains the problem. Choose a different Worker to review a delivery, propose a plan for a report or check an assessment. Workers may share a GitHub App. Galère also checks the evidence required before approval, integration and closure. An accepted code review cannot authorize merging. An approved report cannot close an umbrella. See the [operation contracts](CONTRACTS.md#built-in-operations).

## Choose a model and instructions

Open **Team → Edit** beside the agent you want to configure. Changes apply on the next turn. Project settings go into the project’s local Git history. Changes to **Installation Staff** apply across all projects.

- **Role** selects a Worker’s base instructions. The assignment describes its job at one step. The name identifies that Worker in pipelines, schedules, sessions and memory.
- **Harness** runs a Worker. Use Codex CLI. For a Staff profile, set its **Hermes provider** to override the profile default.
- **Model** accepts a model ID available to that account. Leave it empty for the default. Choose a supported **Reasoning** effort. Higher effort may increase cost and run time.
- **Prompt override** adds instructions to this agent’s base prompt. **Step instructions** apply to one pipeline step. Keep task requirements in the issue. Galère generates the [result format](CONTRACTS.md#worker-protocol) automatically.
- A Worker can use its own [GitHub App](SETUP.md#several-repositories-or-apps). A repository’s assignment for that agent takes precedence.

If Codex cannot use a model, open the run log to check which model was selected. Correct the ID in **Team** or clear it for the default. Choose **Retry step** on the affected card. Only the provider can confirm account access for a specific model.

Use **Settings → Project → Project instructions** for shared guidance, such as a test command or coding convention. Use **Scheduled prompt** for one recurring job. Keep credentials and private keys out of all prompts.

For help choosing settings, open **Team → Project Manager → Chat**. Ask for a proposal such as “Review recent retries and suggest changes to the Reviewer instructions. Leave settings unchanged.” Check the resulting configuration after requesting an edit.

## Add a testing step

Suppose only changes to a hot path need a benchmark before review. Give the Developer a way to request one. The benchmark can run alongside other work, so choose a repeatable test that tolerates concurrent jobs.

1. Choose **Team → Add Worker**. Name it `Tester`, choose **Custom**, and add a prompt such as “Fetch the exact revision in the linked PR. Run the benchmark in CONTRIBUTING.md and post the comparison on the PR. Keep all existing links.” Choose **Save changes**.
2. Open **Pipelines → standard**. On the Developer step `develop`, choose **+ Result → New result**. Name it `needs_benchmark`. In **When to return it**, enter “The change touches a hot path. Publish the proposed delivery and explain why it needs a benchmark before review.” Set **Required fields** to `links.delivery, reason`.
3. Choose `review` as the destination of `needs_benchmark`, then choose **+ Step** on that same branch. Name the inserted step `measure` and choose `Tester` as its Worker. Its `ready` result now leads to `review`. Add the threshold in **Step instructions**. Keep `blocked` set to wait for resolution.
4. To let the Tester request fixes, choose **+ Result** on `measure`, select `decline`, choose **Add result** and send it to `develop`.
5. [Test a reply](#test-a-reply) on `develop`. Expect `ready` to go straight to `review`, `needs_benchmark` to go to `measure` and `report` to transfer to `Report`. Choose **Save changes**.

To undo this setup after saving, select `needs_benchmark` on `develop` and choose **Remove result**. Remove the unused `measure` step. Delete the unused custom definition in **Results** if you no longer need it, then save.

## Test a reply

Choose **Test reply** beside a Worker in the diagram, then choose a **Sample result**. Inspect the example and choose **Check reply**. For the testing step above, use this reply at `develop`.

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

## Route issues by label

In **Pipelines → Issue routing**, select the default task pipeline and the umbrella pipeline. For a separate route for a class of issues, copy an existing task pipeline and name the copy. Open **Issue routing** and choose **Add rule**. Enter a label such as `release`, select that copy and choose **Save changes**. The rule and its pipeline can be saved together.

Apply the [intake label](CARDS.md#intake-label) and any routing labels before the Manager scans a new issue. The reserved `umbrella` label takes precedence. Otherwise the first matching rule wins. With no match, Galère uses the default. Removing a label after intake leaves the existing card in its pipeline.

## Change a running pipeline

When a card starts, Galère captures its entry pipeline, all reachable transfers, their steps and the result definitions. This copy is the **snapshot**. Open the card to see its current route, the original route, the captured revision and the results that led here. A retry stays on the same captured step. The next invocation still uses the named Worker’s current model, effort and prompt settings.

- For future work, edit and save the project definition. Renaming a pipeline in the editor updates references and future restarts. Earlier executions keep their original names.
- To use the latest definition for a started card, preserve unpublished work, choose its entry pipeline, then choose [Restart card](CARDS.md#retry-park-restart-or-delete). This resets sessions and approval. A transferred card starts again at the original entry.
- Renaming a Worker in **Team** updates future assignments. If open cards still need the old Worker, Galère retains it and its App assignments. Its memory stays under the old name. Remove the old Worker after those cards close. If a Git edit removed a needed Worker, restore it or have the Technician repair the card.

## Worker memory

Open **Team → Memory** for a Worker. Review its notes, correct outdated advice and choose **Save to Git**. Keep reusable notes about the project, such as a test that needs a local service.

Each named Worker in each project has a separate `memory/<Worker>.md` file. A Worker can add notes with its result. Only the last 12,000 characters enter work prompts. The file can hold up to 256 KB. Notes enter the project’s Git history and [optional backup](SETUP.md#7-back-up-or-restore-configuration). Editing the current file does not erase older commits.

[Staff](TEAM.md#staff) use Hermes profile memory. A Worker’s notes are separate from its [per-card Codex session](CARDS.md#sessions-and-workspaces).
