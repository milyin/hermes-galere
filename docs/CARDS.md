# Manage cards and approvals

Open **Cards** to find a task, check its next step or intervene. A **card** is Galère’s record of a task. It holds a name, title, links, priority, prerequisites and a [pipeline](PIPELINES.md). Keep requirements, decisions and deliverables in the linked sources so every Worker can find them.

Select a card name such as `PORT-42` to copy it. Select the title to open the card and see its permanent ID. You can use either the name or the ID to find a card or connect to its Worker. If the browser denies clipboard access, use **Copy** on the selection.

## Card names

For issue #42 in Portside, the default name is `PORT-42`. If another repository has a #42, the next card becomes `PORT-42_1`, then `PORT-42_2`. Names are unique across the installation, ignoring letter case. Deleted cards keep their names in history.

Under **Projects → project name → Settings → General**, set **Card prefix** or choose **Repository and issue number** for names such as `PORT-example-42`. Changes apply to new cards. When you leave **Card name** blank on a new card without a GitHub issue, Galère supplies a local number such as `PORT-local-3`. It also uses a local number if the generated issue name exceeds 64 characters before the prefix.

To rename a card, open **Edit**, enter a new **Card name** and choose **Save card**. Enter `rotation` or `PORT-rotation` to get `PORT-rotation`. Choose an unused name. The ID, sessions, dependencies and history stay with the card. Copy any saved terminal commands again after a rename.

![Editing the name PORT-42 separately from the card title](images/card-name.png)

Press **Escape** to close card details and return to the control that opened them. If your edit removes the card from the results, the project, query and List or Tree view stay the same.

- If **Search all cards** is active, focus moves there. Replace the old name with the new one.
- Otherwise, focus moves to **Filter**. Press **Enter**, tab to **Search cards**, replace the old name and press **Escape**.

Tab to the updated card title and press **Enter** to reopen it.

![Cards filtered to Handbook with no matches and keyboard focus on Filter](images/card-filter-focus.png)

## Intake label

The **intake label** is the GitHub label that selects open issues for this installation. The default is `galere`. [Create it in every project repository](SETUP.md#enter-repository-details) before verifying access. The label must exist even when no issue carries it. The [GitHub Manager](TEAM.md#github-manager) checks all repositories configured for the project. Each eligible issue gets one card in that project.

- For your own issues or issues from the configured bots, apply the label when you are ready. Check issues already carrying it before you start the project.
- For an outside issue, review it and add a comment from your operator account explicitly authorizing work. For example, “I authorize Galère to work on this issue.” The label is still required. **Projects → project name → Settings → General → Outside contributions** can relax the comment requirement. Only allow this for trusted contributors.
- Removing the label after intake leaves the card active. **Park** it to stop work and reserve the issue. Closed issues cannot enter. If you reopen a closed issue with the label, the Manager can restart its closed card with fresh sessions.
- Choose a pipeline explicitly when creating or editing a waiting card to override the [default](PIPELINES.md#route-issues-by-label). If [several installations](SETUP.md#two-installations-on-the-same-repository) share a repository, use one intake label per issue.

## Umbrella issues

Use an **umbrella issue** for a goal that needs several deliveries or repeated investigation. For example, “Let existing customers migrate to the new storage format without losing data or slowing down writes.” Describe the users, constraints, success criteria and any priorities you want to set. The Architect determines the intermediate goals, technical priorities and sequence of work.

1. [Create two labels](SETUP.md#enter-repository-details) in each participating repository. Apply **both** the intake label and `umbrella` to the open goal before the next scan. The intake label selects this installation. The reserved `umbrella` label selects the [umbrella pipeline](PIPELINES.md#follow-the-three-supplied-pipelines).
2. Open **Overview → Project direction**. Follow **Read plan** for the strategy, evidence and next decisions. Open the card to see required issues in execution order and inspect their current steps. **Wait for subtasks** uses no Worker slot. The ordinary tasks can proceed independently.
3. Use **Latest planning log** to see how the Architect assessed the project. The [planning schedule](SCHEDULES.md#scheduler-and-schedules) also responds to changes. For a project-wide review choose **Workflow → Schedules → plan → Run now**. Galère records verified changes to waiting plans before it starts another assessment. The GitHub Manager’s next scan picks up new issues and checks for external edits.
4. Put lasting direction in a GitHub comment from your operator account. Use **Request reassessment** on the card to withdraw an existing closure decision and ask for another assessment. The card’s own assessment works even when the scheduled job is off.

![An umbrella on the project overview with a link to the plan and the latest planning log](images/planning.png)

The Architect can maintain several umbrellas. Each has an outcome, a rationale for its priority, an ordered checklist of required work and evidence against each criterion. It reuses existing issues where possible and creates follow-ups for gaps. It can start independent work while other changes await your approval. For example, a completed benchmark showing slower writes calls for an investigation and another measurement. It leaves the performance requirement open.

The GitHub Manager sees incoming issues in plan order, even when GitHub returns the newest ones first. The scheduler uses the same order for eligible cards. A task awaiting your decision, a held card or a missing prerequisite can let the next independent task start first.

### Why a required issue has no card

Open the umbrella in **Overview → Project direction**. Follow the links under **Required work in priority order**. Listing an issue in a plan makes it part of the goal. The [intake label](#intake-label) still determines whether this project may start it.

| Status | What to do |
| --- | --- |
| **Not selected** | If you want this project to handle the issue, add the displayed intake label on GitHub. Otherwise you can resolve it elsewhere. The goal waits for it in either case. |
| **Awaiting intake** | Check the label and any required operator authorization. Wait for the next [GitHub Manager scan](SCHEDULES.md#scheduler-and-schedules). If automatic checks are off, run the Manager from **Schedules**. |
| **Lookup failed** | Verify the issue URL and the GitHub App’s [repository access](SETUP.md#several-repositories-or-apps). An unavailable issue keeps the parent waiting. |

If an item is no longer required, explain the change on the umbrella so the Architect can revise the plan. Removing the label after a card exists does not cancel the assignment.

### When can I close a goal?

Each umbrella has a goal and a list of required tasks. When the last member closes or is deleted, Galère assigns the Architect to check the goal, even if the list started empty. A blocked or parked task is still open. A failed lookup or a task awaiting intake also keeps the card waiting. Open the card to check which links still need attention.

The Architect checks what actually landed on the target branches. If more work is needed, it adds or reuses tasks and returns the card to the wait. When it believes the goal is met, it publishes evidence and requests a **separate Reviewer**. That Worker reads the original requirements, challenges the breakdown and tests the integrated revisions. A gap sends the card back to the Architect.

For example, one release goal requires two adapters to share a public API. Give each adapter its own umbrella and reference the common library task from both. The library task runs once. Even after both adapters pass review, the release Reviewer must reject two incompatible APIs. The Architect plans the correction, then the whole release is assessed and reviewed again.

At **Whole goal decision**, choose **Read latest review** and check the plan. To approve the whole goal, use **Open umbrella issue** and close it as **completed** from your configured operator account. You can also approve in an issue comment. Either action must follow the latest successful independent review. For a comment tied to that result, choose **Copy approval** and paste the complete line in a new issue comment. It identifies the review, assessed goal and reviewed target revisions.

![The decision card links to the umbrella, latest review and plan](images/umbrella-decision.png)

**Already closed?** If the issue was closed too early, by someone else or as **not planned**, leave it closed. After reading the latest review, post a fresh comment from your operator account, for example “I approve the whole goal as verified in the latest review.” The card shows the reason for the extra step when Galère checks GitHub.

![An early closure needs a fresh approval comment without reopening the issue](images/umbrella-closed.png)

If you switch the configured operator account, a previous operator’s closure cannot approve the goal for the new account. The card checks the account as soon as you refresh, even before the next GitHub Manager scan.

![The new operator can approve the goal on the closed umbrella](images/umbrella-operator-change.png)

The GitHub Manager checks the goal, signed plan, review, required tasks, target branches and operator agreement again before closing the card. Once you close the umbrella as **completed** after a successful review, later merges can advance those branches without another review or approval. The reviewed commits must still be in the branch histories and the goal and required work must still match. A priority change alone preserves the review.

While you decide, unrelated work can continue. For example, a C client benchmark can land without restarting a Kotlin review if the Architect identified that directory as independent in the signed assessment and the Reviewer accepted it. A change to the shared library still triggers reassessment. Check the [unrelated paths](CONTRACTS.md#unrelated-work-while-you-decide) in the assessment alongside the review. You still need to approve the goal explicitly.

Automatic reassessments count toward the workflow’s visit limit. At the limit, the card pauses and shows the repeated steps and what triggered the return. Check the latest changes before using **Retry step**.

### Convert a task to an umbrella

For an existing ordinary card, add `umbrella` on GitHub, then choose **Track as umbrella** on the idle card. This explicit conversion keeps the card ID and history, withdraws the old approval request and frees its checkouts. It requires an open issue without a current operator agreement or hold. Label changes alone leave an existing card's pipeline intact.

## Create or edit a card

Choose a project at the top of **Cards** or select **All projects** for the combined board. Each row shows the owning project. The [project selector](WEBAPP.md#what-belongs-to-a-project) keeps your choice when you switch pages.

[![Cards from multiple projects on one board](images/all-cards.png)](images/all-cards.png)

1. Choose **New card**, or open a card and choose **Edit**. If several projects are available and the board is unfiltered by project, choose the project first. Pipelines and prerequisites belong to that project. A new card can start as soon as the project is active and capacity is available.
2. Enter a recognizable title and priority. In **Pipeline**, keep **Project default** or **Umbrella pipeline** to follow changes while waiting. Choose a specific name to keep that pipeline. Its definition can still change until work starts. Use `task` for the main source and distinct names such as `design` for other links. A configured GitHub issue used as the task binds the card to that issue. Keep its original task URL.
3. Select any prerequisites and save. Check the links and next step on the card. Links are locked during a turn, throughout a report discussion and after acceptance.

Manual changes to GitHub cards can be reconciled on the next Manager check. Keep lasting changes in the issue discussion as well. A manual card without a GitHub issue uses local approval controls. It still gives Workers access to the project.

## Priority and dependencies

Choose **Cards → Tree** to follow a plan or trace a prerequisite. An umbrella lists its cards in checklist order. A prerequisite branches down to the cards that depend on it. Choose **List** to return to priority order. Galère remembers the view on this device.

![Umbrella PORT-54 contains PORT-42 and PORT-50. PORT-50 also depends on PORT-42. The filter hides plan item PORT-52.](images/card-tree.png)

- **Plan items** appear under their umbrella, including nested umbrellas. In the example, PORT-42 and PORT-50 are the first two items in PORT-54. If several visible plans include a card, the highest-priority active plan shows its full row. Other umbrellas link to it under **Also includes**.
- **Depends on** identifies ordinary prerequisites. PORT-50 stays in its plan position, so PORT-42 links to it under **Also needed by**. Without a visible umbrella, a card appears under its first visible prerequisite in priority order, or starts a branch if there is none.
- **Filtered** rows keep direct links to hidden cards. Here the search hides plan item PORT-52 and two prerequisites of PORT-49, open PORT-53 and closed PORT-51. If you hide an umbrella, look for **Umbrellas** under its visible members.
- Press **Tab** to reach a reference and **Enter** to open the card. **Escape** returns focus to the reference with the filter intact.

In **Cards**, select the number in the **Priority** column, or open a card and choose **Edit priority**. Enter the new base priority and choose **Save priority**. This changes only the card’s priority. The list shows the effective priority used for scheduling, so a higher inherited priority or a plan can keep the card in the same position. Editing the base priority leaves the Architect’s plan unchanged.

The **priority** is an integer from −9999 to 9999. Zero is normal. Higher values run first within a project. The Architect gives each active umbrella a distinct priority from 1 to 9999. Its required tasks follow that priority and their checklist order. When several active plans share a task, the highest priority wins. A prerequisite inherits the highest priority of its open, unheld dependents, even through several dependencies. This is its **effective priority**. Remaining ties use creation order, then card ID. When several projects have free [Worker slots](SCHEDULES.md#worker-slots), [project priority](SCHEDULES.md#project-priority) sets each project’s chance of starting the next card.

Being part of a plan does not make an issue a blocking prerequisite. Declare a dependency only when one task really requires another.

For example, issue 42 adds a feature that needs the API from issue 37. On issue 42, write a comment like this, using the real URL.

> Blocked by https://github.com/acme/widget/issues/37

The GitHub Manager checks the issue before intake and follows later changes in issue and PR discussions. It can also interpret ordinary language and match a current PR URL to its card. A reference alone does not establish a dependency. Check **Prerequisites** on card 42. A card cannot depend on itself, a card in another project or a chain leading back to itself.

If both issues have cards, work on 42 can start when 37 reaches approval. This lets the team build a stack of related changes while you review them. A held prerequisite stops progression. The merge queue waits for 37 to close, even if you approved 42 first. Adding a dependency leaves a running Worker alone. Galère checks it at the next transition.

Some tasks need an integrated result. For example, a benchmark might need the version that actually landed on the target branch. Say so on the dependent issue.

> Blocked by https://github.com/acme/widget/issues/37. Wait for merge so the benchmark measures the integrated build.

The Manager marks that prerequisite **Wait for closure**. In **Cards → Edit → Prerequisites**, select a card to see or change this option. Keep the GitHub discussion up to date so the next check preserves your choice. Other prerequisites can still allow stacked work.

The card shows **waiting for closure** and uses no Worker slot. Work resumes automatically after the prerequisite closes and the other dependencies are ready. If a Worker already reported this blocker, the Manager records the dependency and retries the step once to put it in this wait. Resolve any separate questions first.

A Developer who discovers a prerequisite includes its URL and any merge requirement in the blocked result as well as the issue comment. During a health check the Technician can use this reason to add the missing prerequisites and put the card into the same wait. If a link is ambiguous or has no card, the Technician can ask the GitHub Manager to check the source and intake eligibility.

### Publish prerequisites and delivery references

Operators can keep writing ordinary issues and comments like the examples above. The default Worker instructions in **Workflow** give agents a consistent way to distinguish a parent objective from a real dependency. For example, a client can use a reviewed API branch, but its package test needs a signed build from the target branch. Both repositories use issue number 37. Existing projects can [merge the workflow update](CONFIGURATION.md#merge-a-template-update) after reviewing any local edits. Active cards retain their captured wording.

End a new agent issue with one section like this, followed by the supplied attribution on its own line. Keep the parent link in the introduction. Copy the text without the code fences. Leave a blank line after any quotation so Markdown keeps the section, PR reference or review outside the quote.

```markdown
## Prerequisites
- Blocked by https://github.com/acme/api/issues/37 — After review — The client needs the new API.
- Blocked by https://github.com/acme/build/issues/37 — Wait for merge — Only the target build signs packages.
```

This declares two prerequisites. Only the build requires integration. Keep each full URL, condition and reason on one line. Explain why stacking cannot work for each merge wait. If work can begin independently, say so explicitly.

```markdown
## Prerequisites
- None
```

To change requirements, add a new signed comment on the dependent issue. Replace the whole list and keep every requirement that still applies. For example, when the client drops its API dependency, keep the build wait.

```markdown
## Prerequisites update
- Blocked by https://github.com/acme/build/issues/37 — Wait for merge — Only the target build signs packages.
```

Editing an earlier comment leaves the newer list in effect. To clear the agent’s list, use the update heading with just `- None`. Reuse an accurate publication on retry. The [umbrella checklist](#umbrella-issues) still records plan order separately.

For a delivery of client issue 42, put this line just before the attribution in each PR body.

```text
Refs https://github.com/acme/client/issues/42
```

Return the original task and only current PRs under the existing result names. For example, the `links` part of a two-repository result might look like this.

```json
{
  "task": "https://github.com/acme/client/issues/42",
  "delivery": "https://github.com/acme/client/pull/53",
  "delivery-2": "https://github.com/acme/api/pull/48"
}
```

GitHub supplies the heads and bases. A stack can target its parent while the configured branch stays the final destination. A formal review identifies its commit on GitHub. A Reviewer sharing the author’s App can leave a signed PR comment instead, with the full reviewed head SHA alone just before the Reviewer attribution.

The [intake parser](../galere/publications.py) reads these publications without changing cards. It checks the App and attribution against the supplied run records. A missing section leaves the discussion for interpretation. Conflicting declarations, unknown repositories, mismatched heads or an uncertain PR set need investigation. Quoted examples, older links in feedback and plan membership cannot establish a wait or delivery. The GitHub Manager still checks operator instructions, independent review and any requirements recorded separately by the Technician. A signed reference alone grants no approval.

### Prerequisites from before installation

Suppose issue 37 was completed before Galère started tracking this repository. Leave it closed. The Manager can admit issue 42 with a link to 37 even if 37 has no card or intake label. Open **Prerequisites** on card 42 to see the issue, any delivery PRs and the reason for a wait.

![The card shows issue 12 completed on GitHub and issue 13 waiting for PR 17 to merge into main](images/issue-prerequisites.png)

GitHub must show that 37 was closed as completed. If 42 needs a merge, the Manager identifies the delivery PRs from the discussion. Galère checks that each PR body links to 37 by full URL, that the PR merged into its configured branch and that the branch still contains the merge commit. If the delivery is unclear, link the relevant PRs in the discussion so the Manager can check them.

An open issue, a missing lookup or incomplete evidence keeps 42 waiting without a Worker slot. The Manager rechecks these links on each [scheduled scan](SCHEDULES.md#scheduler-and-schedules). If 37 later gets a card, its priority, review, hold and closure rules apply automatically.

## Understand a card’s status

In **Cards**, read across a row to see where work is, what is running and what might prevent the next turn. Open the card for the reason, the relevant links and the next action.

| Column | What it tells you |
| --- | --- |
| Current step | The assigned Worker, decision or automatic check, followed by its route and step. A step that needs intervention also shows **Blocked**, **Stalled** or **Invalid pipeline**. |
| Run | The Worker on the active run and whether the slot is reserved, the turn is running or Galère is verifying the reply. A chat may involve a different Worker from the step assignment. |
| Last outcome | The Worker, decision or automatic check that produced the latest result in this execution, followed by its route and step and a badge with the result. A dash means no result yet. Restarting starts a new execution. |
| Hold | **Operator control** freezes automation while you talk to a Worker. **Parked** keeps history and releases the checkouts. |
| Unmet prerequisites | Each prerequisite that still prevents progress. Select a title to open that card. Open the dependent card to see all prerequisites and closure requirements. |

In both columns, **Route / step** shows the pipeline name first and the step name second. Select the link to open that step in the card’s captured workflow, even if the card has moved to another route. While a card waits for a Worker slot, the links open previews from the current project settings.

An automatic check can move a queued card to another route. For example, if `gate / check` returns `satisfied` and sends the card to `develop / develop`, **Last outcome** opens the check on `gate` and **Current step** opens the Developer step on `develop`. [View both route previews](images/queued-route.png)

After you approve two stacked PRs, both cards can show **Merge approved deliveries** at `develop / merge`. **Last outcome** shows `approve` from **Delivery decision** at `develop / decision`. One card can have a running merge while the other names the first card under **Unmet prerequisites**. The second can proceed once the first closes.

[View both approved cards at the merge step](images/merge-cards.png) · [Open the decision that produced the outcome](images/outcome-route.png)

### Find a card by name or issue number

In **Cards**, enter a name such as `PORT-51` or just `51` in **Search all cards** beside **Filter**. The search also checks titles, IDs and links. It ignores case and matches parts of the text, so a number can find several cards.

The toolbar searches every project, including closed and parked cards, even when you start from a project count. Clear the field to return to your filters, search text and shortcut. For example, if you open Portside’s **Open cards** and search for `42`, you can see issue 42 from several projects. Opening a result from another project leaves Portside selected. Edits apply to the project that owns the card. Clear the search to see Portside’s open cards again.

![A toolbar search for PORT-51 shows the closed card while filters are paused](images/card-search.png)

### Find cards by workflow details

Open **Cards → Filter** to search within the selected filters. If the search finds nothing, choose **Done** and then **Search without filters** to try the same text across the board. Both **Search without filters** and **Clear search** move focus to **Search all cards** so you can type another query.

Inside **Filter**, choose **Clear toolbar search** to [return to your previous text in **Search cards**](images/card-filter.png). Press **Escape** once to close the dialog and return focus to **Filter**.

To find the two approved cards in the merge example, select **Step** `merge` and **Last outcome** `approve`. Add **Run state** → **Running** to see work in progress. Reset **Run state** and choose **Unmet prerequisites** → **One or more** to see the waiting card.

You can also filter by pipeline, pending decision, automatic check, Worker on the run, hold or step interruption. **Open** and **Closed** control which cards to include. The default shows open cards except parked work. **Clear** clears the search and deselects both groups. **Select all** includes open, closed and parked cards within the selected project and keeps your search. **Restore defaults** clears the search and returns to the default view.

Under **Columns**, **Clear** keeps just the card, priority and update time. **Select all** and **Restore defaults** show every column. Hiding a column leaves the filters in effect.

Changes apply immediately. This device remembers your filters, columns and List or Tree view. A dot marks a custom view. **Filter → Search cards** keeps its text when you return to Cards in the same WebApp session. The **Search all cards** toolbar applies only to the current visit. These settings have no effect on scheduling.

A count in **Projects** or **Overview** selects that project and temporarily replaces your card filters and search text. For example, [**Awaiting approval** for Portside](images/project-approvals.png) shows all of Portside’s pending decisions. In **Filter**, press the selected shortcut again to restore your saved filters and text. The project stays selected. Changing a filter instead saves the new filter.

[View the Columns dialog](images/card-columns.png)

### Follow a prerequisite through intake

In **Cards → Filter → Waiting for**, choose the repository and issue number, such as `demo/project#13`. Press **Escape** to see the cards waiting on that issue. An issue with the same number in another repository has its own entry.

When Galère creates `PORT-13`, the selection changes to the card’s name and title. You can refresh or reopen **Cards** and still see `PORT-1` waiting. In **Tree**, select `PORT-13` in the **Filtered open** row to inspect the prerequisite. To look up both repositories’ cards, type `13` in **Search all cards**, then clear it to return to the wait.

![Waiting for shows PORT-13 while the filtered tree still shows PORT-1 and its prerequisite](images/waiting-for.png)

Two projects can track the same GitHub issue. Choose a project in the header before opening **Filter** to see its local card name, or the issue number if intake is still pending. On the combined board, choose `demo/project#13 · All projects` to follow the shared issue. Choose `PORT-13` or `LIBR-13` to see only the cards waiting on that local card.

![The shared issue selected in Filter with PORT-13 and LIBR-13 under their respective dependents](images/waiting-shared.png)

When the last wait ends, the results stay empty and **Waiting for** shows **No longer waiting**. Choose **Any prerequisite** to remove that filter.

### Check what needs attention

Select **Blocked or waiting** in **Projects** or **Overview** to see [stalled and blocked cards together](images/stalled-cards.png). Choose a reason beneath the total to narrow the list. In this example **Stalled** opens just the card that reached the three-visit limit. **Current step** shows the interruption on each row. Open the card and read **Last result** for details.

![Three open cards with one ready to start, one blocked and one stalled](images/stalled-overview.png)

- With **No active run**, check for a decision, hold, interruption or unmet prerequisite. For an assigned Worker, check the project pause, available slots and [machine limits](SCHEDULES.md#machine-limits).
- At **Delivery decision**, check the latest revision and [approve or request changes](#approval-and-delivery). At **Proposal decision**, [reply to the Architect](#decide-what-to-do-with-a-report). For **Wait for subtasks** or **Whole goal decision**, open the [umbrella plan](#umbrella-issues).
- For [**Verifying reply**](images/verifying-reply.png), open the card and check the run log. Galère saved the reply and freed the Worker slot. During each GitHub retry the card stays in **Overview → Blocked or waiting** and **Cards → Filter → Run state → Verifying reply**. The **Stats → Timeline → Tasks** row shows the same status. Once verification succeeds, the card moves on without another Worker turn.
- For [**Waiting for quiet host**](#wait-for-a-quiet-host), check the last CPU sample. Galère resumes automatically.
- For **Blocked**, read the reason and answer any linked question at its source before retrying. If CPU contention is the only obstacle, you can [wait for a quiet host](#wait-for-a-quiet-host). For **Stalled**, compare recent choices and replies. Resolve the cause and use **Retry step** to reset the [visit count](PIPELINES.md#stop-repeated-work). For **Invalid pipeline**, inspect the captured step and have the [Technician](TEAM.md#technician) check the configuration.
- Finish an operator conversation with **Return to workflow**. Choose **Unpark** to allow parked work to resume.

Use **Forum → New topic** on a card to ask Staff for help. Existing conversations are listed on the card. [Reply in Forum](FORUM.md#answer-a-question) to coordinate with the Manager. A Worker’s linked question stays on the external issue. Record delivery and plan decisions there or on the relevant pull request.

### Wait for a quiet host

A benchmark can run out of quiet time partway through a comparison. For example, the Developer saves eight qualifying pairs in a draft PR and [requests a quiet host](PIPELINES.md#request-a-quiet-host). You can leave the card alone. Find it under **Overview → Blocked or waiting** or **Cards → Filter → Step interruption → Waiting for quiet host**. Open it to see the limits, the last sample and where work stopped.

If the Worker returned **Blocked** without requesting a wait, read **Last result** first. When CPU contention is the only obstacle, choose **Wait for a quiet host** beside **Retry step**. Enter the benchmark’s host limit in busy CPU equivalents. For a pinned benchmark, select **Also check individual CPUs** and enter the logical CPU IDs and the maximum percentage for each. Choose **Start waiting**.

![An operator sets a host limit of one busy CPU and a 10% limit on CPUs 1 and 5](images/blocked-quiet-host.png)

The action is available on an idle, unheld card when the saved Worker choice allows a [quiet-host request](PIPELINES.md#request-a-quiet-host), even if the original instructions omitted that example. A linked question keeps the action unavailable. The card keeps its captured workflow, session, working files, links and continuation instructions. You can enable the wait without restarting the card or editing the workflow.

![A benchmark waiting for CPU use to fall, with eight pairs saved and no active Worker](images/quiet-host.png)

After at least a minute, the scheduler checks CPU load when the card could otherwise start. Each pass takes at most one two-second sample for all such cards. A busy host, unavailable readings or a missing selected CPU keeps the card waiting without a Worker turn. Other work can use the free slot. Pauses, holds, prerequisites and [machine limits](SCHEDULES.md#machine-limits) still apply.

When the sample meets the limits, the same step resumes with its saved session and links. Only one automatically resumed benchmark runs at a time across projects. If a launch fails or a reply goes missing, an automatic retry needs a fresh qualifying sample. The Worker receives both the saved instructions for continuing and the latest error. The host remains shared. The Worker must still check load during the benchmark and discard or repeat any measurements the test rejects.

**Retry step** clears the CPU wait if you need to correct a limit or resume manually. Each Worker turn counts toward the [visit limit](PIPELINES.md#stop-repeated-work). CPU checks cost no visits. An ordinary **Blocked** result stays blocked even if its explanation mentions CPU load.

## Decide what to do with a report

An investigation can finish with measurements, an audit or an explanation. In the supplied `develop` pipeline, the Developer publishes findings and returns `report` to transfer the same card to `report`. The Architect reviews the evidence and comments on the **original GitHub issue**. You decide what to do with the findings. The card skips the code review and merge steps.

1. Open **Overview → Needs your decision → Read proposal and reply**. On the card, **Read report** opens the underlying evidence. The proposal should explain the problem, its impact, what is already underway, what would change and which [umbrella plans](#umbrella-issues) are affected.
2. **Post a new comment on that issue** from the configured operator account. Use ordinary language. Ask a question, reject the direction or propose a correction. The GitHub Manager forwards your reply to the same Architect. Give the Manager time to check GitHub, or choose **Workflow → Schedules → intake → Run now**.
3. Read the Architect’s new comment. Continue the discussion there until you agree. Explicitly approve the latest proposal. A reaction, private chat or agreement with the measurements alone leaves the plan undecided.
4. The Architect records the approved decision in each affected umbrella, creating one if agreed. The Architect decides when it has applied everything you agreed to. Galère checks that the linked updates were signed by the Architect after your approval and that your decision is still current, then closes the investigation. The card links to the updated plans. Follow-up tasks and the umbrellas have their own completion checks.

To approve the exact proposal you read, open the card and choose **Copy approval**. Post the whole line in a new comment on the issue. If the Architect amends the proposal, wait for a fresh proposal and copy the new decision.

![The proposal decision links to the report and shows the exact reply to copy](images/proposal-approval.png)

For example, a benchmark shows a slowdown for large inputs. The Architect suggests changing the public API.

- **Correction** — “Keep the public API. Can we recover the performance internally?”
- **Rejection** — “I don’t want to pursue this optimization. Propose how to record the limitation.”
- **Approval after revision** — “I approve your revised plan to optimize internally and keep the API. Update the release plan and close this investigation.”

If you decide against new work, approve the proposal to record that conclusion. While you are deciding, the card uses no Worker slot. Scheduled planning leaves this report aside. A PR accompanied by measurements still follows [code review and delivery](#approval-and-delivery).

**Starting over?** Restarting the card keeps the original issue and its public discussion. The Developer rechecks earlier findings against the current code. Even if the findings are unchanged, the Architect must post a fresh proposal and you decide again. A routine retry after a connection loss can recover the proposal already posted for that review.

## Approval and delivery

For a GitHub card, follow the links in **Pull requests** and **Task and results**. Check the target branches, actual changes, tests and review. A PR’s **head** is the latest commit on its source branch. Check that the signed Reviewer assessment covers that commit.

- **Accept code.** Approve every current PR head from the configured operator account, or write a clear issue comment accepting the specific work for closure. For coordinated PRs, name the whole set. Each PR body must include the same full issue URL. Avoid closing keywords such as `Fixes #42` that could close the issue early.
- **Approve a PR you opened yourself.** After the latest push, use your configured operator account to post a clear approval on the PR’s **Conversation** tab. Choose **Copy approval** on the card for a reply with the PR link and full commit ID. You can also use your own words, such as “Looks good, please merge.” The Manager interprets prose. The Manager checks the independent Reviewer’s acceptance of the current commit. After another push, post a fresh approval unless the Reviewer has preserved it for a trivial queue conflict. Editing an earlier comment won’t cover the new work. GitHub branch rules still apply.
- **Request changes.** Leave a clear comment on GitHub. Name the intended Worker if needed. The Manager can route new operator feedback back to a step. Review the new revision before accepting it.
- **Approve a whole goal.** After the [latest independent review](#when-can-i-close-a-goal), close the umbrella as **completed** or approve the whole goal in an issue comment.
- **Review a report without a PR.** [Discuss the next steps with the Architect](#decide-what-to-do-with-a-report) and approve the final plan on the original issue.

![A new conversation comment can approve the operator’s own PR at the displayed commit](images/pr-approval.png)

**Copy approval** only copies text. Check the linked result, then post a new comment as the configured operator. Use one comment per PR you opened. If the button is absent, use the usual review or discussion. Edits, quotations, conditions and competing messages need judgment. A later “hold until tomorrow” can stop a queued delivery even while GitHub shows an approval. If you edit the title or body of the task or any delivery after approval, the Manager must check the change. Even after all PRs merge, the task and its dependents wait for that check.

**Which PRs need attention?** Open **Pull requests** near the top of the card. Each PR shows its current revision, Draft or Ready state and CI result. Follow a failing check to the GitHub Actions job or the PR checks page. The card requests fresh data on opening and every minute. **Needs your decision** shows a snapshot from the handoff or the latest GitHub Manager scan.

![Two delivery PRs with separate readiness and CI results](images/delivery-ci.png)

**Coming back later?** A decision starts unread. Opening the card also marks it unread. Choose **Mark read** when you have finished looking or **Mark unread** to flag it for another visit. These controls appear while the card awaits approval, a report decision or an answer to a linked question. They leave GitHub reviews and queue eligibility unchanged.

![The card shows PR links, failed checks, the CI override and the read control above the activity log](images/delivery-card.png)

**What if CI fails?** By default the merge queue returns the delivery for rework if any outstanding approved PR has a failed check or commit status. For example, to accept a known flaky test, choose **Failed CI at merge → Ignore failures** on that card before approving. To restore the project setting, select **Project default**. You can change this choice while awaiting approval or while queued between merge attempts. Returning to development or review clears the override. If the decision changed while the card was open, refresh it and check the new revision before choosing again.

If the queue returns work for failed CI, the Developer receives the failing PR, revision, destination and check link. If one PR has already merged, the handoff identifies it. Only outstanding PRs come back for fresh review and approval.

In project settings the operator can enable **Ignore failed CI by default when merging**. Use **Require passing CI** on a card to enforce checks even in that project. The queue checks all outstanding revisions before preparation and again before each publication. Neither override bypasses approvals, branch protection or the queue’s own tests. Galère does not diagnose or rerun failed jobs.

**What if CI hasn’t started?** A pending check defers the attempt for 30 seconds without consuming a retry. This includes a GitHub check suite waiting to start its first job. Follow the suite link to the PR’s checks page. If Lint fails while another suite is pending, the card shows **Failed** and links to both results. **Ignore failures** waives the Lint failure. The queue still waits for the suite. **Unknown** blocks publication until GitHub returns complete results. **No checks** means there are no suites, runs or commit statuses to evaluate for this revision. A dormant suite is still listed separately.

**What if an inactive integration leaves a suite queued?** In **Pull requests**, choose **Mark suite dormant** while the card awaits approval or between merge attempts. For example, use it after confirming that a leftover CodSpeed suite with zero jobs belongs to an integration that will do no work for this PR. A queued suite with zero jobs can still be waiting for its first job, so check the integration before confirming. Choose **Wait for suite** to withdraw the designation.

Galère verifies the suite again when you confirm. If GitHub shows a newer suite update, refresh CI before confirming it. The designation covers one suite on one PR revision and destination. The queue checks its jobs and active destination requirements before publishing, including rules that require Code Quality analysis. A required check with no confirmed provider or unreadable CI or branch rules can still hold a delivery.

![The card shows a dormant CodSpeed suite and the control to resume waiting for it](images/dormant-check-suite.png)

**Wait for suite** uses the saved designation, so it remains available during approval and between merge attempts even when GitHub’s suite listing is unavailable. If CI verification exhausts its retries, withdraw the designation on the blocked card and use **Retry step** to have the queue read CI again.

![An approval card offers to withdraw a saved designation during a GitHub suite listing outage](images/dormant-suite-listing-outage.png)

![A blocked card offers to withdraw the saved suite designation while CI is unknown](images/blocked-dormant-suite.png)

**What if GitHub reports a failed suite but only shows passing jobs?** The card links to the failed suite on the PR checks page and flags the incomplete results. The queue checks each completed suite against its own latest jobs. It retries an incomplete lookup under either policy. Once the results agree, the current CI policy applies.

![Project setting for ignoring failed CI by default](images/delivery-default.png)

**When does a PR become ready?** The Developer opens bot-owned PRs with `gh pr create --draft` and returns them to draft with `gh pr ready URL --undo` for rework. Keep these instructions in customized workflows. Before a new development or review turn, including after a restart, Galère checks the previous publication and restores the draft only if the PR still matches the publishing bot, task and commit. After independent review the Manager checks the delivery heads and marks the drafts ready when the card reaches your decision. If a draft persists, check [App permissions](SETUP.md#use-an-existing-app) and the reviewed revisions. A later Manager scan can retry. A draft cannot receive final confirmation. If the Reviewer preserves an existing approval for a trivial conflict resolution, the queue verifies that approval and the fresh review before marking the corrected draft ready.

**What if a new PR is ready too early?** The Developer gets a correction to restore the bot’s PRs to draft. A card started on [workflow versions 1–5](CONFIGURATION.md#upgrading-an-existing-workflow) lacks this correction and pauses before retrying. On GitHub, choose **Convert to draft** for each bot-owned PR named on the card. Leave operator-owned PRs unchanged. Choose **Retry step** on the card to check the same delivery again. The saved instructions and the independent review requirement still apply.

![During renewed review both PRs are drafts. One shows pending CI and the other links to both a pending suite and a failed job.](images/delivery-rework.png)

**Which revision does your approval cover?** A GitHub PR approval identifies a specific commit. For an issue comment, the Manager interprets your intent and records the reviewed heads it finds when it checks the comment. A commit mentioned in text is not an enforced restriction. Use PR approvals when you need to bind your decision to particular commits.

**What if the destination changes while I’m deciding?** Galère checks the PRs when the workflow reaches the approval decision, on scheduled GitHub Manager scans and when the Manager confirms approval. If another PR lands and causes a conflict in both source and generated files, the standard pipeline withdraws the approval request and sends the Developer the affected source paths and revisions. Review and approve the updated delivery. If only regular generated outputs conflict, leave them to the [merge queue](#merge-queues).

The Manager checks agreement and records the exact PR revisions and destination branches. Follow [Merge Queues](#merge-queues) until the Manager verifies delivery and closes the issue.

For a **manual card without a GitHub issue**, verify the result, choose **Approve without delivery** and use **Close card** after the prerequisites close. Remote integration requires a GitHub issue and verified PR approvals.

## Merge queues

Open **Merge Queues** to see destinations for the selected project. Choose **All projects** for the whole installation. You can also select **Merging** in the **Projects** table or a project’s **Overview**. The count includes each of the project’s approved cards at the merge step once if at least one PR targets a current project branch. A card waiting for prerequisites still counts. A parked entry stays visible in the queue even though **Open cards** excludes it.

Editing project settings does not rewrite the approved targets. In [this example](images/merge-destinations.png), Release switched from `release` to `main`, so its card targeting `release` no longer counts. Combined removed one of two repositories targeted by its card. The other PR still targets `main`, so Combined’s count stays at one.

Each repository and destination branch has one queue. When several projects share a branch, the filtered list includes the other projects’ work on that branch. Select a card title for its workflow, a PR number for the change or **View run log** for the checks.

Card actions apply to the project that owns the card. Press **Escape** to close each dialog and return focus to the control that opened it. The **Project** filter stays in place. To switch to the owner’s workflow, select **Current pipeline** in the run log.

[![Merge Queues filtered to Harbor with keyboard focus on Portside’s card in the shared example queue](images/merge-queues.png)](images/merge-queues.png)

An approved card waits for all prerequisites to close. Numbered entries show the order of eligible cards. Within a project, [priority and plan order](#priority-and-dependencies) apply. When projects share a destination, the older approval among their leading cards goes first. A card with several PRs reserves all its destinations together. Other branches can progress independently. The queue uses no Worker slots or model calls.

**Pause queue** affects every project using that destination. A running check can finish, but the queue checks the pause again before publishing. A write already sent to GitHub can still land. **Resume queue** lets the scheduler recheck the card. Use **Stats** for earlier runs.

| What happened | What to do |
| --- | --- |
| The target moved | Galère retries on the new base. The approved PR branch stays unchanged. |
| A source conflict after approval | The Developer resolves the conflict and the Reviewer checks every PR again. For a trivial resolution, such as keeping both entries in a README list, the Reviewer can [keep your approval](CONTRACTS.md#worker-publications). The queue then checks the corrected revision without asking you again. Functional changes or uncertainty require your decision. |
| A failed check | The Developer receives the revisions and diagnostics. Review and approve the corrected delivery. |
| A generated file conflicted | Galère can [rebuild declared outputs](CONFIGURATION.md#merge-checks-and-generated-files). If a named generator is missing, the Technician asks Repair Service to test and save it. The queue retries once all missing commands are configured for that destination and checks approval again. |
| Approval changed | Check the PR and the decision again. The old approval no longer authorizes delivery. |
| Only some PRs landed | Publication across repositories takes several writes. Galère verifies previous landings on retry and continues with outstanding PRs. If a new conflict needs rework, the Developer receives the list of PRs already merged and resubmits only the outstanding ones. |

When a merge stops, the shared scheduler alerts the Technician in [Forum](FORUM.md) once per blocked run, even with periodic Technician checks off. Staff turns can incur model charges. Paused queues, paused projects and held cards wait. Follow the topic for the diagnosis and any decision that needs you. For other causes, such as a missing permission, the Technician can retry after verification or you can select **Retry step** yourself.

<a id="sessions-and-workspaces"></a>

## Sessions and card scratch directories

A **session** is one Worker’s conversation in Codex, Copilot or [local Ollama](SETUP.md#how-ollama-runs). A **turn** is one request and response. Repeated turns normally reuse each Worker’s own session. Closing the WebApp leaves active runs alone.

**Project resources** are remote. A project can use [several GitHub repositories](SETUP.md#several-repositories-or-apps), each with its own destination branch. Issues and PRs stay on GitHub.

On the gateway, the [project scratch directory](CONFIGURATION.md#project-scratch-directory) is the local root for the project’s cards. Each **card scratch directory** holds all the local files for one card. The Developer and Reviewer each have their own checkouts and temporary files inside it.

**Cards** shows the disk space used by each card scratch directory, including checkouts and temporary files from all its Workers. Open a card to check its size after **Park**. Galère waits for active work to stop, removes the entire folder and checks that it is gone. **Cleanup pending** means removal is still queued. If removal fails, Galère retries on the next scheduler check. Check the scratch disk and permissions if the message persists.

The reading uses allocated space, skips symbolic link targets and counts hard links within the folder once. A missing folder shows **0 B**. **Unavailable** means Galère could not measure it. Free space can increase by less than the reading if other programs still have files open or other folders share the same data.

A scheduled run starts a fresh session. Previous sessions and scheduled runs can be read from available logs. [Retention limits](SCHEDULES.md#history-and-retention) apply.

### Saved review evidence

A Reviewer who finds unpublished benchmark timings in the Developer’s temporary files can keep them for you. Galère moves the selected files outside the active card directory and checks the whole card for [remaining files and unpublished commits](CONFIGURATION.md#project-scratch-directory). The evidence remains available even if another check sends the review back for correction.

Open the card and expand **Saved review evidence**. Match the review date, Worker, file count and size. On the gateway, open the displayed folder under the project scratch directory used for that review. The default is `work` in Galère’s plugin data. The card shows the relative location without exposing file names or contents.

![Card showing four saved benchmark files and their recovery folder](images/review-evidence.png)

These files stay local. They survive parking, restart and closure, and use space separately from **Card disk now**. Copy anything you need before deleting the card. Remove the saved folder manually when safe. The entry records the original save and remains in history after you remove the files.

## Talk to a Worker

Use **Cards → open a card → Sessions and runs ↓**. Choose the Worker that did the work you want to discuss. Reading a log or copying a command leaves the card running. A private conversation can change files and GitHub, but it never counts as delivery approval. Keep lasting decisions on the issue.

For an Ollama session, use WebApp chat. Galère supplies up to four previous finished turns from the same session, including redacted questions, answers and short summaries of earlier outcomes. A restart starts a new conversation. Expired logs cannot be recalled. Read-only Workers can discuss a change and identify missing access. A step requiring publication needs a Worker with write access.

<span id="connect-with-codex-in-a-terminal"></span>

### Connect in a terminal

For Codex and Copilot, Galère shows the CLI beside the Worker. Use the same command format for both programs. If the Developer used Codex and the Reviewer used Copilot, `hermes galere-session Reviewer PORT-42 --take` opens Copilot.

1. Choose **Copy command** next to the Worker. You can also find the command above that Worker’s log. If your browser blocks clipboard access, the command is selected so you can press Ctrl+C or ⌘C.
2. On the [computer running Hermes](TEAM.md#gateway), open a terminal as the gateway user with the default Hermes profile and the same CLI home as the gateway. Paste the command. Here `PORT-42` is the card name. You can also use its full ID or a unique ID prefix.

   ```sh
   hermes galere-session Developer PORT-42 --take
   ```

3. Galère holds the entire card immediately. If a turn is running, it finishes first. Then the selected CLI opens the Developer’s existing conversation in its local checkouts. Ask your question directly. This uses the Worker’s GitHub App access and full permissions on the host. Model calls may cost money.
4. Exit the CLI when you finish. **The card stays on hold**, even if you disconnect or cancel while waiting. Run the same command to reconnect. To let automation continue, choose **Return to workflow** on the card or run this command.

   ```sh
   hermes galere-session Developer PORT-42 --release
   ```

**Working past the first hour** is automatic for Git over HTTPS and `gh` in both terminals. Use the usual commands and keep the terminal’s PATH. Galère renews the Worker’s [GitHub App access](SETUP.md#why-galère-needs-an-app) on demand. A command already in progress keeps its original grant. If it fails, check what reached GitHub before retrying. If the project’s repositories or App assignments change, exit and reconnect with the same command.

For the latest Galère run log only, use `hermes galere-session Developer PORT-42`. It follows an active run until it finishes. Ctrl+C stops viewing. Direct conversations stay in the CLI’s own history. Galère records the connection and disconnection in card history without copying your discussion into a run.

**If you can’t connect**, check that you have a current saved session for that Worker. Unpark a parked card first. A restart clears the old session link. If the ID matches several cards, copy the full command again. If WebApp messages are queued, let them finish or discard them. Only one terminal can control a card at a time. Exit it before using WebApp chat, returning the card or removing its local checkouts. If Codex cannot find the saved conversation, check `codex login status` and `CODEX_HOME` as the gateway user. For Copilot, check the account used with `copilot login` and the `COPILOT_HOME` directory. You can still return a held card after an unsuccessful connection.

### Send a message from the WebApp

1. Open a card and choose **View log** for the relevant Worker. Reading leaves the workflow running.
2. Choose **Take control** to hold automatic progression. An active turn can finish. Ask your question and select **Queue message**. For example, “Which test covers the empty input case? Explain without changing files.”
3. Keep the project and scheduler active. The message needs a free slot after the current turn. Wait for the answer or choose **Discard message** for a pending question.
4. Choose **Return to workflow**. Closing the session alone keeps the hold.

## Retry, park, restart or delete

**Before parking or deleting**, preserve unpublished work you need. Park, restart and delete can stop an active run. None undoes GitHub changes.

If Galère reports a saved reply, let the scheduler collect it and check the new step before retrying. An Ollama command can keep running after a successful turn. If **Park**, **Restart card** or **Delete** reports a background command, let it finish or stop it on the host, then retry. Galère leaves the card and its files in place while you wait.

| Your goal | Action | Result |
| --- | --- | --- |
| Repeat an interrupted step | **Retry step** | Clears the failure count and tries the saved step and Worker settings again. Fix the cause first. |
| Free disk space and keep the issue reserved | **Park** | Stops work, drops queued messages and removes the entire card scratch directory, including unpublished files. **Unpark** rebuilds clean checkouts on demand and can reuse retained CLI history. |
| Start with an updated workflow | **Restart card** | Returns to the queue at the pipeline entry or the selected **Starting step**. Captures the [latest workflow](PIPELINES.md#change-a-running-pipeline) when work starts. Clears approval, holds, messages and session associations. Saves the old card scratch directory and starts with fresh checkouts. Keeps the source, prerequisites and history. |
| Release the issue entirely | **Delete** | Removes the card from use, clears dependency links and releases its issue. An open eligible issue may immediately get a new card. Historical statistics retain a deletion marker. |

**If Codex rejects a request**, Galère stalls the card immediately and alerts you in Forum. Check the provider decision first. Leave the card stalled if the restriction still applies.

For example, the Developer may have pushed a fix after review but lost the chance to return a result. The card shows the previous and observed commit IDs for changes Galère could verify on known PRs. Check GitHub for other work, especially if the comparison was unavailable. A changed head alone tells you neither who pushed it nor what passed testing.

Once work is permitted, choose **Retry step** to keep the Developer’s session or **Restart card → develop** to start fresh. The Developer checks existing work, tests the live revisions and returns a new handoff. A restart at **review** cannot replace this step. Wait for fresh independent review of every current commit before approving. A recovered bot-owned PR stays in draft until an independent Reviewer accepts the tested commits. If your pipeline skips review, add an independent review step and restart development. A restart or another conflict keeps this requirement in force until approval.

![A stalled Developer card showing operator-only recovery and the changed PR head](images/rejected-turn.png)

**Retry by keyboard.** Press Enter on **Retry step**. When the button disappears, the card stays open with focus on **Close**. Press Escape once to return to the card row. If the retry removed the row from **Blocked or waiting**, focus returns to **Filter**.

![After a retry, the focus ring surrounds Close in the upper right of the open card](images/card-retry-focus.png)

**Choose where to restart.** Open **Restart card** and check the pipeline name. If you need a different pipeline, cancel and change it under **Edit** first. Leave **Starting step** at its default to start from the beginning. To skip earlier steps, choose a step from the latest saved pipeline and confirm **Restart card**. The choice applies to this restart only. Steps that need prior evidence, such as a merge after approval, are unavailable.

![Restart card with review selected as the starting step in the develop pipeline](images/restart-card.png)

On a GitHub card, only the task link stays on the card. To review an existing delivery again, choose **review**. The Reviewer gets the previous PR links. Galère checks the original Developer’s signature and task link again. If the delivery changed or its signature is missing, send it back to development for a fresh publication.

After a restart, wait for a fresh review of each current PR head and give new approval. This also applies when the Developer republishes the same revision or you request changes at a decision step. If a PR needs to be added or removed, request a revision so the Developer can publish the complete set for a new review.

**Recover work after a restart.** Once the Worker stops, Galère renames the entire nonempty card scratch directory on the same disk. This keeps local branches, reflogs, staged and unstaged edits, untracked files and temporary files even if GitHub is unreachable. Restart never pushes changes. If Galère cannot save the folder, the card stays in **Cleanup pending** and no new Worker starts. Check access to the disk and whether the destination already exists. Move any conflicting folder somewhere safe before the next retry.

In **Stats → Event journal**, find **Card scratch directory saved on restart**. Select the card name and title to open its details.

![Event journal showing the saved directory notice and the link to PROJ-local-1](images/restart-journal.png)

1. Expand **Card scratch directories saved on restart**. Find the Worker and repository in the relevant entry.
2. On the gateway, look under the [project scratch directory](CONFIGURATION.md#project-scratch-directory) in use before restart. The default is `work` in Galère’s plugin data. Open `cards/<card>.restart-<generation>/<Worker>/<owner>--<repository>` there.
3. Check `git status`, `git branch -vv` and `git reflog`. Compare local commits with the current remote before discarding anything. A clean working tree can still contain unpushed commits.
4. Copy out anything you need, then remove the saved folder manually when safe. Galère keeps even fully published checkouts until you remove them. Saved folders consume disk space separately from **Card disk now**. The event remains in history after removal.

For a project-wide break, [pause the project](SETUP.md#8-maintenance-and-repair). This lets active work finish.

### Automatic parking when disk space is low

After routine cleanup, if free space on the Hermes or scratch disk falls below the [free space minimum](CONFIGURATION.md#installation-settings), Galère parks at most one card per scheduler check across all running projects. It considers cards unchanged for at least seven days, oldest change first. The card must be blocked or waiting for approval, a proposal decision, prerequisites or subtasks. Its saved directory must be nonempty and on an affected disk, even if the project now uses a different folder. Galère skips cards with a hold, an active run, a tracked Ollama background command, queued messages or pending cleanup.

**Parking removes all of the card’s checkouts, including unpublished changes.** The issue stays reserved. Check **Overview → Needs your decision** for the low disk space notice. Choose **View card → Unpark** to resume from the saved step. Recovering disk space alone leaves the card parked.
