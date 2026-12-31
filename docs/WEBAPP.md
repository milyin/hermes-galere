# Find your way around the WebApp

Open **Galère** in the Hermes sidebar. On your first visit, complete [Prerequisites](SETUP.md#prerequisites). Use **Set up GitHub App** in the table to give Galère a bot identity. Once the checks pass, choose **Connect a project** to [add a repository](SETUP.md#enter-repository-details) or **Restore backup** to [recover a configuration](SETUP.md#7-back-up-or-restore-configuration). The other project pages appear after you connect.

## What belongs to a project?

Choose a project at the top of the WebApp. For example, select **Portside** in **Cards**, then open **Merge Queues** or **Stats** to follow the same project. **Projects** opens Portside’s **Overview**. Choose **All projects** to see the list again.

The selector is dimmed in **Forum** and the installation’s **Settings**. Your choice is still there when you return. Forum has its own filters for project and installation topics.

| Page | What you can do |
| --- | --- |
| **Projects** | Compare branches, open cards, active Workers, ready work, dependencies, merges and blocks. Select a count to inspect it. Pause or start automation on the same row. |
| **Cards** | Browse the selected project’s list or tree. **Search all cards** looks across projects. |
| [**Merge Queues**](CARDS.md#merge-queues) | Follow approved PRs by repository and destination branch. Pause or resume a shared queue. |
| **Stats** | Choose a project or compare them all. Inspect the timeline, events, usage, invalid replies, runs and skips, and the event journal. |
| [**Forum**](FORUM.md) | Follow conversations across projects and the installation. |
| **Settings** | Manage shared services, GitHub Apps, updates, limits and browser preferences. |

[![Three projects with their repositories, Worker slots, decisions and automation controls](images/projects.png)](images/projects.png)

In **Projects**, choose a project in the header or select its name in the list. Both open **Overview**, which shows decisions and progress. Its six counts match the project row. Choose a count to open **Cards** or **Merge Queues**, or **Stats · Worker slots** for running tasks. **Workflow** defines the team, operations, pipelines and schedules. The project’s **Settings** tab contains its resources, access rules, backup and YAML. Use **All projects** to return to the list.

Use Tab and Shift+Tab to reach controls. Enter or Space activates a button. Within a tab list, use Left and Right to switch tabs or Home and End to jump to the first and last. Escape closes a dialog. If you switch projects with unsaved edits, choose **Cancel** to keep the draft and the original project.

The top-level **Settings** page applies across projects. Use **System** to check prerequisites, start or stop Galère and change machine limits. **Services** manages the shared Technician and Repair Service profiles. **Repairs** lists proposed fixes and controls publication. Open **Updates** to [update Galère](SETUP.md#verify-an-update) and review each project’s prompts and templates. The last tab, **Developer settings**, controls text selection in this browser.

## Is this the right project?

In **Projects**, choose **All projects**, then **Filter** to search names, repository paths and branches or show only paused projects. One project can cover several repositories. Projects with identical names show a short ID. Check the [project name beside the tabs](images/project-navigation.png) before editing. In [Stats](images/stats-navigation.png), the project selector applies to all six tabs. Choose **All projects** to compare them. In narrow panes, controls wrap onto more lines.

If you pause a project while **Automation** is set to **Not paused**, its row disappears and focus returns to **Filter**. Press Enter, change **Automation** to **Paused** and press Escape to find it again. Your search stays in place. Starting the project removes it from **Paused** and returns focus to **Filter** when you close the startup dialog.

[![Filter has keyboard focus after pausing the last matching project](images/project-filter-focus.png)](images/project-filter-focus.png)

Use **Logs** at the top for [recent checks and background operations](SCHEDULES.md#diagnostic-log). In a dialog, **View diagnostic log** opens matching entries. Close the log to return to the same draft or progress checklist.

The status beside **Docs** belongs to the whole installation. Select it to open **Settings → System**. The status beside the project name applies just to that project.

| What you see | What it means |
| --- | --- |
| Scheduler active and Paused | The gateway is checking in. This project will start no new work until you choose [Start automation](SETUP.md#start-automation). |
| Scheduler active and Active | Galère can start eligible work. Use **Pause project** to stop new starts and let current runs finish. |
| Scheduling off | Scheduling is disabled for every project. Check which projects are unpaused before enabling it. |
| Waiting for gateway | Scheduling is enabled, but the latest check-in is missing or overdue. [Check the gateway](SETUP.md#9-troubleshooting). |
| Hermes paused | Hermes has paused the installation. Check the host before changing individual projects. |

## What needs my attention?

**Your Forum topics** shows the five most recently active discussions in this project that involve you and are open or unread. **View in Forum** counts all matching topics and opens **My topics** for this project. The panel disappears when no topics match.

Select a topic title to read the conversation and reply. A card link takes you directly to the affected task. To involve someone else, [mention them in your reply](FORUM.md#invite-someone).

**Needs your decision** on Projects and Overview collects requests from **all projects**. Check the project name above the request. **View card** can switch the selected project.

- Choose **Review result** to inspect a proposed change or read the [independent review of an umbrella goal](CARDS.md#umbrella-issues). [Approve or request changes](CARDS.md#approval-and-delivery) on GitHub with your operator account.
- Choose **Read proposal and reply** to [discuss an investigation](CARDS.md#decide-what-to-do-with-a-report). Reply on the issue. Approving the plan lets the team apply it and close the investigation.
- For a local patch proposal, open its Forum topic and choose **View repair record**. Review the [test results and rollback plan](SETUP.md#review-a-local-repair) before installing it.

[![Overview of a simulated project showing pending decisions and two busy Worker slots](images/overview.png)](images/overview.png)

Press **Escape** to close the card. If **View card** switched projects, the card’s project stays selected and focus moves to its **Overview** tab. If the view stayed the same, focus returns to **View card** while the button is available. If the decision cleared in that view, focus returns to **Filter** on Projects or **Timeline** on Overview.

[![Timeline has keyboard focus beside the empty Needs your decision panel](images/decision-return-focus.png)](images/decision-return-focus.png)

## Where is my task?

In **Projects** or a project’s **Overview**, **Open cards** counts all work except parked and closed cards. Every open card appears in at least one of the next five groups. The counts can overlap. For example, an approved card waiting on a prerequisite appears in both **Merging** and **Dependencies**.

- **Processing** opens the cards with a Worker turn reserved or in progress. **Stats · Worker slots** opens the [timeline with running tasks expanded](images/running-cards.png). Scheduled jobs can occupy slots without a card.
- **Ready to start** lists cards eligible for a Worker. A paused project, a full set of slots or a machine limit can delay dispatch.
- **Dependencies** lists cards waiting on other work. Choose **Tasks** for ordinary prerequisites, including issues awaiting intake, or **Umbrellas** for [goals waiting on subtasks](images/planning.png). An umbrella waiting on five subtasks counts once.
- **Merging** opens the project’s [merge queues](CARDS.md#merge-queues) with each PR’s destination, position and current run.
- **Blocked or waiting** groups cards by reason. Choose **Stalled** to [inspect repeated steps](CARDS.md#check-what-needs-attention), **Awaiting approval** for decisions, or another reason to see just those cards. **Pending checks** means a local workflow check can advance on a scheduler pass. **Outside project queue** means the approved targets no longer match the project’s branches.

You can also look up a task directly.

1. Select **Open cards** to see [the project’s current work](CARDS.md#find-cards-by-workflow-details).
2. In **Cards**, use [**Search all cards**](CARDS.md#find-a-card-by-name-or-issue-number) to find a name, issue number, title, ID or link. It ignores filters and includes closed and parked work. Clear the field to restore your view. Use **Filter** to search within that view.
3. Open a card. Check its [workflow details](CARDS.md#understand-a-cards-status), links and prerequisites. While a card waits to start, **Preview** shows what it would run now. Once work begins, expand **Current route** to see the [captured pipeline](PIPELINES.md#change-a-running-pipeline), the current step and each result. Expand **Instructions** to check the saved Worker, model and prompts. A transferred card also shows its original route. Under **Sessions and runs**, choose **View log** to read an agent’s work. [Take control](CARDS.md#talk-to-a-worker) only if you intend to hold the card and send a message.
4. If there is no card, check the [issue’s label and author](CARDS.md#intake-label). Open **Stats → Runs and skips → Filter** and choose `intake` in **Scheduled job**. A new check can take several minutes.

[![Cards in a simulated project, including a task waiting on a prerequisite](images/cards.png)](images/cards.png)

## Why did work stop?

- In **Stats → Runs and skips → Filter**, narrow the list by **Status**, **Agent** or **Scheduled job**. Choose **View run** to inspect the result, session and log. Skips explain why no run began. Open **View log** beside a skip for the scheduling decision if it is still available.
- Switch to **Event journal** to see card transitions, human decisions and service actions. Choose **Filter** to search the loaded events. Try the card name or agent. Choose **Show earlier events** when available. Choose **Log** beside an event to inspect the operation that produced it.
- **Workflow → Schedules** shows the next run time for each job. **History** opens **Stats → Runs and skips** for that job. **Run now** can use model credits and publish to GitHub.
- **Stats** shows the [timeline, events and usage](SCHEDULES.md#activity-and-stats). Select **All projects** to compare busy periods. Machine readings cover the gateway and the selected projects’ scratch disks.
- **Stats → Replies** lists invalid replies by Worker, model, step, field and attempt, including ones corrected on retry. Open the log for details. Use [Test reply](PIPELINES.md#test-a-reply) on a sample to reproduce a validation problem without running an agent.

From a run log in **Stats** or **Forum**, check **Project** and **Pipeline**. [**Current pipeline**](images/run-pipeline.png) opens that project’s editable workflow. The shortcut disappears if the project is removed or the pipeline name no longer exists there. The run log still shows what the Worker used.

## Where do I change a setting?

| I want to… | Open |
| --- | --- |
| Ask the Project Manager for help or edit a model | **Workflow → Team** for [profiles, Workers and prompts](PIPELINES.md#choose-a-model-and-instructions) |
| Change who works on certain issues | **Workflow → Pipelines** for [steps and pipeline defaults](PIPELINES.md#route-issues-by-label) |
| Change what happens after a Worker returns a result | **Workflow → Pipelines** → choose a pipeline and change the [destination beside that result](PIPELINES.md#results-and-destinations). |
| Change a Worker’s instructions or available replies | **Workflow → Operations** for [prompts, choices and required fields](PIPELINES.md#edit-a-worker-step) |
| Use an updated template | **Workflow → workflow.yaml** or **Projects → project name → Settings → project.yaml** for [three-way merge and conflict help](CONFIGURATION.md#merge-a-template-update) |
| Change how often GitHub is checked | **Workflow → Schedules** for the [`intake` schedule](SCHEDULES.md#set-a-schedule) |
| Add a repository or change its destination branch | **Projects → project name → Settings → General → [Project resources](SETUP.md#several-repositories-or-apps)** |
| Change the operator, label or project Worker slots | **Projects → project name → Settings → General** for the [project configuration](CONFIGURATION.md) |
| Limit concurrent Workers across projects and one-off local tasks | [**Settings → System → Global Worker slots**](images/machine-limits.png) for the [shared limit](SCHEDULES.md#worker-slots) |
| Verify repository access or replace a key | **Projects → project name → Settings → GitHub access** for [App identities](SETUP.md#several-repositories-or-apps) and [key rotation](SETUP.md#storage-and-rotation) |
| Keep a remote copy of settings and Worker notes | **Projects → project name → Settings → Backup** for [Git sync](SETUP.md#7-back-up-or-restore-configuration) |
| Give a project a higher chance of starting the next card | **Projects → project name → Settings → General → [Project priority](SCHEDULES.md#project-priority)** |
| Change where new cards store their local checkouts | **Projects → project name → Settings → General** for the [project scratch directory](CONFIGURATION.md#project-scratch-directory) |
| Start or stop automation across projects | [**Settings → System**](images/system.png) for the [shared scheduler](SETUP.md#8-maintenance-and-repair) |
| Add or remove a GitHub App or assign a bot to a profile | [**Settings → GitHub**](images/github-settings.png) for [profile assignments](SETUP.md#assign-apps-to-profiles) |
| Change the shared Technician or Repair Service profile | **Settings → Services** for [installation Staff](TEAM.md#staff) |
| Check tools and GitHub Apps or change shared limits | **Settings → System** for [Prerequisites](SETUP.md#prerequisites) and [machine limits](SCHEDULES.md#machine-limits) |
| Review, apply or publish a fix | [**Settings → Repairs**](images/repairs.png) for the [repair record](SETUP.md#review-a-local-repair) |
| Copy a message into a support request | **Settings → Developer settings** for [Allow text selection](CONFIGURATION.md#developer-settings) |

The **Docs** link and linked terms open the public documentation separately. You can leave a setup form open while you read. Help links carry no project or form values. Remove private details from anything you share.
