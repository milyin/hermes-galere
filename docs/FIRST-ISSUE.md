# Follow your first issue

Take a one-line documentation change from GitHub to a reviewed pull request (PR). You’ll see who did the work, where to ask for changes and when your approval takes effect.

## Before you start

Use a **trusted test repository** with a README and a branch called `main`. These steps publish a real issue, branch, PR and comments. Approval can merge the change. Model calls can cost money.

1. Create both `galere` and `umbrella` labels in GitHub if needed. Leave `umbrella` off this small task. Check that no other open issues carry it. Use a project with no other automation that automatically merges PRs or closes issues.
2. [Install Galère](SETUP.md) and [connect the repository](SETUP.md#enter-repository-details). Use your own GitHub login as the [operator](TEAM.md#operator), the existing `galere` label and the standard Developer → Reviewer pipeline. When all checks pass, choose **Create project → Keep paused**.
3. Open **Workflow → Team**. Beside **GitHub Manager**, choose **Create profile** if needed, then **Chat**. Ask for a short reply without taking any actions. If the profile cannot reply, [configure its model access](SETUP.md#give-staff-access-to-models) before continuing.
4. Choose **Settings → System → Prerequisites → Check again**. Confirm that each selected tool is ready. [Codex](SETUP.md#how-codex-runs) and [Copilot](SETUP.md#how-copilot-runs) can make changes outside their checkouts with the same access as Hermes.
5. In **Workflow → Schedules**, check that `intake` is on. Keep the optional jobs off for this exercise.

## 1. Give the team one task

On GitHub, create an issue from your operator account. Use **Add a link to the issue tracker** as its title. For the issue body, use this example.

> Add a “Report a problem” link to the end of README.md. Point it to this repository’s GitHub Issues page. Change only README.md. Check the destination and show the result in a pull request. Include this issue’s full URL in the PR body without a closing keyword.

Apply the `galere` label. Back in **Overview**, open the list of labeled issues and check that only your example appears. The project is still paused.

## 2. Start the project

Choose **Overview → Start automation**. Check the repository, branch, operator and any other projects affected. Choose **Enable scheduler and start** or **Start project** if the scheduler is already on. On **Automation started**, choose **Done**. Wait for the gateway to check in.

The [GitHub Manager](TEAM.md#github-manager) checks for work every ten minutes by default. To request a check now, open **Workflow → Schedules**, find `intake` and choose **Run now**. If a check is running, let it finish.

Open **Cards**. Look for one card with a link to your issue. If you [can’t find the card](WEBAPP.md#where-is-my-task), look at **Stats → Runs and skips** for the last Manager run and [check intake](SETUP.md#9-troubleshooting).

## 3. Check the work

Open the card. The [Developer and Reviewer](TEAM.md#workers) work in separate checkouts. **View log** lets you read a Worker’s output while the card continues. A review that requests changes sends work back to development.

When the card reaches **Delivery decision**, open the PR from the card. Check the following on GitHub.

- Only `README.md` changed. The new link opens the correct repository’s Issues page.
- The base is `main`. The PR body links to your issue and the required checks pass.
- The Reviewer checked the current revision. With one shared bot, look for a signed review comment. Satisfy any additional GitHub branch rules before merging.

If the change is wrong, explain what to change in an issue comment from your operator account. Wait for the next Manager check and review the revised work.

## 4. Approve the reviewed change

When you are ready for a **real merge**, approve the current PR on GitHub from your operator account. This ties your approval to the commit you reviewed. If the commit changes before integration, check the change and approve the new revision.

The Manager checks your agreement, the [merge queue](CARDS.md#merge-queues) integrates the PR, and a later Manager check verifies the delivery. Allow time for more than one check. [See how approvals and dependencies interact](CARDS.md#approval-and-delivery).

## 5. Verify the result and pause

Check the link on `main`, the merged PR, the closed issue and the closed card. In **Stats**, inspect the Developer, Reviewer and merge queue runs on the card’s timeline.

Choose **Overview → Pause project** to stop new work. Let any active runs finish. Closing the browser alone leaves the project active. If you want to undo the example, use the repository’s normal revert process. Restarting a card cannot undo a merge.

Next, [ask a Worker about its work](CARDS.md#talk-to-a-worker) or [choose the default task and umbrella pipelines](PIPELINES.md#route-issues-by-label).
