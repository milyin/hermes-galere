# Manage cards and approvals

Open **Cards** to find a task, check its next step or intervene. A **card** is Galère’s record of a task. It holds a title, links, priority, prerequisites and a [pipeline](PIPELINES.md). Keep requirements, decisions and deliverables in the linked sources so every Worker can find them.

## Intake label

The **intake label** is the GitHub label that selects open issues for this installation. The default is `galere`. [Create it in every project repository](SETUP.md#enter-repository-details) before verifying access. The label must exist even when no issue carries it. The [GitHub Manager](TEAM.md#github-manager) checks all repositories configured for the project. Each eligible issue gets one card in that project.

- For your own issues or issues from the configured bots, apply the label when you are ready. Check issues already carrying it before you start the project.
- For an outside issue, review it and add a comment from your operator account explicitly authorizing work. For example, “I authorize Galère to work on this issue.” The label is still required. **Settings → Project → Outside contributions** can relax the comment requirement. Only allow this for trusted contributors.
- Removing the label after intake leaves the card active. **Park** it to stop work and reserve the issue. Closed issues cannot enter. If you reopen a closed issue with the label, the Manager can restart its closed card with fresh sessions.
- To select a different sequence, add a separate [routing label](PIPELINES.md#route-issues-by-label). If several installations share a repository, check the [peer label rules](SETUP.md#two-installations-on-the-same-repository) before removing labels.

## Create or edit a card

1. Choose **New card**, or open a card and choose **Edit**. A new card can start as soon as the project is active and capacity is available.
2. Enter a recognizable title. Set the pipeline and priority. Use `task` for the main source and distinct names such as `design` for other links. A configured GitHub issue used as the task binds the card to that issue. Keep its original task URL.
3. Select any prerequisites and save. Check the links and next step on the card. Links are locked during a turn and after acceptance.

Manual changes to GitHub cards can be reconciled on the next Manager check. Keep lasting changes in the issue discussion as well. A manual card without a GitHub issue uses local approval controls. It still gives Workers access to the project.

## Priority and dependencies

The **priority** is an integer from −9999 to 9999. Zero is normal. Higher values run first within a project. A prerequisite inherits the highest priority of its open, unheld dependents, even through several dependencies. This is its **effective priority**. Ties use creation order, then card ID. Projects have separate [Worker slots](SCHEDULES.md#worker-slots).

For example, issue 42 adds a feature that needs the API from issue 37. Make sure both issues are eligible. On issue 42, write a comment like this, using the real URL.

> Blocked by https://github.com/acme/widget/issues/37

The Manager can also interpret ordinary language. Check **Prerequisites** on card 42. A card cannot depend on itself, a card in another project or a chain leading back to itself.

Work on 42 can start when 37 reaches approval. This lets the team build a stack of related changes while you review them. A held prerequisite stops progression. The Merger must wait for 37 to close, even if you approved 42 first. Adding a dependency leaves a running Worker alone. Galère checks it at the next transition.

## Understand a card’s status

| Status | What to do |
| --- | --- |
| Ready | Allow time for the scheduler. Check project pause, available slots and [machine limits](SCHEDULES.md#machine-limits) if the wait persists. |
| Running | Open **View log** to follow the work. |
| Waiting on a card | Check the listed prerequisites and any holds. |
| Blocked | Read the reason and answer any linked question at its source. Correct the cause before retrying. |
| Stalled or Invalid pipeline | Inspect **History**. Restore missing Workers or let the [Technician](TEAM.md#technician) investigate. |
| Operator control | Finish the conversation and choose **Return to workflow**. |
| Needs approval | Check the latest work on GitHub and explicitly approve or request changes. |
| Merge queued | Check prerequisites, available slots and the Merger’s run. |
| Verifying | The Manager checks delivery, participating installations and closure. |
| Parked | Choose **Unpark** to allow work again. |
| Closed | Check the final result at its source. The card keeps its history. |

A notice in **Overview** calls for attention. Clearing a notice only dismisses that reminder. Record decisions at their source.

## Approval and delivery

For a GitHub card, follow the links in **Task and results**. Check the target branches, actual changes, tests and review. A PR’s **head** is the latest commit on its source branch. Check that the signed Reviewer assessment covers that commit.

- **Accept code.** Approve every current PR head from the configured operator account, or write a clear issue comment accepting the specific work for closure. For coordinated PRs, name the whole set. Each PR body must include the same full issue URL. Avoid closing keywords such as `Fixes #42` that could close the issue early.
- **Request changes.** Leave a clear comment on GitHub. Name the intended Worker if needed. The Manager can route new operator feedback back to a step. Review the new revision before accepting it.
- **Accept a report.** Read the report and its separate review on the issue. Explicitly accept the report for closure in an issue comment. The card goes to verification without a merge.

**Which revision does your approval cover?** A GitHub PR approval identifies a specific commit. For an issue comment, the Manager interprets your intent and records the reviewed heads it finds when it checks the comment. A commit mentioned in text is not an enforced restriction. Use PR approvals when you need to bind your decision to particular commits.

The Manager checks evidence on subsequent passes. The Merger prepares related changes locally, follows dependency order and can make mechanical integration changes with a recorded explanation. Substantive changes go back for development. Branch rules still apply. The Manager checks what landed before closing. A partial failure across repositories can require follow-up work.

For a **manual card without a GitHub issue**, choose **Authorize delivery** for code or **Accept report** for a report. Check the delivered result and use **Close card** after the prerequisites close.

## Sessions and workspaces

A **session** is a Worker’s Codex conversation. A **turn** is one request and response. The **workspace** contains that Worker’s local checkouts for this card. A Developer and a Reviewer have separate sessions and workspaces. Repeated turns normally reuse each Worker’s own session. Closing the WebApp leaves active runs alone.

A scheduled run starts a fresh session. Previous sessions and scheduled runs can be read from available logs. [Retention limits](SCHEDULES.md#history-and-retention) apply.

## Talk to a Worker

1. Open a card and choose **View log** for the relevant Worker. Reading leaves the workflow running.
2. Choose **Take control** to hold automatic progression. An active turn can finish. Ask your question and select **Queue message**. For example, “Which test covers the empty input case? Explain without changing files.”
3. Keep the project and scheduler active. The message needs a free slot after the current turn. Wait for the answer or choose **Discard message** for a pending question.
4. Choose **Return to workflow**. Closing the session alone keeps the hold. A private conversation does not authorize delivery. Put durable instructions in the issue.

## Retry, park, restart or delete

**Before parking, restarting or deleting**, preserve unpublished work you need. These actions can stop an active run and remove checkouts. None of them undoes GitHub changes.

| Your goal | Action | Result |
| --- | --- | --- |
| Repeat an interrupted step | **Retry step** | Clears the failure count and tries that step again. Fix the cause first. |
| Ask for another pass | **Return to step** | Goes back to that Worker’s first occurrence in this sequence and clears approval. |
| Free disk space and keep the issue reserved | **Park** | Stops work, drops queued messages and removes checkouts. **Unpark** rebuilds clean checkouts on demand and can reuse retained Codex history. |
| Start the card from step one | **Restart card** | Captures the current version of the selected pipeline. Clears approval, holds, messages, session associations and checkouts. Keeps links, prerequisites and history. |
| Release the issue entirely | **Delete** | Removes the card from use, clears dependency links and releases its issue. An open eligible issue may immediately get a new card. Historical statistics retain a deletion marker. |

For a project-wide break, [pause the project](SETUP.md#8-maintenance-and-repair). This lets active work finish.
