# Configuration reference

Galère stores two files in each project’s private Git history. The visual editors and the YAML tabs edit the **same files**. You can use either editor, switch between them, and review the result before saving.

| To change | Open | File |
| --- | --- | --- |
| The people and agents assigned to work, instructions, replies, routing or timers | **Workflow** → Team, Operations, Pipelines or Schedules | [workflow.yaml](#workflow-fields) |
| The project name, repositories, operator, intake label, capacity, identity assignments or backup | Project **Settings** → General, GitHub access or Backup | [project.yaml](#project-fields) |
| The shared scheduler, Technician, Repair Service, limits or log retention | **Settings → System** and **Settings → Services** | [Installation settings](#installation-settings) on this machine |
| The installed plugin and the templates available to projects | **Settings → Updates** | [Update Galère](SETUP.md#verify-an-update) and [review each project](#merge-a-template-update) |
| Text selection on all Galère pages | **Settings** | [Developer settings](#developer-settings) in this browser |

## Edit and save

1. Choose a name under **Projects**. Open the **Workflow** or **Settings** tab. A change stays in that editor’s draft until you save. In a team or schedule form, choose **Apply to draft** first.
2. Select **workflow.yaml** or **project.yaml** to inspect the text. **Go to section** finds a group of settings. **Wrap long lines** lets you read prompts without scrolling sideways. **Compare** shows edits since the last save and changes in the installed template. Expand the comparison to see every difference from the template.
3. Edit the text or return to a visual tab. **Validate** checks both files, including references between them. Selecting a visual tab also validates the draft. If a check fails, use **Go to line** when available, correct the field and validate again.
4. Choose **Save changes**. Galère checks permissions when access has changed, commits the files together and activates the new revision. **Undo**, **Redo** and **Discard** affect unsaved changes. If another editor saved first, copy your draft before choosing **Reload**.

A Worker rename can also change `project.yaml` if it updates an identity assignment. The save bar lists both files in that case. Key imports and saved [Worker notes](PIPELINES.md#worker-memory) take effect independently.

[![Workflow editor showing the same team, operations and schedules as YAML](images/workflow-yaml.png)](images/workflow-yaml.png)

## Reuse a workflow

Open **Workflow → workflow.yaml** in the source project and choose **Copy YAML**. You can also start with the [installed workflow template](../galere/templates/workflow.yaml). Only use workflows you trust. The prompts direct agents with access to the project.

- **New project**. Connect the repository and [verify access](SETUP.md#review-the-connection). On the review page, select **Use an existing workflow.yaml**. Paste the text or choose the file. Select **Validate workflow**, check the default pipeline and the number of enabled schedules, then choose **Create project**. Review the team and routes while the project is paused. The chosen file defines the workflow from the first commit.
- **Existing project**. Replace the text in **Workflow → workflow.yaml**. Validate the draft, compare it with the saved version, then save. The same [rules for operations in use](PIPELINES.md) apply as in the visual editor. The receiving project keeps its own operator, repositories, credentials, intake label and Worker notes.

To use an identity override, keep the corresponding Worker name in the workflow or remove its override in **Projects → project name → Settings → General** before replacing the workflow. The same applies to a repository-specific assignment. Review prompts you wrote for project-specific details before sharing them.

## Merge a template update

After an installation update, reload Galère and open **Settings → Updates → Project templates**. Each **Review** label identifies a file whose installed template differs from its last accepted base. **Template bases current** means both bases match. A project can still have local customizations. Expand **Prompts and definitions that differ** to see how its saved workflow differs from the installation, including local additions and removals. Choose **workflow.yaml** or **project.yaml** on that row to open the corresponding editor for that project.

You can also open **Workflow** from a project. A notice lists the supplied prompts, operations and pipelines that changed since the last accepted template. It flags entries also edited in your saved workflow. Choose **Review workflow update** to open **workflow.yaml**. Checking for updates leaves project Git and active cards unchanged. To adopt a change, open the relevant YAML tab and choose **Compare**. Each file has its own **Base**, the last accepted template. **Installed template** identifies the version available on this machine.

1. Choose **Merge**. Galère runs `git merge-file` on your current draft, its base and the installed template. You can include unsaved edits. Your running project continues to use the saved files.
2. Galère applies clean updates automatically to the draft. Review the result. If both sides changed the same lines, choose **Accept ours** for the project text or **Accept theirs** for the incoming text in each block. When Git combines separate edits to the same prompt, operation or pipeline without a conflict, Galère also offers the combined block for review in standard block-style YAML. You can also edit the lines directly. Remove all three marker lines in each block.
3. For assistance, choose **Ask Repair Service** before editing the conflict blocks. Confirm to send the draft, base and installed template with the conflicts to the configured model. For a large workflow, Galère sends the two sets of changes as unified diffs against the base. The base and marked conflict blocks stay intact. If the case still exceeds 250,000 characters, resolve it in YAML. Asking for a proposal requires the shared scheduler and a managed Repair Service profile in **Settings → Services**. Model charges may apply. **View run log** shows progress. Inspect **Review proposed YAML**, then choose **Use proposal in draft** or **Dismiss proposal**.
4. Choose **Validate** and **Compare**. **Undo merge** restores the pre-merge draft. **Save changes** commits your chosen text and advances only this file’s template base. Galère blocks saving while markers remain or either file is invalid.

For example, to keep a project’s two Worker slots after the default increases to three, retain the `slots: 2` line and remove the rest of this block.

```text
  <<<<<<< Project
  slots: 2
  =======
  slots: 3
  >>>>>>> Installed Galère
```

The accepted bases live in `.galere/templates/` in project Git, so a [backup](SETUP.md#7-back-up-or-restore-configuration) can restore them. **Sync now** uses your own Git remote. **Merge** works locally, even without a remote.

## Minimal project

The connection wizard creates both files. This is a minimal `project.yaml` for the supplied workflow. Replace the fictitious identifiers with [verified App details](SETUP.md#review-the-connection). When editing an existing project, keep the fields you still need. Omitting an optional field can restore its default.

```yaml
version: 1
name: Widget
operator: alex
label: galere
apps:
  default:
    id: 123456
    installation: 987654
    slug: acme-galere
resources:
  - type: github_repository
    name: acme/widget
    branch: main
    app: default
```

Keep secrets out of both files, including comments. Use the [key importer](SETUP.md#3-import-the-private-key) and your model provider’s sign-in. Use YAML 1.2 with unique, case-sensitive keys and spaces for indentation. Quote dates, decimal values and boolean names when you mean text. Use one mapping per file. Aliases, anchors, explicit tags and unknown fields are rejected. Keep each file and the combined expanded configuration within 2 MB.

## Project fields

A name for an agent, App, operation, choice, pipeline, position or schedule starts with an ASCII letter and contains up to 48 ASCII letters, digits, underscores or hyphens. A label allows 1–50 characters without commas or line breaks.

| Field | Type and default | Meaning |
| --- | --- | --- |
| `version` | Integer `1` | File format of `project.yaml`. |
| `name` | Required string | Display name, 1–100 characters. |
| `operator` | Required string | Personal GitHub username without `@`. |
| `label` | Label, `galere` | [Intake label](CARDS.md#intake-label) on open issues. |
| `slots` | Integer, `1` | 1–128 simultaneous Worker invocations in this project, subject to the [installation limit](#installation-settings). |
| `priority` | Integer, `1` | Relative weight from 1 to 9999 when the scheduler [chooses a project for a card start](SCHEDULES.md#project-priority). |
| `card_prefix` | String, empty | Up to eight ASCII letters or digits. An empty value takes the first four ASCII letters or digits of the project name in uppercase, falling back to `CARD`. Galère adds the dash. |
| `github_card_name` | `issue` or `repository-issue` | Use the issue number by default, or include the repository name before it. See [Card names](CARDS.md#card-names). |
| `project_scratch_directory` | Absolute folder path, empty | Optional [project scratch directory](#project-scratch-directory) on the gateway. |
| `external_issues` | `authorize` or `allow` | Defaults to requiring operator authorization for outside issues. |
| `ignore_failed_ci` | Boolean, `false` | Operator setting for [failed checks at merge](CARDS.md#approval-and-delivery). A card can override either default. Pending or unavailable CI still prevents publication. |
| `mergeability_analysis` | Boolean, `false` | Let the GitHub Manager [report recurring source conflicts](#recurring-merge-conflicts). |
| `instructions` | Prompt, empty | Guidance shared by Workers in this project. |
| `apps` | Required map | 1–100 named App registrations and installations. |
| `resources` | Required list | 1–50 distinct [project resources](#project-resources-and-identities). |
| `worker_apps` | Name to App alias map, empty | Default identity by Worker across repositories. |
| `backup` | Object or `null` | Optional [GitHub configuration backup](SETUP.md#7-back-up-or-restore-configuration). |

<a id="cards-scratch-directory"></a>

## Project scratch directory

To keep large checkouts off the Hermes disk, create a private folder on another volume and give the gateway account write access. In **Projects → project name → Settings → General → Project scratch directory**, enter its absolute path without symbolic links. Leave the field blank to use Hermes storage. The path is part of `project.yaml` and its Git backup. Check it after restoring on another machine.

The **project scratch directory** is the local root for the project’s card scratch directories. Galère stores all local files for one card in its **card scratch directory** at `cards/<card>` under that root. Each Worker has a separate `<Worker>` subdirectory for its checkouts. Each card keeps the location it used at first start, including after a settings change, parking and unparking, or a terminal resume. New and restarted cards use the latest setting. [Restart saves the previous card scratch directory](CARDS.md#retry-park-restart-or-delete) on its original disk and starts new sessions. Scheduled jobs, logs, project Git and the database stay in Hermes storage.

Each card Worker gets a private `.tmp` folder alongside its checkouts. Galère sets `TMPDIR`, `TMP` and `TEMP` to that folder, including on terminal resume. Park and Close remove it with the card scratch directory once work stops. Tools that choose their own storage and files left in shared temporary folders by earlier runs are outside this cleanup.

Before accepting a delivery or an umbrella, the Reviewer removes temporary files from **every Worker’s directory on that card**, including ignored build output and files in `.tmp`. The Reviewer can [save unpublished evidence locally](CARDS.md#saved-review-evidence) without publishing it or asking you to discard it. If cleanup would still discard work or evidence, the Reviewer leaves it in place and reports the obstacle.

For a positive review, the prompt names a private staging folder beside the Reviewer's checkouts. Move only the selected evidence files there. Keep the selection flat and exclude credentials, Git metadata and source changes. Galère rejects symbolic links, hard links, subdirectories and special files. After verifying the reply and any required publication, Galère renames this folder on the same disk before checking the card. If the move fails, the selection stays in place. On retry, inspect any remaining selection and use the new folder name from the prompt.

Galère checks the saved card scratch directory when it collects a positive review. If the pipeline runs more steps before your decision, Galère checks the directory again when the card reaches that decision. This includes requests for renewed approval when the delivery changes before integration or an approval is withdrawn before closure. Only tracked files and Git metadata may remain. Each checkout must have a clean index and worktree. The current branch must match its upstream branch on `origin` or the same branch name there. A detached checkout must match a published branch or tag. Galère also checks inactive local branches, tags and the current stash for unpublished commits. It reads live references from the configured repository and leaves the checkouts untouched.

If a check fails or Galère cannot verify the files or origin, the same Reviewer receives the reason and a request to correct the result, even if a later Worker left the files. The normal [retry limit](PIPELINES.md) applies. The card stays out of operator review until the check passes.

The form checks the path as you type. Saving and starting check it again on the gateway. An invalid draft leaves the saved settings unchanged. If the configured directory becomes inaccessible, Galère pauses the project. Restore the mount or correct the directory, then start the project from **Overview**. If only a previous directory is unavailable, the cards still using it wait. Check **Stats → Events** and restore access for those cards. Cleanup retries on later scheduler checks.

<a id="repositories-and-identities"></a>

## Project resources and identities

**Project resources** are the remote resources available to a project. Each entry has a `type`. The only supported type is **GitHub repository** (`github_repository`). Use one entry per repository and set its destination `branch` independently. See [several repositories or Apps](SETUP.md#several-repositories-or-apps) for an example.

To adopt updated Worker instructions, [merge the workflow template](#merge-a-template-update) and review any local edits.

An App entry requires positive integer `id` and `installation` values and a `slug` string, the part after `github.com/apps/`. The alias is local to the project. Separate installations under different owners can use the same App key.

A repository requires `name` in `owner/repository` form. Its `branch` defaults to `main` and its `app` alias defaults to `default`. Optional `identities` maps agent names to App aliases. Galère tries the repository’s assignment for that agent first, then `worker_apps` for a Worker, then the repository default. Each referenced alias must exist.

A backup is separate from project resources and uses the repository fields without `type`. Its `branch` is the base to merge from. Its additional `backup` field names the branch to push to and defaults to `galere/active`. The two branches must differ. Use a private, dedicated repository.

## Recurring merge conflicts

Two Developers edit different sentences in a guide. Git asks each of them to resolve a conflict because the sentences share a line. Galère can replay those conflicts with one sentence per line and open an issue showing which PRs would have merged the file cleanly.

In [**Project settings → General**](images/project-priority.png), select **Analyze recurring merge conflicts** and save, or set `mergeability_analysis: true` in `project.yaml`. Leave it off to skip collection and reporting. The [GitHub Manager](TEAM.md#github-manager) needs a schedule and issue write access in each participating repository. No new service or model is required.

- Collection starts when enabled. Galère counts confirmed source conflicts that send work back for a new delivery before approval or in the queue. It skips dirty hints, failed checks, structural conflicts, intermediate stack merges and outputs already marked as generated on the destination.
- The Manager considers the latest 100 project returns within 90 days. The same PR head and target pair counts once per PR. A suggestion needs the same file as the sole source conflict on at least two distinct PRs with different heads targeting the same repository and branch.
- For text, Git must merge cleanly in a temporary replay after adding line breaks. For possible generated outputs, all three versions must identify themselves as generated in their opening comment. The issue asks maintainers to prove reproducibility before proposing [queue settings](#merge-checks-and-generated-files). These checks skip binary files, large files and paths that cannot be quoted safely. After a rename, Galère skips the example unless the same path points to the tested content in both linked revisions.
- Each Manager run can open one unlabeled issue in the affected repository. It includes counts, PRs and exact revisions. Galère checks open and closed issues for prior reports and waits at least an hour before rechecking an interrupted publication. If it cannot check the tracker, it stays quiet.

Review the suggestion and add the [intake label](CARDS.md#intake-label) to select it for work. Analysis leaves approvals, branches, generators and checks unchanged. Turning it off stops new observations and reports. The existing sample remains available if you turn it back on within the window.

## Merge checks and generated files

The [merge queue](CARDS.md#merge-queues) uses the repository App unless you set `identities.MergeQueue` to another App alias. Grant it read access to Issues, Checks and Commit statuses and write access to Contents and Pull requests. The default queue prepares a Git merge locally and asks GitHub to merge the approved head. It leaves the PR branch untouched. A separate local test suite is optional.

To rebuild generated files on conflict, first commit the declarations on the destination branch. For example, Galère’s `.gitattributes` groups both UI outputs together.

```gitattributes
/desktop/plugin.js linguist-generated galere-generator=galere-ui
/dashboard/manifest.json linguist-generated galere-generator=galere-ui
```

Then edit **Settings → project.yaml** for that project. Under the corresponding entry in `resources` add an optional `merge` mapping alongside `name` and `branch`. The following example needs Node.js and npm on the gateway.

```yaml
merge:
  generators:
    galere-ui:
      - sh
      - -ec
      - npm ci --prefix ui --ignore-scripts && node ui/build.mjs
  checks:
    - [sh, -ec, "npm ci --prefix ui --ignore-scripts && npm test --prefix ui"]
```

The operator and [Repair Service](TEAM.md#repair-service) can save checks and generators. The Project Manager and incoming Git syncs cannot change these commands. Each command is a list of arguments. The attribute selects a configured name. An incoming PR cannot declare its own conflicts safe to regenerate. The queue runs each affected generator once, then runs the checks in order on every candidate, including clean merges. A generator must recreate every conflicted output. It may add, change or remove other files within those groups. Git ignores new files matched by ignore rules. Checks must leave tracked files unchanged. Unrelated build files are discarded. Commands have a temporary home. If a tool needs an offline cache, pass its location explicitly using `env` as the first argument.

**Use trusted repositories and commands.** These programs run as the Hermes user with that account’s file and network access. The temporary source directory has no Git metadata and the command environment omits App credentials. This provides no operating system sandbox. Review commands in a restored backup before starting the project.

Enabling generators authorizes a direct fast-forward push for rebuilt conflicts on an **unprotected** destination. The queue pins the previous target and the approved PR head as the two parents. It stops if the branch moved, and requires GitHub to confirm the PR as merged. [GitHub describes indirect merges and their limits](https://docs.github.com/en/pull-requests/reference/pull-request-merges#indirect-merges). Verify that GitHub recognizes an indirect merge on your destination, especially when it differs from the default branch. If GitHub leaves the PR open after a push, the card stops for inspection. For a protected destination, resolve the conflict on the delivery branch and obtain fresh review and approval. Other publishers can move a branch during a normal GitHub merge. Galère checks the landed tree and parents and stops on a mismatch. Avoid competing publishers.

## Workflow fields

| Field | Type and default | Meaning |
| --- | --- | --- |
| `version` | Integer `9` | File format of `workflow.yaml`. [Versions 1–8 remain readable](#upgrading-an-existing-workflow). |
| `workers` | Map of 1–100 Workers | The template includes Developer, Reviewer and Architect. |
| `staff` | Map of two profiles | `GitHubManager` and `ProjectManager`. |
| `base_prompts` | Map of named instructions, each 1–32,000 characters | Shared Worker instructions, scheduled roles, plan format, project managers and Forum. Keep every supplied key. |
| `prompt_templates` | Map of named templates, each 1–32,000 characters | Required from version 2 onward. Edit [conditional prompts](#conditional-prompts) in Team or YAML. |
| `operations` | Map of up to 4,096 Worker operations | Reusable definitions for card work. Each sets a Worker, prompt and choices. |
| `choice_presets` | Map of up to 128 choices, empty | Starting text and required fields for new choices. Copies remain independent. |
| `pipelines` | Map of 1–64 pipelines | The defaults are `develop`, `report` and `umbrella`. See [Pipelines](PIPELINES.md). |
| `loop_limit` | Integer, `3` | Allow 1–100 visits to the same position before [pausing a loop](PIPELINES.md#stop-repeated-work). |
| `umbrella_pipeline` | Name, `umbrella` | Pipeline for [umbrella issues](CARDS.md#umbrella-issues). |
| `default_pipeline` | Name, `develop` | Selected for ordinary tasks unless a pipeline is chosen explicitly. |
| `schedules` | Name to job map | The template enables `intake` and `plan`. Use `{}` to remove all project jobs. |

## Review instructions before a run

Open **Workflow → Instructions** and choose a Worker position and turn example. For a delivery Reviewer, switch from **Ordinary Worker turn** to **Conflict review** to see how Galère describes the approved, previous and corrected heads and when it asks whether to keep approval. **Retry after a rejected reply** offers corrections for the selected position and its reply fields. For example, choose **External** at a position that can publish a report. A saved or draft preview uses a local sample task and its reply requirements to show why the report needs an external issue. A captured preview uses the card's task type. **Required** appears when the position requires an extra named link. Select **Revisit a report after its evidence changes** at a report proposal, or **Reassess an umbrella after its evidence changes** at an umbrella assessment, to preview the Architect’s follow-up and open its template. Use **Operations → Preview prompt** to inspect an operation while editing it. The Instructions tab uses the selected pipeline position's routes, including eligibility for a quiet-host retry.

![Conflict review preview with the selected workflow version and instruction sources](images/instruction-preview.png)

[Report proposal preview after evidence changes](images/report-instruction-preview.png) · [Local report retry preview](images/retry-instruction-preview.png)

- **Editable project draft** renders unsaved Workflow edits to the team, operations, pipelines and schedules. **Saved project version** uses the current project revision. If the editor reports a stale draft, review the saved version or reload the draft before previewing it again.
- On a started card, open **Pipeline → Review captured instructions**. Choose any Worker position in its captured workflow. Future saves and plugin updates leave the captured wording in place. The source buttons open the corresponding current editors. A future card uses the workflow saved when it starts.
- For project Staff, select a scheduled turn, chat or a Forum mention under **Workflow → Instructions**. Open **Settings → Services → Preview installation turns** for Technician, Repair Service, automatic reassessment, a YAML proposal or a standalone Ollama task. **Installation instructions** edits individual installation overrides. Restoring a packaged default removes that entry's override. Reload the page or instruction editor if another session updated the file.
- Expand **Instruction sources** to find relevant edits in Team, Operations, Schedules, project settings or installation settings. A packaged fallback identifies wording used by an earlier workflow format. Review the workflow update before adopting the editable form of a fallback.

Galère shows messages in order and labels sample runtime inputs. Actual repository commands, PRs and revisions, prior messages, project memory, Forum threads, repair evidence and merge YAML are private to the run. The preview uses placeholders, performs no model or GitHub call and leaves cards and settings untouched. It also shows Ollama tool definitions and any next user message after a routine command or at the command limit. The CPU runner shows its tool definition in the system message. Expand the follow-up to see how the system message changes when the tools are removed.

## Conditional prompts

A Reviewer may be asked whether a conflict resolution preserves an earlier approval. To inspect that instruction, open **Workflow → Team → Conditional prompts** and select **conflict review**. For example, add a sentence asking the Reviewer to list every file affected by the resolution. Keep `{{choices}}` and `{{comparison}}` once each. Save the draft to use it on future cards.

[![Conflict review editor with the approval rule and the slots for eligible choices and revisions](images/conflict-review.png)](images/conflict-review.png)

Galère supplies the actual positive review choices, the target base, any preceding heads in stack order and three sets of PR heads. After a second conflict, **approved** still points to the original operator-approved revision, **previous** identifies the first correction and **corrected** identifies the new one. An ordinary review, a restart or a failed check alone cannot offer `keep_approval`. Galère checks the current revisions, signed reviews and operator agreement independently of the prompt.

The same selector edits shared text such as **app access**, **checkouts**, **git history**, **attribution** and **dialogue**. Editing instructions cannot change which App Galère selects. For individual assignments, use these groups.

| To change | Entries in `prompt_templates` |
| --- | --- |
| The goal inherited by a Worker with an empty role prompt | `role_developer`, `role_reviewer`, `role_architect` or `role_custom`. Choose **Use default role prompt** on a Worker to follow that default. An explicit goal stays with its Worker. |
| Starting text for **New operation** | Edit `new_operation`, `new_ready` and `new_blocked` before creating the operation. Existing operations and clones keep their own text. The blocked choice still requires a reason. |
| How Workers see the choices and example reply | Edit `choices`, `choice`, `required_fields` and `reply`. Galère fills in the valid statuses and example object for this turn. `example_link` sets the sample publication value on one line of up to 2,048 characters. `example_reason`, `new_ready` and `new_blocked` allow up to 4,096 characters each. |
| Review and resumption | `private_evidence`, `restart_review`, `fresh_review`, `conflict_review`, `delivery_recovery`, `quiet_host` and `quiet_resume`. |
| Scheduled work and planning | `scheduled_ready`, `scheduled_blocked`, `scheduled_links`, `planning_context` and `plan_header`. |
| Report discussions and umbrella decisions | `held_issues`, `report_reason`, `discussion_memory`, `assessment`, `assessment_exceptions`, `verification` and `verify_exceptions`. |

### Quiet-host example

A Developer who can only finish a benchmark on a quiet machine may ask Galère to try again when CPU use drops. To change how Workers explain this wait, open **Workflow → Team → Conditional prompts** and select **Quiet host · Wait for resolution**. Edit the text and keep `{{example}}` once. Galère fills it with example CPU limits.

[![Conditional prompt editor showing the quiet-host instructions and required example slot](images/conditional-prompts.png)](images/conditional-prompts.png)

Choose **Operations → develop → Preview prompt** to see the draft with the example filled in. Operations can be reused. This preview assumes a resolution wait for each eligible choice. Check the actual destination in **Pipelines**. Galère includes the guidance at dispatch only when the choice requires just a reason, publishes nothing and waits for resolution. Editing the text cannot authorize a retry, change the route or relax CPU limits.

In **workflow.yaml**, replace just the `quiet_host` entry under `prompt_templates`. Keep the other entries in the map. A project might use this shorter instruction.

```yaml
prompt_templates:
  quiet_host: |-
    When CPU contention alone prevents measurement, preserve partial work and explain the remaining test.
    For automatic resumption include "quiet_host":{{example}} with limits for the actual host.
```

A template accepts only the slots listed in Team. Use each exactly once. Write `\{{example}}` to show the literal placeholder in addition to the filled example. Single braces and JSON objects are ordinary text. Values are inserted once, so braces in runtime data stay literal. Expressions, attribute access and undeclared names fail validation. The separate `{{choices}}` slot in operation prompts still inserts the choices once.

### Project managers

To change how both managers answer a Forum request in one project, open **Workflow → Team → Conditional prompts** and select **staff mention**. Keep `{{topic}}` once. For example, add “Include a link to the test results when replying.” Save the workflow. A mention reserved before the save retains the earlier instructions. A later mention in this project includes your addition.

[![Team with the manager mention instructions and topic slot](images/staff-mention.png)](images/staff-mention.png)

| Where the wording appears | Entries in `prompt_templates` |
| --- | --- |
| Interactive chat | `staff_chat` and `staff_assignment` with the project name and operator |
| Scheduled pass or Forum mention | `staff_project` with project facts and `staff_summary` with the opening and closing instructions |
| Forum mention only | `staff_mention` with the topic ID. The manager reads the discussion through the tool. |
| GitHub Manager with authorized reads | `github_commands` with the repository prefixes. Outside a mention, `github_query` also receives the encoded intake label. |
| Role actions in tool help | `github_help_*` and `project_help_*` |
| Manager follow-up guidance | For example, `github_schedule` when a chat has no repository access, `github_review` when confirmation is premature and `project_label` for an incorrect intake label |

Use `github_verify` for an unavailable prerequisite or conflict check and `github_conflict` after Galère has returned a delivery for revision. A Manager waits for a new delivery while the Developer gets the project's `delivery_rework` instructions. Edit `github_latest_approval` for a stale operator approval link, `github_permissions` for a 403 and `github_rate_limit` for a 429. GitHub response guidance for installation profiles lives separately in `staff-v1.yaml`.

Edit `github_repository` for a repository absent from the project and `github_grant` for a missing run grant. Neither proves an installation permission gap. `github_installation` covers an unverified installation during token exchange. The operator’s access checks keep their packaged guidance.

When verification stops, use `github_targets` for changed assessment targets and `github_child` for an open required task. Use `github_history` for an unavailable comparison, `github_merge_history` for a branch that moved during verification, `github_discussion` for a changed task and `github_reopen` for an earlier close request. Conflict filenames are bounded separately. The tool preserves the revisions, routing outcome and complete next step.

Edit `github_help_confirm` to explain [approval recovery](CONTRACTS.md). With an older approval, `confirm` without a comment can report missing review evidence. Use `github_renew_review` for the step that requests a fresh review with `renew_review=true`, `github_missing_scope` for a missing scope confirmation and `github_scope_reply` for an outdated reply. Independent acceptance alone cannot release the queue. The operator must still confirm the scope, and a later hold prevents confirmation.

A scheduled GitHub Manager normally reads `cards` first. The scan records what changed and routes the card for reassessment. For example, a moved target leaves “The integrated revision changed.” in the card reason. A direct `confirm` refusal adds the caller’s `github_targets` instructions. A reserved turn keeps its saved wording and chat uses the current project wording.

Use `project_reload` for a stale configuration save. Repair Service takes its own `project_reload` and `repair_reload` (stale document requests) from the installation file.

Keep the role and general Forum policy in **Project base prompts**. Use **Team → Edit** for profile additions and **Schedules** for a job's own prompt. Each applies once. A direct chat uses the current project settings and receives no turn-specific GitHub commands.

### Installation Staff and shared tools

The active installation resource is [staff-v1.yaml](../galere/prompts/staff-v1.yaml). It supplies tool descriptions, common action help and follow-up guidance across profiles. Its separate chat, mention, summary and role-specific entries serve only Technician and Repair Service. The packaged defaults for `Technician`, `RepairService` and `forum` come from [Technician.md](../galere/prompts/Technician.md), [RepairService.md](../galere/prompts/RepairService.md) and [forum-v1.md](../galere/prompts/forum-v1.md). **Settings → Services** still adds instructions for an individual profile.

To override a default, use **Settings → Services → Installation instructions**, or create `plugin-data/galere/staff-v1.yaml` in the default Hermes profile, beside the Galère database. Keep this file private and outside project Git. Copy just the keys you want to replace. For example, to request the test name in every automatic review, use this file.

```yaml
repair_review: |-
  Reassess repair {{repair}} on this release. Read repairs with id {{read_id}}.
  Repeat the original test. Give its name and result with assess (closed or postponed).
  If it still fails, prepare with replaces={{replaces}} and propose a tested correction.
```

All three slots receive the same assigned ID. Keep each declared slot once. For YAML conflicts, `repair_merge` takes one `{{case}}` containing the untrusted files and marked conflicts. The only output is a draft. Review it and explicitly save to change the project. Tool permissions, the first read, review scope and the emergency stop remain enforced by Galère.

The tool keeps observed facts separate from editable next steps. For example, a stale close reports “A new reply arrived.” Set `forum_stale` to change what Staff should do next, or `forum_closed` to explain how to continue after closure. These entries apply across profiles. Use `repair_state_topic` for a malformed `state.apply` call and `repair_upstream_topic` for an unknown upstream review. Follow-up guidance uses the same reserved or interactive version as action help, including when a separate process performs the action.

For Repair Service, edit `repair_help_documents` for the YAML preview instructions and `repair_file` for an invalid selector. Both `compare` and `merge` use the extensionless keys `project` and `workflow`. For example, `{"action":"documents","data":{"project":"demo","op":"compare","file":"workflow"}}` compares the saved workflow. To compare a draft, add both YAML strings in `data.files`. A preview leaves project Git unchanged.

Project Manager and Repair Service share the installation's YAML correction text. For example, edit `repair_version` for a missing declaration or `project_save_template` for an invalid accepted-template key. The next reservation captures the edit. A pending turn keeps the previous text through a restart. Template and slot names reported by validation come from the schema.

Use `repair_field` for an invalid repair title or evidence field, `repair_state_key` for missing object keys and `forum_text` for a missing or oversized message. The tool supplies the field names and limits even when you change the instructions.

If a draft lacks its version, the validator reports the declaration matching its template keys. For example, a format 6 workflow with its original 104 keys needs `version: 6`. A workflow without a template section uses format 1. When the keys do not identify a format, the validator leaves the choice open. Edit `repair_version` and `repair_templates` for the two next steps. Validation never upgrades or saves a draft.

Staff see the affected setting and validation fact, for example “workflow.yaml · operations · Expected a mapping.” Operator screens keep their editing instructions. A rejected credential is never echoed.

Removing a pipeline with waiting cards rejects the save and keeps the previous workflow. Edit `project_waiting_pipeline` for the retry advice. To rename the pipeline and move its waiting cards together, use the visual editor or pass the matching `rename_pipeline` mapping to `configure`.

A failed automatic installation retains the candidate and its evidence. Edit `repair_rebuild` for build verification failures, `repair_release` for a release check in progress and `repair_changed` for a changed plugin. Galère also supplies `repair_retry_install` for a fresh installation attempt or `repair_retry_replacement` for a replacement. Keep `{{replaces}}` once in the latter so the tool identifies the original repair.

Use plain YAML text values. Unknown keys, duplicates, blank instructions, invalid slots and detected credentials prevent new Staff reservations. The scheduler displays one configuration notice. It skips affected schedule occurrences, leaves mentions pending and preserves the repair review attempt count. Independent Worker dispatch continues. Interactive chats report the problem and use the complete packaged installation defaults with the current profile additions. Project managers keep their project instructions. Correct the file or remove the faulty entry. The next successful Staff reservation clears the notice.

Remove an entry to restore its packaged default. New turns read overrides at reservation and interactive context and help read them at use. Hermes registers tool descriptions at startup, so reopen or reload an existing profile to refresh those descriptions. The optional file survives package updates. Unspecified entries follow the installed build. A different resource filename denotes a new version. Review its slots and copy applicable edits to the new filename before using it. Galère never rewrites the override or includes it in project backups.

### Editing a retry

A Reviewer who returns `{}` gets a correction at `/status`. In **Workflow → Team → Conditional prompts**, select **reply status** to edit the sentence. Keep `{{choices}}` once. For example, after renaming `accept` to `verified`, the correction lists `verified` alongside the other results for that step. The slot contains result names only.

[![Team showing the reply status template and its choices slot](images/correction-prompt.png)](images/correction-prompt.png)

The **correction** template combines the safe field path and the selected guidance. Other entries cover missing publications, invalid JSON, workspace checks and changed approval. Edit **resend** to change how a Worker checks for earlier work after an interruption. Its `{{request}}` slot gets the current ID. Card retries get a new ID and scheduled corrections keep the reserved ID. Editing these instructions leaves the retry budget, publication checks and approval rules in force.

### Ollama instructions

A scheduled checklist can give the model one shell command. To ask for a summary of incomplete items after that command, open **Workflow → Team → Conditional prompts** and select **ollama after tool**. Keep `{{reply}}` for the final answer format and `{{task}}` for the original assignment. Choose **Save changes**. The next reservation in this project gets the new wording. A job already reserved finishes with its earlier instructions.

[![Ollama follow-up editor showing the reply and task slots](images/ollama-prompts.png)](images/ollama-prompts.png)

The same entries appear under `prompt_templates` in **workflow.yaml**. Use these names to follow a turn in order.

| Part of the turn | Entries |
| --- | --- |
| System message | `ollama_system`, then `ollama_read_only` or `ollama_shell`, then the matching `ollama_read_only_reply` or `ollama_shell_reply`. For operator conversation `ollama_dialogue` replaces the reply instruction. |
| User message | `ollama_history` wraps the current request when the session has earlier turns. The Worker prompt uses `git_history` for available read-only commit summaries and `dialogue` for operator conversation. |
| Scheduled routine | `ollama_task`, then `ollama_reply` for read-only work or `ollama_plan` for one script. After the script the model sees the result and `ollama_after_tool` containing `ollama_reply`. |
| Shell on a card, in dialogue or during project planning | `ollama_tool` describes the shell. The optional CPU runner receives the tool signature in `ollama_cpu_tools` at the end of the system message. After 12 commands Galère removes the tool and asks for the final answer with `ollama_limit`. |

Editing text does not grant [shell access](SETUP.md#how-ollama-runs), change command limits or relax reply validation. Both backends run locally. Keep credentials and private histories out of templates.

**Standalone tasks** use a separate [installation system prompt](../galere/prompts/ollama-v1.md). To replace it, choose **Standalone Ollama** in **Settings → Services → Installation instructions** or save a private UTF-8 file named `ollama-v1.md` beside the Galère database in the default Hermes profile’s `plugin-data/galere` directory. Use 1–32,000 characters with no slots. Keep the instructions for `answer` and the `ready` and `blocked` statuses. An invalid override stops reservation. Remove the override to restore the packaged default. Each `hermes galere-local` task captures this text on reservation, even with multiple projects. It has no project or shell access.

### Upgrading an existing workflow

Workflows in versions 1–8 and their accepted templates remain valid. Upgrading Galère leaves project Git untouched. [Review the workflow update](#merge-a-template-update), merge the new version into a draft and inspect local edits. **Save changes** adopts the result for this project. If an imported workflow has an already current base, copy the missing entries from the [installed template](../galere/templates/workflow.yaml) and set `version: 9` in the same draft.

Version 2 added `prompt_templates.quiet_host`. Version 3 added editable corrections. Older workflows, started cards and reserved turns without these corrections use a [fixed compatibility resource](../galere/prompts/0.9/corrections.yaml). Older stores cannot reliably distinguish a prior finding from a diagnostic or reconstruct a failed check from prose alone. The retry uses the saved failure category and field path when available. It keeps the recovery instructions and any separately saved quiet-host continuation. It omits unclassified error text.

If you edited the last line of a version 2 workflow, Git may mark your quiet-host text and the incoming corrections as a conflict. Keep your `quiet_host` text and the new entries starting with `resend`. Remove the conflict markers and validate the draft before saving.

Version 4 added editable Worker instructions, including defaults for blank goals and new operations. Versions 1–3 use the [archived 0.9 wording](../galere/prompts/0.9/worker.yaml) for these entries. Saved quiet-host guidance and corrections take precedence. Existing goals, base prompts, operations and scheduled contracts keep their saved text. Local changes to the earlier Python code cannot be recovered from a project file.

Version 5 added the Ollama instructions above. Older workflows, snapshots and pending jobs use the [archived Ollama wording](../galere/prompts/0.9/ollama.yaml) until a new version applies. Standalone reservations that predate capture use the packaged version 1 system text. Galère cannot recover private edits to an older runner or plugin.

Version 6 added `reply_draft_delivery` under **Workflow → Team → Conditional prompts**. It tells the Developer how to return a PR to draft if it became ready before independent review. Keep the draft instructions in the delivery operation as well. If a bot-owned PR is ready too early on an older workflow, the card [pauses for draft conversion](CARDS.md#approval-and-delivery) without spending automatic retries. Saving the new workflow applies the correction to future cards. Started cards keep their captured instructions.

Version 7 adds `delivery_recovery` for [rejected Developer turns](CONTRACTS.md#github-evidence). Older workflows use the [packaged guidance](../galere/prompts/recovery-v1.md) for this new condition. The tested commit IDs remain mandatory for recovered PRs even if you edit the wording.

The earlier Staff drafts also used versions 7 and 8. Both remain readable by their template keys. Version 9 combines recovery with the editable manager instructions and approval follow-ups. Check local changes to `github_help_confirm` when merging. A reserved Manager keeps the earlier help. Workflows without manager entries keep the [archived manager wording](../galere/prompts/0.9/managers.yaml) until adoption.

Before version 2, two builds of Galère 0.9.0 used identical workflows and signatures but supplied different CPU advice. A saved version 1 workflow or an old snapshot alone cannot distinguish them. Galère omits this extra advice when the evidence is missing. A pending turn whose saved reply contract already offers a quiet-host wait uses the archived 0.9 wording. Collection retains that fact for later turns of the same card generation. Previously collected turns have already discarded the contract. Galère does not infer instructions from private logs. These rules affect wording only.

A card waiting for its first dispatch uses the saved instructions at dispatch. A started card retains its captured version across reloads, retries, conversations and pipeline transfers. A conversation uses only the instructions applicable to dialogue. Scheduled Workers and project Staff take their project text when a turn is reserved. A scheduled GitHub Manager keeps the reserved role, profile additions and Forum text even if you edit them before the model runs. Opening a separate chat uses the current settings.

Installation Staff have separate Forum text in the installed package. Older Technician and Repair Service reservations saved their profile additions but omitted the packaged role and Forum instructions. Galère uses the archived Galère 0.9 role and Forum version 1 for those turns. It cannot reconstruct local changes to those packaged files that were never saved with the run. New reservations store both texts and the selected turn and tool guidance. The run configuration records the resource filename in `staff_resource`.

## Agents and jobs

Use **Workflow → Team → Project base prompts** to choose and edit shared instructions. For example, choose **Staff · Project Manager** to change how the manager helps with configuration in chat and Forum. The extra instructions on the individual Staff profile still apply. The Technician and Repair Service serve the installation and keep their separate settings.

For Workers, `common` and `github` apply across assignments. Role-specific base instructions cover scheduled work and dialogue. For card work, edit the individual Worker's goal in **Team** and the assignment and reply choices in **Operations**. Galère supplies identity, request data, permission checks and the reply protocol separately.

The workflow must include `base_prompts`. Staff turns and scheduled jobs use the settings at reservation. Started cards keep their captured instructions through retries. Waiting cards take the saved workflow at first dispatch.

| Object | Fields |
| --- | --- |
| All agents | Leave `model` empty for the harness or profile default. `effort` accepts `none`, `minimal`, `low`, `medium`, `high` or `xhigh` and defaults to `high`. Check actual model support. Role and schedule prompts allow 32,000 characters each. |
| Staff | Blank `provider` and `model` use the [managed profile’s current settings](PIPELINES.md#choose-a-model-and-instructions). New profiles start from the main provider and model. Staff also accept `max`, `ultra` and, on eligible Hermes routes, `persistent`. Set `effort: none` to disable reasoning. `prompt` adds to the role instructions. Staff names are reserved. |
| Worker | `harness` is `codex` (default), `copilot` or `ollama`. Ollama uses an installed tag and normalizes `effort` to `none`. Only Ollama accepts `ollama_shell: true` for [full command access](SETUP.md#how-ollama-runs). It defaults to false. Copilot also accepts `effort: max` when the model offers it. Choose `Developer`, `Reviewer`, `Architect` or `Custom` for `role`. The `prompt` describes the role’s goals. An empty prompt uses its default goal. Assign Apps in `project.yaml`. |
| Pipeline | `input` is `task` by default, `objective` for an umbrella, or `report` for a handoff. `entry` names the first step. `states` holds 1–64 named positions with outcomes in `on`. |
| Project job | Required `agent` identifies a Worker or `GitHubManager`. Required `cron` uses [five numeric UTC fields](SCHEDULES.md#set-a-schedule). `prompt` defaults to empty. `enabled` defaults to `true`. `assignment` selects `routine` or `plan`. If omitted on an Architect job it defaults to `plan`. For `plan`, `on_idle` and `on_evidence` enable additional triggers. Both default to true. |

To mix tools, edit `Developer` and `Reviewer` under `workers` in `workflow.yaml`. Add `Librarian` as a new Worker for local text tasks. Keep the remaining Workers, role prompts and other workflow fields.

```yaml
workers:
  Developer:
    role: Developer
    harness: codex
    model: ""
    effort: high
  Reviewer:
    role: Reviewer
    harness: copilot
    model: ""
    effort: high
  Librarian:
    role: Custom
    harness: ollama
    model: qwen2.5-coder:7b
    effort: none
    prompt: Summarize recent commits. Keep the commit hashes.
```

An empty model uses the [harness default](PIPELINES.md#choose-a-model-and-instructions). In **Workflow → Team**, choose **Load Codex models**, **Load Copilot models** or **Load Ollama models** to check model names and available effort levels. Galère [reuses each list](PIPELINES.md#choose-a-model-and-instructions) until the harness version changes. Use **Check models again** to refresh it. The wizard can start a new team on the only available harness. Ollama starts with shell access off. Existing files that omit `harness` continue to use Codex.

### Step and placement

A Worker operation describes the work. A pipeline step places that operation in a route. The operation prompt accepts up to 65,536 characters. Include `{{choices}}` once. Write `\{{choices}}` to show that text literally in an example. Each of the 1–64 choices has a prompt up to 4,096 characters. Set `publish` to a [publication type](CONTRACTS.md#built-in-operations) to require an attributed GitHub publication. For example, `publish: proposal` supplies the `links.proposal` requirement. The optional `require` list adds `reason` or other named links such as `links.benchmark`.

This excerpt defines a reusable operation and a position that uses it. The other positions in this example already exist in the supplied `develop` pipeline.

```yaml
operations:
  inspect:
    worker: Reviewer
    prompt: |-
      Check the published revision against the acceptance criteria.
      {{choices}}
    choices:
      accept:
        prompt: Publish evidence for each criterion.
        publish: review
      decline:
        prompt: List the unmet criteria.
        require: [reason]
pipelines:
  develop:
    states:
      review:
        operation: inspect
        on:
          accept: {to: decision}
          decline: {to: develop}
```

Use `check` for a [built-in check](CONTRACTS.md#built-in-operations) and `wait` for a built-in wait. Positions can specify `stackable` and `requires_closed`. Required fields come from the operation’s choices. Moving the operation keeps its contract.

You can [edit choices on a shared operation](PIPELINES.md#edit-a-worker-step). When adding or renaming a choice in YAML, update `on` at every use. The visual editor keeps renamed destinations and links to missing ones. Remove the last use of an operation before deleting its definition. You can do both in the same save. To rename a pipeline with explicitly assigned waiting cards, use the visual editor so Galère can update their next starting point.

### Upgrading

Pause automation and let running jobs finish before updating. Keep a matching backup of the installation and its data. Galère opens database format 7 and creates it on first use. Opening a different format stops without changing it. Project files and backups must follow the [current resource format](#project-resources-and-identities).

When both documents need changes, use the [operator API](API.md#connections-and-configuration). Open `documents` at the current revision, compare both templates and edit the two strings in `files` together. Check the pair with `op=validate`, then send `configure` with `project`, `revision` and both `files`. Include the reviewed template IDs from `templates.<name>.installed` in `merged` to update the comparison bases. Reopen the saved revision and verify access before resuming.

## Installation settings

These settings apply across projects and stay on this installation. Edit them in **Settings → System** and **Settings → Services** or use the [settings action](API.md#connections-and-configuration). Limits use integers. MiB means 1,048,576 bytes.

| Key | Default | Meaning |
| --- | --- | --- |
| `global_slots` | 0 | Maximum simultaneous [Workers on this installation](SCHEDULES.md#worker-slots), including one-off Ollama tasks. Zero disables the shared limit. |
| `memory_mib` | 1024 | Minimum available memory in MiB, 0 or greater. |
| `disk_mib` | 2048 | Minimum free disk space in MiB. Below this limit Galère can [park old cards and remove their checkouts](CARDS.md#automatic-parking-when-disk-space-is-low). Zero disables both the disk check and automatic parking. |
| `cpu_percent` | 95 | Wait at or above this percentage, 1–100. Zero disables the CPU check. |
| `cpu_temperature_c` | 0 | Wait when any available CPU sensor reaches or exceeds this temperature in °C. Zero disables the check. [Stats](SCHEDULES.md#activity-and-stats) still shows readings. |
| `codex_allowance_percent` | 0 | [Pace Codex starts](SCHEDULES.md#machine-limits) against elapsed quota windows. Use a positive integer, including values above 100. Zero disables pacing. |
| `codex_recheck_minutes` | 15 | Whole minutes between regular Codex usage checks, at least 1. Galère also checks when it expects quota to be available sooner. |
| `retries` | 2 | Resends for a missing or invalid reply, 0–10. An explicit provider rejection stops the card immediately. |
| `run_minutes` | 50 | Turn timeout, 1–1440 minutes. |
| `miss_limit` | 6 | Misses that trigger repair, at least 2. |
| `miss_minutes` | 60 | Window for counting misses, at least 1 minute. |
| `detail_days` | 30 | Maximum age for log and resource details, 1–3650 days. |
| `detail_mib` | 512 | Shared space budget for details, at least 1 MiB. |
| `staff` | Shared profiles | `Technician` and `RepairService`. The latter starts at `xhigh` effort. |
| `technician` | Disabled | Technician job with `cron` set to `*/15 * * * *`. |

## Developer settings

**Allow text selection** lets you select and copy text on Galère pages. Open **Galère → Settings → Developer settings** or **Hermes Settings → Plugins → Galère**. To keep an open form, press **Ctrl+K** or **⌘K** in Hermes and choose **Toggle Galère text selection**. The choice applies to Galère projects in this browser. Check selected text for sensitive information before sharing it.
