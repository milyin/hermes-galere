# Configuration reference

Galère 0.3.0 stores each project in its own local Git repository. The versioned document is `project.json`. Use **Settings → Project → Edit JSON** to inspect it. **Back to form** validates your edits and updates the draft. **Save to Git** commits and activates the draft. Project, GitHub access and Backup share that draft. Key imports take effect immediately.

## Minimal project

This example uses fictitious public identifiers. Replace them with [verified App details](SETUP.md#review-the-connection). When editing an existing project, preserve its full document. Omitting optional fields can reset them to defaults.

```json
{
  "name": "Widget",
  "operator": "alex",
  "apps": {
    "default": { "id": 123456, "installation": 987654, "slug": "acme-galere" }
  },
  "repositories": [
    { "name": "acme/widget", "branch": "main", "app": "default" }
  ]
}
```

Never include secrets. Use the [key importer](SETUP.md#3-import-the-private-key) for GitHub and the provider’s own sign-in for models. The `template` [read action](API.md#read-actions) returns the expanded, validated project without contacting GitHub.

## Project fields

Keys are case sensitive. Unknown fields are rejected. Keep the serialized project within 2 MB. A **name** used as a map key for an agent, App, step, choice, pipeline, position or schedule starts with an ASCII letter and contains up to 48 ASCII letters, digits, underscores or hyphens. A **label** has 1–50 characters and excludes commas and line breaks. Agent and project prompts allow 32,000 characters, step prompts 65,536 and choice prompts 4,096.

| Field | Type and default | Meaning |
| --- | --- | --- |
| `version` | Integer `3` | Galère converts earlier projects once and commits the result to project Git. See [Upgrading](#upgrading). |
| `name` | Required string | Display name, 1–100 characters. |
| `operator` | Required string | Personal GitHub username without `@`. |
| `label` | Label, `galere` | [Intake label](CARDS.md#intake-label) on open issues. |
| `slots` | Integer, `1` | 1–128 simultaneous Worker invocations in this project. |
| `external_issues` | `authorize` or `allow` | Defaults to requiring operator authorization for outside issues. |
| `instructions` | Prompt, empty | Guidance shared by Workers. |
| `apps` | Required map | 1–100 named App registrations and installations. |
| `repositories` | Required list | 1–50 distinct work repositories. |
| `workers` | Map of 1–100 Workers | Defaults to Developer, Reviewer, Merger and Architect. |
| `staff` | Map of two profiles | `GitHubManager` and `ProjectManager`. |
| `pipelines` | Map of 1–64 pipelines | The defaults are `develop`, `report` and `umbrella`. See [Pipelines](PIPELINES.md). |
| `steps` | Map of up to 4,096 Worker steps | Reusable definitions for card work. Each sets a Worker, prompt and choices. |
| `choice_presets` | Map of up to 128 choices, empty | Optional starting text and required fields for new choices. Copies remain independent. |
| `loop_limit` | Integer, `3` | Allow 1–100 visits to the same position before [pausing a loop](PIPELINES.md#stop-repeated-work). |
| `umbrella_pipeline` | Name, `umbrella` | The GitHub adapter uses this pipeline for [umbrella issues](CARDS.md#umbrella-issues). |
| `default_pipeline` | Name, `develop` | Used if no route matches. |
| `routes` | Label to pipeline map, empty | The reserved `umbrella` label selects the configured objective pipeline first. First matching label wins for ordinary tasks. Keep rule order when editing. |
| `schedules` | Name to job map | Defaults to `intake` and `plan`, both enabled. |
| `peers` | Label to target branch map, empty | [Other installations](SETUP.md#two-installations-on-the-same-repository) participating in closure. Use different labels. |
| `backup` | Object or `null` | Optional [GitHub configuration backup](SETUP.md#7-back-up-or-restore-configuration). |

## Repositories and identities

An App entry requires positive integer `id` and `installation` values and a `slug` string, the part after `github.com/apps/`. The App alias is local to the project. Separate installations under different owners can use the same App key.

A repository requires `name` in `owner/repository` form. Its `branch` defaults to `main` and its `app` alias defaults to `default`. Optional `identities` maps agent names to App aliases. A repository’s mapping overrides the Worker’s `app`, which overrides the repository default. Each referenced alias must exist.

A backup uses the same fields. Its `branch` is the base to merge from. Its additional `backup` field names the branch to push to and defaults to `galere/active`. The two branches must differ. Use a private, dedicated repository.

## Agents and jobs

| Object | Fields |
| --- | --- |
| All agents | `model` defaults to the harness or profile default. `prompt` defaults to empty. `effort` accepts `none`, `minimal`, `low`, `medium`, `high` or `xhigh` and defaults to `high`. Check actual model support. |
| Staff | `provider` defaults to the Hermes profile’s provider. Staff names are reserved. |
| Worker | `harness` is `codex`. `role` is `Developer`, `Reviewer`, `Merger`, `Architect` or `Custom`. New definitions default to `Custom`. `app` is an alias or `null`. |
| Pipeline | `input` is `task` by default, `objective` for an umbrella, or `report` for a handoff. `entry` names the first step. `states` holds 1–64 named steps with outcomes in `on`. [Edit steps and results](PIPELINES.md). |
| Project job | Required `agent` identifies a Worker other than a Merger, or `GitHubManager`. Required `cron` uses [five numeric UTC fields](SCHEDULES.md#set-a-schedule). `prompt` defaults to empty. `enabled` defaults to `true`. `assignment` selects `routine` or `plan`. If omitted on an Architect job, it defaults to `plan`. For `plan`, `on_idle` and `on_evidence` enable additional triggers. Both default to true. |

### Step and placement

The editor keeps instructions and routing in separate parts of `project.json`. This example shows a shortened `steps.develop`. Keep `{{choices}}` once in the prompt. Write `\{{choices}}` to show that text literally in an example. Each of the 1–64 choices needs a prompt. Its optional `require` list can include `reason` and named links such as `links.report`.

```json
{
  "worker": "Developer",
  "prompt": "Implement the task or publish findings. {{choices}}",
  "choices": {
    "ready": { "prompt": "Publish a tested delivery." },
    "report": { "prompt": "Publish a signed investigation on the task.", "require": ["links.report"] },
    "blocked": { "prompt": "Explain what prevents progress.", "require": ["reason"] }
  }
}
```

The corresponding position at `pipelines.develop.states.develop` names the reusable step. The `on` keys must match its choices. Each destination has just one instruction.

```json
{
  "step": "develop",
  "on": {
    "ready": { "to": "check_delivery" },
    "report": { "to": "check_report" },
    "blocked": { "wait": "resolution" }
  }
}
```

The `check_report` position is a [built-in operation](CONTRACTS.md#built-in-operations). Its `verified` outcome transfers the card to `report`. Positions can specify `stackable` and `requires_closed`. Built-in positions use `operation` or `wait` instead of `step`. A check can add input requirements for this placement, such as a delivery link for a GitHub task.

To change an outcome or its required fields while a step is in use, [clone the step](PIPELINES.md#edit-a-worker-step) and select the new definition in the diagram. To delete a definition, save the pipelines without it first. To rename a pipeline that has open cards, use the diagram so Galère can update their next starting point. Git sync rejects an ambiguous removal and leaves the previous settings active.

### Upgrading

On upgrade Galère converts inline instructions and result descriptions into Worker steps. Identical definitions may be shared. Unused custom results remain available as choice presets. Publication checks become visible positions. `standard` becomes `develop` and `Report` becomes `report` unless the destination name is already in use. In that case both definitions keep their names.

Open cards with a captured graph keep the original steps and names until restart. Cards without a captured graph use the new settings at first dispatch. Review the [pipeline guide](PIPELINES.md) before restarting a card with existing publications.

## Installation settings

These settings apply across projects and stay on this installation. Edit them in **Settings → Installation** or use the [settings action](API.md#connections-and-configuration). Limits use integers. MiB means 1,048,576 bytes.

| Key | Default | Meaning |
| --- | --- | --- |
| `memory_mib` | 1024 | Minimum available memory in MiB, 0 or greater. |
| `disk_mib` | 2048 | Minimum free disk space in MiB, 0 or greater. |
| `cpu_percent` | 95 | Wait at or above this percentage, 1–100. Zero disables the CPU check. |
| `retries` | 2 | Resends for a missing or invalid reply, 0–10. |
| `run_minutes` | 50 | Turn timeout, 1–1440 minutes. |
| `miss_limit` | 6 | Misses that trigger repair, at least 2. |
| `miss_minutes` | 60 | Window for counting misses, at least 1 minute. |
| `detail_days` | 30 | Maximum age for log and resource details, 1–3650 days. |
| `detail_mib` | 512 | Shared space budget for details, at least 1 MiB. |
| `staff` | Shared profiles | `Technician` and `RepairService`. The latter starts at `xhigh` effort. |
| `technician` | Disabled | Technician job with `cron` set to `*/15 * * * *`. |

## Developer settings

**Allow text selection** lets you select and copy text on Galère pages. Open **Galère → Settings → Developer settings** or **Hermes Settings → Plugins → Galère**. To keep an open form, press **Ctrl+K** or **⌘K** in Hermes and choose **Toggle Galère text selection**. The choice applies to Galère projects in this browser. Check selected text for sensitive information before sharing it.
