# Galère documentation

Galère is a plugin for [Hermes Agent](https://github.com/NousResearch/hermes-agent). You choose GitHub issues. Galère runs development and review with Codex or GitHub Copilot, then waits for your agreement before merging. You follow the work in the Hermes WebApp.

## Start here

- [Install Galère](SETUP.md) — Open the WebApp and check [Prerequisites](SETUP.md#prerequisites).
- [Set up a GitHub App](SETUP.md#2-create-and-install-a-github-app) — Give agents a bot identity and import its private key.
- [Connect your project](SETUP.md#4-connect-an-existing-repository) — Verify access and review what will run.
- [Follow your first issue](FIRST-ISSUE.md) — Give the team a small task, check the review and approve a change.

## Run a project

- [Who does what](TEAM.md) — Understand Staff, Workers, the gateway and your GitHub account.
- [Find your way around the WebApp](WEBAPP.md) — Find a task, act on a notice and see which project a control affects.
- [Talk to Staff in Forum](FORUM.md) — Answer a question, invite someone or follow an escalation.
- [Plan a project](CARDS.md#umbrella-issues) — Set a direction, inspect priorities and decide when to close an objective.
- [Manage cards](CARDS.md) — Check workflow steps and runs, coordinate dependencies, talk to a Worker or restart a task.
- [Review a delivery](SETUP.md#5-follow-the-first-delivery) — Approve code and confirm delivery.
- [Decide what to do with a report](CARDS.md#decide-what-to-do-with-a-report) — Review the Architect’s proposal and change the plan in the original issue discussion.
- [Configure pipelines](PIPELINES.md) — Add a Worker, choose models and set pipeline defaults.
- [Schedules and Stats](SCHEDULES.md) — Control when agents run and investigate delays or costs.
- [Several repositories or Apps](SETUP.md#6-configure-a-larger-project) — Assign bot identities and coordinate branches.

## Maintain an installation

- [Troubleshooting](SETUP.md#9-troubleshooting) — Find a symptom and check what to do next.
- [Back up or restore](SETUP.md#7-back-up-or-restore-configuration) — Keep settings and Worker notes in a private GitHub repository.
- [Updates and repairs](SETUP.md#8-maintenance-and-repair) — Pause work, review local fixes and return to a known version.

## Look up details

- [Configuration](CONFIGURATION.md) — Check project fields, installation defaults and [text selection](CONFIGURATION.md#developer-settings).
- [WebApp, CLI and Staff API](API.md) — Look up requests, results and side effects.
- [Runtime contracts](CONTRACTS.md) — Check card transitions, the Worker protocol, evidence and persistence.
- [Testing and scenarios](TESTING.md) — Reproduce a problem without touching a real repository.
- [Verification and limits](VERIFICATION.md) — Check what was exercised for version 0.7.0 and what still needs a real deployment.

Report problems in [GitHub Issues](https://github.com/milyin/hermes-galere/issues). Include the Galère and Hermes versions, what you tried and what you expected. Remove secrets, private URLs and sensitive log entries first.
