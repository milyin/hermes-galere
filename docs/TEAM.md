# Who does what in Galère?

You give Galère work through GitHub issues. Two kinds of agent take it from there. **Staff** run the workflow in Hermes. **Workers** use Codex, GitHub Copilot or [local Ollama](SETUP.md#how-ollama-runs) to do the work in your repositories. You pick the tool for each Worker. You decide whether to accept the result.

## Accounts at a glance

| To do this | Use this account | How to check it |
| --- | --- | --- |
| Give instructions and approve work | Your personal GitHub account, the **operator** | Compare your GitHub username with **Projects → project name → Settings → General → Operator account**. |
| Publish issues, commits, reviews and pull requests as a bot | A **GitHub App** you install on selected repositories | Choose **Check App** during setup and **Verify access** for the selected repository. Check the returned bot name. |
| Run Staff | Model access for the managed Hermes profiles | Check chat in the default Hermes profile, then [test the Staff profiles](SETUP.md#give-staff-access-to-models). |
| Run Workers | Access to each selected harness | As the user running Hermes, check `hermes galere-local --list` for Ollama or sign in with `codex login` or `copilot login` as needed. In **Settings → System → [Prerequisites](SETUP.md#prerequisites)** choose **Check again**. |

Hermes chat, the coding tools and the GitHub App have separate credentials. For example, signing in to Copilot lets a Worker call a model. The App identifies its pull requests on GitHub.

## Gateway

The **gateway** is the Hermes process that runs Galère in the background. The computer running that process is the gateway machine. Its **gateway user** is the operating system account running the process. Install Git, GitHub CLI (`gh`) and your chosen coding tools and sign in **there**, even if you open the WebApp on a different device.

The default Hermes profile owns the installation, scheduler, keys and local card data. A profile is a separate Hermes agent with its own settings and memory. Use the default profile to [set up the gateway](SETUP.md#check-gateway-tools) and import keys.

## Operator

The operator is the person whose GitHub username you enter for a project. Use that account to assign issues, authorize outside contributions, request changes and approve a delivery on GitHub. Anyone with access to the authenticated Hermes WebApp can operate the local controls. Protect that access separately.

The operator supplies direction and constraints. The Architect translates them into goals, priorities and ordered work. A review posted by a bot is evidence about the change. Only your agreement authorizes delivery in the [standard workflow](SETUP.md#5-follow-the-first-delivery).

## GitHub App

A GitHub App gives the team a bot identity, such as `acme-galere[bot]`. It keeps automated publications distinct from your instructions. One App can serve all roles. Galère supplies short-lived tokens to Git and `gh` for the relevant repositories. You do not need to run `gh auth login` for Galère.

The **App ID** identifies the bot registration. An **installation** grants it permissions on repositories belonging to one owner. The downloaded **private key** (`.pem`) lets the gateway request tokens for that App. [Register and install the App](SETUP.md#register-the-bot) or [connect an existing App](SETUP.md#use-an-existing-app).

## Staff

Staff are Hermes profiles with access to the terminal and Galère’s administrative tools. Galère creates them when you start automation, or you can create project profiles in **Workflow → Team** and shared profiles in **Settings → Services**. Use **New topic** beside a profile to start a shared [Forum discussion](FORUM.md). Use **Chat** for a direct Hermes conversation, including checking model access before enabling automation.

### GitHub Manager

One per project. Checks the project’s repositories, turns eligible issues into cards, reconciles dependencies, routes your replies, verifies your approval and checks the result before closing the issue. This profile handles administration. Workers decide how to implement, review and integrate changes. The Manager asks you about discrepancies in a card-linked Forum topic.

### Project Manager

One per project. Helps you adjust the team, prompts, schedules and pipelines through chat or Forum. Ask for a proposal or explicitly request a change. It has no scheduled job. Asking it to apply an intake label can start work.

### Technician

Shared by all projects. Investigates stalled work and broken pipelines. The Technician can add prerequisites reported by a blocked Worker so the same step resumes when they are satisfied. It can stop an unresponsive run, repair an invalid pipeline and mention `@RepairService` in Forum with a description of a problem it cannot resolve. You can also enable periodic checks in **Settings → System**.

### Repair Service

Shared by all projects. It can test and save corrections to **Project** and **Workflow** with the same editing permissions as the operator, including [merge checks and generators](CONFIGURATION.md#merge-checks-and-generated-files). It records the fix in project Git and reports the revision, test and rollback instructions in Forum. A project repair needs no separate approval.

Repair Service can apply an exact local state change after your authorization in Forum and tests code repairs in separate Git checkouts. It can install local Galère fixes automatically. After an update it closes covered repairs, retests and adapts confirmed regressions and postpones uncertain fixes until another incident. Publishing a Galère issue and pull request requires your confirmation. For Hermes Agent defects, you can separately [authorize an upstream pull request](SETUP.md#publish-a-hermes-repair) in Forum. You can also ask this profile to [suggest a template conflict resolution](CONFIGURATION.md#merge-a-template-update). That request produces text for review without installing a patch or saving configuration. [Inspect a repair and plan a rollback](SETUP.md#review-a-local-repair).

## Workers

Workers are named coding agents. Galère starts the Worker’s chosen harness and passes links to the issue and relevant material. A Worker reads the sources, works in its own local checkout and uses regular project tools such as Git, `gh` and your test commands. It returns a result and links. Galère updates the card.

| Worker | What it does | When it runs by default |
| --- | --- | --- |
| Developer | Implements and tests the requested change. Opens a pull request (PR) or publishes a report. | First step of `develop` |
| Reviewer | Checks a proposed delivery in its own local checkout. Before accepting, clears temporary files across [all Workers on the card](CONFIGURATION.md#project-scratch-directory) and preserves unpublished work. On an umbrella, independently tests the integrated goal and challenges the Architect’s decision, including for a whole release. | After proposed code or an Architect’s completion assessment |
| Architect | Maintains [umbrella issues](CARDS.md#umbrella-issues), ranks goals, checks for regressions and partial merges, assesses completed task lists and [discusses reports with you](CARDS.md#decide-what-to-do-with-a-report). | On reports, on individual goals and in a daily project-wide review with optional earlier checks |

![Workflow Team lists Developer, Reviewer and Architect as the default Workers.](images/team.png)

### Blocking findings during delivery review

The operator, an Architect-role Worker, or a Worker assigned to a planning schedule can flag a finding in a conversation comment on the task or one of its current PRs. Put `Blocking finding <full PR URL> <full head SHA>` on its own line and explain the impact and reproduction. The Worker posts with their configured repository App and signs with their turn attribution. Use one declaration line per affected head, outside any quotes, code examples or collapsible logs.

Before accepting, the Reviewer reads the latest finding and records its disposition in the signed review of the affected PR. Put `Finding addressed <finding permalink> — <explanation>` on its own line. If the finding requires a change, decline and link to it. Galère checks that the signed disposition was published after the latest edit before requesting the operator's decision. The publishing turn's recorded App can authenticate an earlier finding after an App change. A declaration against a previous head expires when the head changes. Ordinary discussion and quoted declarations stay available for the Reviewer to read. The operator still makes the final decision.

When a second finding arrives on the same PR and head, the Reviewer can answer it in a new receipt. Galère still checks the earlier signed disposition against the live discussion. An unchanged finding with an intact disposition stays resolved. Galère uses the timestamp captured when it authenticated the receipt. Restoring the receipt’s original text keeps that timestamp. For older receipts, Galère uses the creation or submission time. Editing the finding or withdrawing its disposition requires fresh review evidence.

On a retry or reopened review, the saved feedback prompt receives the finding permalink, the affected PR and the `disposition_prefix` to copy before the explanation. That data is available to cards using earlier workflows with generic review instructions. To show the format at the first review too, open **Workflow → Operations**, select the delivery review operation, and append the disposition sentence above to its accepting choice. Keep the existing choice wording and save the workflow. New cards capture the edited instructions. [Review installed template changes](CONFIGURATION.md#merge-a-template-update) and [see how active cards keep their captured workflow](PIPELINES.md#change-a-running-pipeline).

After approval, the [merge queue](CARDS.md#merge-queues) runs Git and configured checks. It uses no Worker slot, session or model. The Developer handles conflicts that require a decision.

A **harness** is the program Galère uses to start and resume a Worker. In [Workflow → Team](PIPELINES.md#choose-a-model-and-instructions), you could choose Codex CLI for Developer and GitHub Copilot CLI for Reviewer. Each keeps a separate conversation on the same card. A **model** is the AI that program calls. **Reasoning effort** is a request to that model for how much reasoning to use. Check model support before overriding the default.

Ollama Workers start read-only. They can summarize text and the last five commit subjects from each of the first eight checkouts. Their dialogue uses recent redacted session logs and has no interactive CLI to resume. See [local setup and permissions](SETUP.md#how-ollama-runs).

A Worker keeps a [session and local checkouts](CARDS.md#sessions-and-card-scratch-directories) for each active card. A scheduled Worker starts a new session each time. [Worker memory](PIPELINES.md#worker-memory) carries notes between tasks in the same project.

## What runs with your permissions

Use trusted repositories and protect the gateway account. All Staff can run terminal commands under Hermes policy. On a local terminal, this can include host files and the network. Workers with shell access can run commands without asking, use the network and change any file the Hermes account can change, including files outside their checkouts. Galère requests full access for its [Codex](SETUP.md#how-codex-runs) and [Copilot](SETUP.md#how-copilot-runs) sessions. Workers publish through the App. Limit the App’s permissions and keep branch protections in place. Hermes and the coding tools can incur charges while the WebApp is closed.

[Prepare the accounts](SETUP.md#check-gateway-tools) or [follow one issue through the team](FIRST-ISSUE.md).
