# Configure the team and pipelines

A **pipeline** is the ordered list of Workers assigned to a card, plus the Merger for approved code. Start with `standard`, which runs Developer → Reviewer and waits for your approval. To add an extra test only for some issues, create a second pipeline and select it with a label.

When a Developer returns only a [report](CARDS.md#decide-what-to-do-with-a-report) on a GitHub issue, Galère sends it directly to the Architect named in the planning pipeline. This skips any remaining code steps. The Architect reviews the report, discusses the plan with you on the issue and applies the final decision. This branch is part of every Developer step. If a PR accompanies the report, the configured sequence continues.

## Choose a model and instructions

Open **Team → Edit** beside the agent you want to configure. Changes apply on the next turn. Project settings go into the project’s local Git history. Changes to **Installation Staff** apply across all projects.

- **Role** selects a Worker’s base instructions and how Galère interprets its result. The name identifies that particular Worker in pipelines, schedules and memory.
- **Harness** runs a Worker. Use Codex CLI. For a Staff profile, set its **Hermes provider** if you need to override the profile default.
- **Model** accepts a model ID available to that account. Leave it empty to use the Codex or Hermes profile default. Choose a supported **Reasoning** effort. Higher effort may increase cost and run time.
- **Prompt override** adds instructions to this agent’s base prompt. Keep tasks in issues. Leave the Worker’s [result format](CONTRACTS.md#worker-protocol) intact.
- A Worker can use its own [GitHub App](SETUP.md#several-repositories-or-apps). A repository’s assignment for that agent takes precedence.

When Codex cannot use a model, open the run log to check which model was selected. Correct the ID in **Team** or clear it for the default. Choose **Retry step** on the affected card. Galère catches consecutive dots in numeric versions before saving. Only the provider can confirm account access for a specific model.

Use **Settings → Project → Project instructions** for guidance shared by Workers, such as a test command or a coding convention. Use **Scheduled prompt** for one recurring job. Keep credentials and private keys out of all prompts.

For help choosing settings, open **Team → Project Manager → Chat**. Ask for a proposal, for example “Review recent retries and suggest changes to the Reviewer instructions. Leave settings unchanged.” Check the resulting configuration after requesting an edit.

## Add a testing step

Suppose a few issues need performance measurements before review. Confirm that your repository has a repeatable, safe benchmark and enough machine capacity. A test Worker can run alongside other work.

1. Choose **Team → Add Worker**. Name it `Tester`. Choose **Custom**, leave the model blank to use the Codex default and choose an effort supported by that model.
2. In **Prompt override**, specify the test and where to publish evidence. For example, “Run the benchmark described in CONTRIBUTING.md on the proposed change. Post the comparison on the PR. Keep all existing links. Request changes if the documented limit is exceeded.” Choose **Save changes**.
3. Choose **Pipelines → New pipeline** and name it `measured`. The editor copies the default sequence. Choose **Add step**, select `Tester` and use **Move up** to put it between Developer and Reviewer.
4. Keep **Merger after approval** set to `Merger`. Choose **Save changes** and verify the order. The Tester receives links and its own checkout. It needs to fetch the proposed revision from the linked PR.

A Reviewer explicitly approves its step. A request for changes sends the card back to the first Developer step, or the first step if there is no Developer. For independent review, keep a Reviewer in every pipeline that needs one.

## Route issues by label

In **Pipelines → Issue routing**, choose **Add rule**. Enter `performance` and select `measured`. Keep `standard` as **Default pipeline**. Choose **Save routing**.

For a long-running goal, [use an umbrella issue](CARDS.md#umbrella-issues). The reserved label `umbrella` always selects the tracking pipeline ahead of custom rules. In **Pipelines → planning → Edit**, select the Architect who owns planning and the QA Worker who checks the integrated result. Enable a matching Architect job in **Schedules**. The first step runs across the project in a single planning pass. The second runs for a particular objective when it is ready.

Apply both the [intake label](CARDS.md#intake-label) and `performance` to a new issue before the Manager scans it. The intake label selects the project. The first matching routing rule selects the pipeline. Without a match, Galère uses the default. Check the pipeline on the resulting card.

To reverse this change, remove the routing rule and save. This changes future selections. Existing cards keep their assigned pipeline.

## Change a running pipeline

A card captures the ordered Worker names and the Merger when it first starts. This copy is its **snapshot**. Changing the pipeline definition leaves that sequence in place. Each invocation still picks up the named Worker’s current settings.

- To use a different sequence for a card that has already started, edit the card’s pipeline, preserve unpublished work, then choose [Restart card](CARDS.md#retry-park-restart-or-delete). This resets sessions and approval.
- Before deleting a Worker, check its schedules, repository identities, pipelines and cards already in progress. A missing Worker can leave a captured sequence invalid. Restore the Worker or let the Technician repair the card.

## Worker memory

Open **Team → Memory** for a Worker. Review its notes, correct outdated advice and choose **Save to Git**. For example, keep a reusable note about an integration test that needs a local service. Put requirements specific to one issue in that issue.

Each named Worker in each project has a separate `memory/<Worker>.md` file. A Worker can add notes with its result. Only the last 12,000 characters enter work prompts. The file can hold up to 256 KB. Shorten it to keep important facts in view. Notes enter the project’s Git history and [optional backup](SETUP.md#7-back-up-or-restore-configuration). Editing the current file does not erase older commits.

[Staff](TEAM.md#staff) use Hermes profile memory. A Worker’s notes are separate from its [per-card Codex session](CARDS.md#sessions-and-workspaces).
