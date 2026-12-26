# Galère

**English** · [Français](README.fr.md) · [Русский](README.ru.md)

**An autonomous development team for [Hermes Agent](https://github.com/NousResearch/hermes-agent).** Give Galère an existing repository, a target branch and a goal. The Architect orders work across [umbrella issues](docs/CARDS.md#umbrella-issues), checks progress against the integrated project and opens follow-up tasks. You approve delivery and decide when each objective is complete.

[Home page](https://milyin.github.io/hermes-galere/) · [Documentation](https://milyin.github.io/hermes-galere/docs/) · [Set up a repository](docs/SETUP.md) · [Your first issue](docs/FIRST-ISSUE.md) · [Verification and limits](docs/VERIFICATION.md)

## Install

Galère 0.9.0 uses the native Hermes plugin installer and the Hermes WebApp. It targets Linux and macOS with **Hermes 1.0.5 or later**, Git, GitHub CLI (`gh`) and **Codex CLI, GitHub Copilot CLI or [local Ollama](docs/SETUP.md#how-ollama-runs)**. Linux has been exercised in WSL2. macOS verification is pending. This is a source release candidate. Catalog review is separate.

Use the default Hermes profile to install Galère directly from GitHub and open the WebApp.

```sh
hermes plugins install milyin/hermes-galere --enable
hermes webapp
```

Open **Galère** in the WebApp. If the sidebar entry is missing, turn on **Hermes Market → Galère → Desktop**. This switch also controls the browser version.

**Already installed?** In the default profile, open **Settings → Updates → Check for updates** or run `hermes plugins update galere`. Both use Hermes’ installer. Running turns can finish. Repair Service automatically [rechecks local fixes](docs/SETUP.md#review-a-local-repair) on the new release. Reload the tab to see the new interface. Use `hermes galere-check` to verify it. See [how to verify an update](docs/SETUP.md#verify-an-update) if the checks stay blank or Hermes reports an unknown command.

1. Check [Prerequisites](docs/SETUP.md#prerequisites). Install Git and `gh`. Set up [local Ollama](docs/SETUP.md#how-ollama-runs) or sign in to [Codex](docs/SETUP.md#how-codex-runs) or [Copilot](docs/SETUP.md#how-copilot-runs) as the user running Hermes. Choose **Check again** after a change.
2. Choose **Set up GitHub App**. The App publishes as a bot so you can approve from your own account. Use the [prefilled GitHub form](docs/SETUP.md#register-the-bot) or an existing App. Enter its numeric **App ID** and install it on the repository.
3. Use **Import .pem** to save the private key in Hermes, then **Check App**. You can also [import from a terminal](docs/SETUP.md#import-from-a-terminal-instead). If an App is already ready, skip to the next step.
4. Prepare two GitHub labels in each repository, an intake label such as `galere` and the required `umbrella` label. Choose **Connect a project**. Enter the repository URL, your GitHub login, target branch and issue label. Select the App and choose **Verify access → Create project → Keep paused**.
5. Review the team, schedules and labeled issues. When ready, choose **Overview → Start automation** and [follow a small first delivery](docs/SETUP.md#5-follow-the-first-delivery). Use **Logs** to [trace each operation](docs/SCHEDULES.md#diagnostic-log).

For a long-term goal, put **both** labels on the issue. Find it under **Overview → Project direction**. Daily planning and new evidence keep the plan current. When the last subtask closes, the Architect checks the original goal. The Reviewer independently tests the integrated result before you decide on closure. For an ordinary task use just the intake label.

In [**Workflow**](docs/PIPELINES.md), use [**Operations**](docs/PIPELINES.md#edit-a-worker-step) to choose a Worker and write its prompt and reply options. Switch to **Pipelines** to connect steps and choose what happens next. `develop` handles deliveries, `report` handles investigations and `umbrella` handles goals. You can [route selected changes to a Tester](docs/PIPELINES.md#add-a-testing-step) and try a sample reply without running a Worker.

**Workflow → workflow.yaml** lets you reuse the team, operations, pipelines and schedules across projects. **Projects → project name → Settings → project.yaml** holds repositories, identities and project limits. Both files share the [visual and YAML editors](docs/CONFIGURATION.md). Check **Stats → Runs and skips** for each turn or skipped start.

Open [**Forum**](docs/FORUM.md) to ask [Staff](docs/TEAM.md#staff) about a card or answer a question from the GitHub Manager. Mention `@Technician` to request help with a stalled run. **Stats** shows when agents worked and what they used. Delivery approvals stay on GitHub.

## Run a local task

With Galère enabled and an [Ollama model installed](docs/SETUP.md#how-ollama-runs), use a Worker without setting up GitHub, Staff or the scheduler.

```sh
hermes galere-local --list
hermes galere-local "List the failed tests only. Login passed. Export failed. Billing failed."
{ printf 'Summarize these changes in two bullets.\n'; git log -5 --format='%h %s'; } | hermes galere-local
```

Check the last task with `hermes galere-local --status`. Use `hermes galere-local --cancel` to stop the active one.

Choose **Ollama** for individual [project Workers](docs/PIPELINES.md#choose-a-model-and-instructions) in **Workflow → Team**. The Ollama harness runs inference locally. Other Workers and Hermes Staff keep their own providers and may incur charges.

## What happens to an issue

Suppose you label an issue asking for a way to correct a mistyped model name during setup without losing your earlier answers.

1. The **GitHub Manager** creates a card linked to the issue. Galère captures the selected pipeline at first dispatch.
2. The **Developer** reproduces the problem, fixes the installer and opens a signed PR with test results.
3. The **Reviewer** checks that exact revision in a separate local checkout. They deliberately mistype the model name, correct it and check the earlier answers. A failed check sends the card back to the Developer.
4. You approve the PR or explicitly accept the work in the issue. The [merge queue](docs/CARDS.md#merge-queues) checks the approved changes together and integrates them in order without calling a model. The Manager verifies delivery before closing the issue.

If the Developer finishes without a PR and returns `report`, the same card moves to `report`. The **Architect** reviews it and proposes a course of action on the original issue. [Reply there](docs/CARDS.md#decide-what-to-do-with-a-report) to revise or approve the plan. After approval, the Architect records the decision in the relevant umbrellas and closes the investigation.

**Mix coding tools in one project.** In **Workflow → Team**, edit the Reviewer, set **Harness** to **Copilot** and choose **Load Copilot models**. Choose a model and reasoning level, then **Apply to draft → Save changes**. The Developer can stay on Codex. [See how settings apply to waiting and started cards](docs/PIPELINES.md#choose-a-model-and-instructions).

To [talk directly to the Worker in its CLI](docs/CARDS.md#connect-in-a-terminal), open the card and choose **Sessions and runs ↓ → Copy command** beside the Worker. Run it on the Hermes host. Exiting the CLI keeps the card on hold until you choose **Return to workflow**.

**Stats** aligns card and schedule timelines with slot use and machine health. The **Technician** handles stalled work and calls the **Repair Service** for problems it cannot fix.

![Galère Overview in Hermes with a simulated project](docs/images/overview.png)

[Setup, cards and timeline screenshots](docs/CATALOG.md#webapp-gallery) use a synthetic project.

## What you authorize

- Galère builds on [Hermes Kanban Workflow](https://github.com/milyin/hermes-kanban-workflow) and stores its own cards. Hermes profiles administer the process. Workers receive links and use Git, `gh` and project tools directly. Requirements, technical discussions and deliveries live in the linked sources.
- Starting automation provisions managed Hermes profiles, registers one recurring Hermes cron script and launches per-invocation processes. Closing the browser leaves them running. A Worker can outlive a gateway restart. Model calls may cost money.
- Galère runs [Codex](docs/SETUP.md#how-codex-runs) and [Copilot](docs/SETUP.md#how-copilot-runs) with the Hermes account’s full file and network access. Neither asks for command approvals. Enabling **Allow shell commands** gives an Ollama project Worker the same access. Use trusted repositories, limit the App's access and review your branch protections. Agents can publish issues, comments, reviews, commits and PRs. Approved work can be merged and closed.
- Hermes stores the imported key in the default profile's secrets. Galère never saves the file path. It uses the key to request short-lived GitHub tokens scoped to the selected repositories. It calls GitHub, launches Hermes and each configured CLI, and uses the model providers you configure. It reads profile settings through Hermes, checks its pause state, provisions profiles and a cron script, reads machine and process statistics, and copies plugin source into isolated local repair candidates. Repair Service can automatically install locally tested Galère patches. Sharing one on GitHub requires separate operator confirmation.
- Local plugin data includes administrative history and bounded session logs. By default, it also contains the [project scratch directory](docs/CONFIGURATION.md#project-scratch-directory). Project configuration and Worker memory are committed to a separate Git history. Optional remote sync publishes that history and merges changes from a configured base branch. Use a private, trusted configuration repository. Galère sends no telemetry.

See [Design](DESIGN.md), [WebApp and Staff API](docs/API.md), [Contracts](docs/CONTRACTS.md), [Testing](docs/TESTING.md), [Usability](docs/USABILITY.md), [Catalog preparation](docs/CATALOG.md) and [Building the site](docs/SITE.md).

## Why Galère?

In French, a *galère* is a ship powered by oars. It’s also what you call a hassle, like having to repeat an entire setup because of one typo. Russian-speaking developers jokingly call a contract software shop a *галера*.

*Laissez Galère gérer.* Let Galère handle it.
