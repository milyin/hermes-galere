# Find your way around the WebApp

Open **Galère** in the Hermes sidebar. On your first visit, complete [Prerequisites](SETUP.md#prerequisites). Use **Set up GitHub App** in the table to give Galère a bot identity. Once the checks pass, choose **Connect a project** to [add a repository](SETUP.md#enter-repository-details) or **Restore backup** to [recover a configuration](SETUP.md#7-back-up-or-restore-configuration). The other project pages appear after you connect.

## What belongs to a project?

Use **Overview** for decisions and progress, **Cards** for the work queue, **Runs** for individual turns and **Stats** for the timeline and usage. [**Forum**](FORUM.md) shows conversations across projects and the installation. **Workflow** defines how the team works. **Project** connects that workflow to repositories.

**Settings** in the header applies across projects. Use **System** to check prerequisites, start or stop Galère and change machine limits. **Services** manages the shared Technician and Repair Service profiles. **Repairs** lists proposed fixes and controls publication. Open **Updates** to [update Galère](SETUP.md#verify-an-update) and review each project’s prompts and templates. The last tab, **Developer settings**, controls text selection in this browser.

## Is this the right project?

Choose the project at the top. Check the repository names and target branches under its name. One project can cover several repositories. Projects with identical names show a short ID in the selector.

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

**Your Forum topics** shows open or unread discussions involving you. Select a topic title to read the conversation and reply. A card link takes you directly to the affected task. To involve someone else, [mention them in your reply](FORUM.md#invite-someone).

**Needs your decision** collects requests from **all projects**. Check the project name above the request. **View card** can switch the selected project.

- Choose **Review result** to inspect a proposed change or read the [independent review of an umbrella goal](CARDS.md#umbrella-issues). [Approve or request changes](CARDS.md#approval-and-delivery) on GitHub with your operator account.
- Choose **Read proposal and reply** to [discuss an investigation](CARDS.md#decide-what-to-do-with-a-report). Reply on the issue. Approving the plan lets the team apply it and close the investigation.
- For a local patch proposal, open its Forum topic and choose **View repair record**. Review the [test results and rollback plan](SETUP.md#review-a-local-repair) before installing it.

[![Overview of a simulated project showing pending decisions and two busy Worker slots](images/overview.png)](images/overview.png)

## Where is my task?

1. In **Overview**, select **Open cards** for current work, **Awaiting approval** for results or plans awaiting your decision, or **Blocked or waiting** for tasks with an obstacle. **Worker slots** opens **Stats**.
2. Open **Cards → Filter** and search for a card name, title, ID or issue URL. Choose **Select all** to include closed and parked work in the search. **Restore defaults** clears the search and returns to open cards.
3. Open a card. Check its [workflow details](CARDS.md#understand-a-cards-status), links and prerequisites. While a card waits to start, **Preview** shows what it would run now. Once work begins, expand **Current route** to see the [captured pipeline](PIPELINES.md#change-a-running-pipeline), the current step and each result. Expand **Instructions** to check the saved Worker, model and prompts. A transferred card also shows its original route. Under **Sessions and runs**, choose **View log** to read an agent’s work. [Take control](CARDS.md#talk-to-a-worker) only if you intend to hold the card and send a message.
4. If there is no card, check the [issue’s label and author](CARDS.md#intake-label). Open **Runs → Filter** and choose `intake` in **Scheduled job**. A new check can take several minutes.

[![Cards in a simulated project, including a task waiting on a prerequisite](images/cards.png)](images/cards.png)

## Why did work stop?

- In **Runs → Filter**, narrow the list by **Status**, **Agent** or **Scheduled job**. Choose **View run** to inspect the result, session and log. Skips explain why no run began. Open **View log** beside a skip for the scheduling decision if it is still available.
- Switch to **Event journal** to see card transitions, human decisions and service actions. Choose **Filter** to search the loaded events. Try the card name or agent. Choose **Show earlier events** when available. Choose **Log** beside an event to inspect the operation that produced it.
- **Workflow → Schedules** shows the next run time for each job. **History** opens Runs for that job. **Run now** can use model credits and publish to GitHub.
- **Stats** shows the [timeline, events and usage](SCHEDULES.md#activity-and-stats). Select **All projects** to compare busy periods. Machine readings cover the gateway and the selected projects’ scratch disks.
- **Stats → Replies** lists invalid replies by Worker, model, step, field and attempt, including ones corrected on retry. Open the log for details. Use [Test reply](PIPELINES.md#test-a-reply) on a sample to reproduce a validation problem without running an agent.

## Where do I change a setting?

| I want to… | Open |
| --- | --- |
| Ask the Project Manager for help or edit a model | **Workflow → Team** for [profiles, Workers and prompts](PIPELINES.md#choose-a-model-and-instructions) |
| Change who works on certain issues | **Workflow → Pipelines** for [steps and pipeline defaults](PIPELINES.md#route-issues-by-label) |
| Change what happens after a Worker returns a result | **Workflow → Pipelines** → choose a pipeline and change the [destination beside that result](PIPELINES.md#results-and-destinations). |
| Change a Worker’s instructions or available replies | **Workflow → Operations** for [prompts, choices and required fields](PIPELINES.md#edit-a-worker-step) |
| Use an updated template | **Workflow → workflow.yaml** or **Project → project.yaml** for [three-way merge and conflict help](CONFIGURATION.md#merge-a-template-update) |
| Change how often GitHub is checked | **Workflow → Schedules** for the [`intake` schedule](SCHEDULES.md#set-a-schedule) |
| Add a repository or change its destination branch | **Project → General → [Project resources](SETUP.md#several-repositories-or-apps)** |
| Change the operator, label or project Worker slots | **Project → General** for the [project configuration](CONFIGURATION.md) |
| Limit concurrent Workers across projects and one-off local tasks | [**Settings → System → Global Worker slots**](images/machine-limits.png) for the [shared limit](SCHEDULES.md#worker-slots) |
| Verify repository access or replace a key | **Project → GitHub access** for [App identities](SETUP.md#several-repositories-or-apps) and [key rotation](SETUP.md#storage-and-rotation) |
| Keep a remote copy of settings and Worker notes | **Project → Backup** for [Git sync](SETUP.md#7-back-up-or-restore-configuration) |
| Give a project a higher chance of starting the next card | **Project → General → [Project priority](SCHEDULES.md#project-priority)** |
| Change where new cards store their local checkouts | **Project → General** for the [project scratch directory](CONFIGURATION.md#project-scratch-directory) |
| Start or stop automation across projects | [**Settings → System**](images/system.png) for the [shared scheduler](SETUP.md#8-maintenance-and-repair) |
| Add or remove a GitHub App or assign a bot to a profile | [**Settings → GitHub**](images/github-settings.png) for [profile assignments](SETUP.md#assign-apps-to-profiles) |
| Change the shared Technician or Repair Service profile | **Settings → Services** for [installation Staff](TEAM.md#staff) |
| Check tools and GitHub Apps or change shared limits | **Settings → System** for [Prerequisites](SETUP.md#prerequisites) and [machine limits](SCHEDULES.md#machine-limits) |
| Review, apply or publish a fix | [**Settings → Repairs**](images/repairs.png) for the [repair record](SETUP.md#review-a-local-repair) |
| Copy a message into a support request | **Settings → Developer settings** for [Allow text selection](CONFIGURATION.md#developer-settings) |

The **Docs** link and linked terms open the public documentation separately. You can leave a setup form open while you read. Help links carry no project or form values. Remove private details from anything you share.
