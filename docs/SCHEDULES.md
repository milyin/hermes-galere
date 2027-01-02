# Schedule work and read Stats

Set recurring jobs under **Workflow → Schedules**. Follow executions in **Stats → Runs and skips**. Use **Stats** to investigate delays, machine use and reported costs.

## Scheduler and schedules

The **scheduler** is a shared Hermes cron job called `galere-pulse`. A **pulse** is one check by the gateway, normally every minute. It collects finished runs, starts eligible work, checks health and handles cleanup and backup. A **schedule** tells Galère when to request a particular agent. It can run much less often than the scheduler.

| Schedule | Agent | Default in UTC |
| --- | --- | --- |
| `intake` | GitHub Manager | Every 10 minutes, enabled |
| `plan` | Architect | Daily at 08:00, enabled |
| Installation check | Technician | Every 15 minutes, disabled |

The Architect compares all goals, orders shared work and checks for broken stacks, regressions or partial merges. If one repository landed a coordinated change and another failed, the Architect reproduces the mismatch and opens or reuses a repair issue. The first enabled job assigned **Review project plans and priorities** can also react when a [plan](CARDS.md#umbrella-issues) arrives, an operator updates it, a target revision changes or a task reaches a decision. A new assessment can run sooner when the queue has no eligible work, even if other tasks still need approvals. Repeated checks of an unchanged idle board never trigger another turn. Automatic assessments group changes within five minutes of the previous planning start when idle, or thirty minutes when work remains. They use the normal Worker slots and machine limits. There is no queue of missed planning runs.

A [report discussion](CARDS.md#decide-what-to-do-with-a-report) runs on its card, even when daily planning is off. The Architect’s turns share the project’s Worker slots and run separately from its scheduled planning pass. The Manager still needs to check GitHub for your reply. Scheduled planning leaves open investigations to their own discussions. When a report closes, the next assessment can use the recorded decision. A verified change to a waiting umbrella’s task list takes effect before the next dispatch. New umbrellas enter the project at the next Manager scan.

**Overview → Project direction** shows the ranked goals. **Latest planning log** opens the most recent available run. **Workflow → Schedules → plan → Run now** requests a fresh assessment without changing the schedule. Disabling the Architect job also stops its automatic reactions. Each [umbrella card](CARDS.md#umbrella-issues) runs its own assessment when the last subtask closes or is deleted, even with no planning schedule. The Reviewer independently checks the integrated goal before you decide whether to close it.

Turning off `intake` pauses automatic GitHub checks including approvals. It leaves existing card work eligible. **Overview → Pause project** stops new project work and lets active turns finish. Backups can still sync. **Settings → System → Stop Galère** affects every project, including collecting results. See [maintenance and repair](SETUP.md#8-maintenance-and-repair) before disabling it.

## Set a schedule

For a local digest, [add an Ollama Worker](PIPELINES.md#choose-a-model-and-instructions), keep shell access off and choose **Run the scheduled prompt**. Try “Summarize the newest commit in one sentence and include its short hash.” Use **Run now** with the schedule disabled to check the answer first. The model sees up to five recent commit subjects per checkout for up to eight checkouts. Other agents keep their own model settings. For pasted text without a project, use [a one-off local task](SETUP.md#how-ollama-runs).

1. Choose **Workflow → Schedules → New schedule** or **Edit** beside a job. Pick the GitHub Manager or a project Worker. The [merge queue](CARDS.md#merge-queues) starts automatically when an approved delivery is eligible. Prepare the shared Technician profile in **Settings → Services** and schedule its checks in **Settings → System**. For a Worker, choose **Scheduled assignment**. Use **Run the scheduled prompt** for an ordinary job. Choose **Review project plans and priorities** for a project-wide pass, then set the extra triggers for new evidence during active work and when the queue becomes idle.
2. Choose a preset or enter **Cron in UTC**. A cron expression has five fields, in order, for minute, hour, day of month, month and day of week. For example, `0 8 * * 1-5` means 08:00 UTC every weekday. `*/10 * * * *` means every ten minutes.
3. Check the next three times in your local time zone. Fixed UTC times can shift by an hour locally when daylight saving time changes.
4. Add a **Scheduled prompt** with the purpose of this run and the evidence to publish. A scheduled Worker starts a fresh session with its [project memory](PIPELINES.md#worker-memory). Clear **Run automatically on this schedule** to test a job manually first. Choose **Apply to draft**, then **Save changes**.
5. On an active project, **Run now** requests a real turn, even for an off schedule. Check for model charges and possible GitHub writes first. Use **History** beside the job to open its entries in **Stats → Runs and skips**.

## Worker slots

A **slot** lets one Worker run at a time. Card turns, replies to queued messages and scheduled Workers each use one slot while they run. Staff run separately.

- **Projects → project name → Settings → General → Worker slots** limits one project. The default is one.
- **Settings → System → Global Worker slots** limits the total across all projects and [one-off Ollama tasks](SETUP.md#how-ollama-runs) on this installation. Zero disables the shared limit. Enter a positive whole number and choose **Save installation settings** to set a shared limit.

Both limits apply. Suppose each project has two slots and the global limit is three. If one project is using two slots, a second project can use one. **Overview → Processing → Stats · Worker slots** shows project usage and, when enabled, the installation total. Lowering a limit lets active turns finish. New project Workers need room under both limits.

Card priorities apply within each project. The scheduler checks projects in creation order, so a busy project can keep using all the shared slots. Set that project’s limit below the global limit to leave room for other projects.

[![System settings with a shared limit of three Workers](images/machine-limits.png)](images/machine-limits.png)

If either limit is full, ready cards and queued messages wait. A standalone Ollama task uses one global slot and no project slot. If the global limit is full, retry the command when a slot is free. A scheduled occurrence or **Run now** request that cannot start is skipped. When the previous instance of a job is still running, Galère also skips the next occurrence. Skips create no backlog. Check the reason in **Stats → Runs and skips** before trying again.

The gateway can check just before a job becomes due. Galère allows the next check to start the latest occurrence up to one polling interval plus 15 seconds late. With one-minute polling, a 10:00 intake can still start at 10:01:04. If the job runs every minute, only the 10:01 occurrence is eligible at that time. Earlier ones appear as missed. A profile reload or cleanup during the same check does not shorten this window.

## Project priority

Set **Projects → project name → Settings → General → Project priority** to a whole number from 1 to 9999. New projects and existing projects without this setting default to 1.

For each card start, Galère draws a project at random. Each eligible project’s chance is its priority divided by the sum of the eligible projects’ priorities. If two projects have priorities of 9 and 1, their chances are 90% and 10% while both can start work. If the first project runs out of ready cards or free slots, the second gets the next start.

The scheduler draws again after every start, so actual counts can vary. The size of a project’s queue does not affect its chances. [Card priority and dependencies](CARDS.md#priority-and-dependencies) still determine the order within each project. Scheduled jobs keep their own timing.

[![Project settings for a simulated project with two Worker slots and priority 9](images/project-priority.png)](images/project-priority.png)

## Machine limits

**Settings → System** applies to all projects. The default limits prevent new Staff and Worker starts when available memory is below 1,024 MiB, free disk space is below 2,048 MiB or CPU use reaches 95%. Card starts also require the same free space on their [scratch disk](CONFIGURATION.md#project-scratch-directory). Low free space affects cards on that disk. Losing access to the configured scratch directory pauses the project. Active turns can finish. Low disk space can also trigger [automatic parking](CARDS.md#automatic-parking-when-disk-space-is-low) of waiting cards on the affected disk. Check machine use before increasing the slot count.

To pause new starts when a CPU gets hot, set [**CPU temperature limit (°C)**](images/machine-limits.png) under **Before starting work**. Galère compares the hottest CPU sensor with this limit at each launch check. Work can start again when all available readings fall below the limit. The check is off by default (zero) and skipped when no CPU reading is available.

To spread Codex use over time, set [**Codex quota allowance (%)**](images/machine-limits.png) under **Before starting work**. Zero turns pacing off (the default). Enter a positive whole number and choose **Save installation settings**. Galère multiplies the allowance by the fraction of each account window that has elapsed. New Codex turns can start only while usage is **below** that threshold in every measured window.

For example, after one day of a seven-day window, suppose you have used 10%. An allowance of 100% permits about 14.29% by then, so the weekly check passes. At 50% the threshold is about 7.14%, so the Worker waits. Values above 100% let you use quota earlier. They do not increase the provider’s quota.

Codex Workers, scheduled GitHub Manager scans and scheduled Technician checks share the same allowance when Staff use the ChatGPT or Codex subscription (`openai-codex`). Galère checks the Staff provider override first. For a blank or `auto` selection, it checks the managed Hermes profile. Other providers can still start. Queued Forum replies and local repair reviews get the first available turn on their Staff profile, ahead of routine schedules.

When pacing is on and Galère has a valid reading, Codex Workers across all projects have priority over routine Staff schedules sharing their account. Galère skips an automatic check if a Worker is waiting to start, started during the current scheduler pass, or is ready and waiting for a slot or the allowance. This includes scheduled work, planning triggered by new evidence and replies to queued messages. Cards waiting for a scratch disk, a prerequisite or a quiet host do not keep scans from starting. **Stats → Runs and skips** shows **Codex Workers had priority**. With a fresh reading and no waiting work, a scan can run alongside an active Worker. **Run now** still checks the allowance and can request a turn directly.

Set **Codex quota recheck (minutes)** under **Settings → System** to change the regular interval. The default is 15 minutes. A value of 1 checks on every one-minute pass. Machine readings, work on other providers and the merge queues keep their normal schedule.

When usage reaches the line, Galère calculates the earliest time **all** measured windows would allow another start at the current usage. Equality still means wait. An exhausted window must reset. The gateway checks again on its first pass at or after the expected pickup or the next regular check, whichever comes first. Each reading can move the estimate, including when another application uses the account. While waiting, Galère keeps cards queued without recording the same refusal every minute.

Scheduled Staff also check the managed Hermes profile when due. Each blocked profile waits for its own expected pickup or recheck interval, whichever comes first. With a 10-minute intake schedule and a 15-minute quota interval, the next scan skips the check and the one after that can check again.

A change to profile settings or adding or removing a login file triggers a fresh check when due. Routine login refreshes and CLI polls leave a blocked profile’s wait in place. If you switch accounts within an existing login file, use **Run now** for an immediate check. Galère can read the CLI on demand to compare live accounts. Quota checks do not start a model turn.

To leave time for health checks before Hermes stops the scheduler process, Galère starts routine profile checks during the first minute of each scheduler pass. If several checks are slow, the remaining schedules stay due. Galère considers them oldest first on the next pass, using the usual rules for missed occurrences.

Galère compares account IDs in memory during the scheduler check. It saves only the numeric quota windows from the CLI. When the IDs match, all valid limits from both readings apply. For example, a short window reported by Hermes cannot cancel a weekly limit reported by the CLI. Different accounts follow their own usage. If either ID is unavailable, Galère gives Workers priority and uses the Hermes reading, falling back to the CLI when Hermes has no usable window.

If a regular CLI recheck fails while work is waiting, Galère keeps the previous pickup until a new reading arrives or that time is reached. The chart leaves a gap for the failed check. Without a usable reading, window duration and future reset time, Galère skips that window’s check.

Active turns can finish, and new Workers between checks share the last reading. A longer interval can let usage rise further above the line. Waiting cards keep their place without occupying slots. **Stats → Runs and skips** shows quota waits for schedules and **Run now** requests. Galère checks again at the next scheduled time. It does not replay skipped scans.

A missing or invalid Worker reply triggers up to two resends by default. The Worker checks its session, local checkouts and publications first. It returns an existing result or finishes any missing work. If the attempts fail, the card stalls. Check the log, correct the cause and choose **Retry step** to preserve its session. The default turn timeout is 50 minutes. Increasing it can outlast the one-hour GitHub installation token.

An explicit Codex policy rejection stops a card immediately. Galère alerts the operator in Forum and skips automatic resends. [Check the rejection and recover any published work](CARDS.md#retry-park-restart-or-delete) before proceeding.

Galère counts scheduled failures and skips across services, excluding pauses and waits for Codex quota or Worker priority. By default six misses in 60 minutes trigger a [Repair Service](TEAM.md#repair-service) incident. Investigate overlapping schedules, missing tools and resource constraints before changing the threshold.

## Activity and Stats

### Find a run

Open **Stats** to inspect the project selected in the [WebApp header](WEBAPP.md#what-belongs-to-a-project). The selection applies to all six tabs. Choose **All projects** to compare projects and see installation activity. A link from a project opens that project’s history. **Runs and skips** lists the newest starts first, one row per actual turn or skipped occurrence. A retry or a conversation with a Worker can add another row to the same card. The latest page updates automatically. Choose **Earlier runs** to inspect older entries.

- Choose **Filter** and use **Find runs** to search the history for a card name, title, ID, link, pipeline, operation, result or error. Narrow the list by agent, trigger, status, scope and scheduled job. Switching tabs keeps the run filters and page for each project selection. **Filter → Clear** returns to the complete list.
- Use **Trigger → Repair reassessment** for automatic post-update tests. The [repair notebook](SETUP.md#review-a-local-repair) records the decision even when the run log expires.
- Use **Trigger → Forum mention** for Staff turns requested through [Forum](FORUM.md). Select the topic title to read the discussion. A mention stays queued while the profile is busy. The run appears here once reserved.
- Choose **View run** for the log, events, model, input and result details. Open a card from its title. After deletion, [**Run events**](images/archived-run-events.png) still shows the card name beside each event. **Skipped** means the job never started. Read the reason and follow **View log** if the diagnostic entry is still available.
- Use **Event journal** for changes between runs, such as a card being parked, a dependency update or a backup. [Cleanup events](images/scratch-cleanup.png) show whether Galère tried to remove a card scratch directory or a scheduled job directory. Choose **Filter** to search the events already loaded. Load earlier events to search further back.

[![Runs and skipped starts for a simulated project, with the Filter button and log links](images/runs.png)](images/runs.png)

### Investigate a time interval

The interval controls apply to **Timeline**, **Events**, **Usage** and **Replies**. **Runs and skips** and **Event journal** have their own history controls. Choose an interval and use the **Earlier** and **Later** arrows to move by one interval. Every timeline row shares the time scale at the top. The current interval ends at **Now**. On **Timeline**, **Later** can also take you into the future. Select **Now** to return to the current interval.

To follow live work, choose **Stats · Worker slots** under **Processing** in **Projects** or on the project’s **Overview**. This opens [**Timeline** with the project and **Tasks** expanded](images/running-cards.png). **Running tasks only** beside the interval keeps each card with a running turn visible once, including its earlier activity in that interval. The slot figure shows occupied slots against the project limit. A reservation or a scheduled Worker can occupy a slot without a running card. Verification retries have already released their slot and stay out of the filtered tasks. The checkbox leaves scheduled runs, slot tracks and charts unchanged.

With the filter on, a finished task disappears on the next refresh. If its row had keyboard focus, focus moves to **Running tasks only**. If you’re inspecting a run, the dialog stays open. Press **Escape** to return to the same lane or, if it disappeared, to the checkbox. Press **Space** on the checkbox to see the finished task again in the same project and interval.

[![Running tasks only has keyboard focus after the last task finishes](images/running-task-focus.png)](images/running-task-focus.png)

- **Timeline** places time across the screen. Select a project name on the left to fold or expand its rows. Within each project, select **Tasks** for cards, **Runs** for scheduled jobs and Staff lanes (including Forum turns by role) or **Stats** for Worker slots. You can also focus a heading and press **Enter** or **Space**.
  - Each project has a separate block. Hover over a shortened heading to read the full name. Reopening a project restores its section choices. [Folding Tasks](images/stats-navigation.png) leaves other projects unchanged.
  - In **All projects**, **Installation Staff** groups runs for the whole installation. Use **Shared statistics** to hide or show token estimates, remaining quota and machine health together. Folding preserves the selected project, interval and token totals.
  - Select the card name to copy it, or select the title to open the card. The second line shows the [latest outcome, current step, run, holds and unmet prerequisites](CARDS.md#understand-a-cards-status), even when the blocks show an earlier interval. Hover over the title for the card name and full title, time spent working and waiting in this interval, current disk usage and token usage. As in **Usage**, the token count sums available reports for entire runs that overlap the interval.
  - Thin vertical lines on a task mark status changes. Select a mark or focus the lane and press **Enter**. If several events coincide, choose **Inspect** beside a change or run. **Escape** returns to that choice, then to the lane.
  - [Status change](images/status-change.png) shows the local time to the second, the action or outcome, the steps recorded at that time and who initiated it. For example, when a Developer returns `ready`, the mark shows the move from `develop / develop` to `develop / review`. The Developer initiated the change and the scheduler recorded it. A missing initiator appears as **Unknown**. Restarting a card leaves earlier marks in place.
  - For a [verified approval](images/verified-approval.png) or [request for revisions](images/verified-feedback.png) on GitHub, **Initiated by** shows **Operator** and **Recorded by** shows **GitHub Manager**. Inspect the later completion separately to see who closed the card locally. An automatic return for a conflict names the service that detected it. Older decisions without a recorded initiator show **Unknown**.
  - Changes at the same instant appear in journal order. For example, when a check finds a conflict, inspect both the move from Check to Decision and the immediate return to Develop. The card can pass through Decision without waiting for approval.
  - A benchmark marks each wait for a quiet host and each resumption. If **Repair Service** clears the wait, the mark shows **Open** at the time the repair took effect. A busy CPU sample while the card is already waiting leaves no mark. If the resumed Worker loses its reply, the return to waiting gets a new mark.
  - If a stop takes time, the [Stalled mark](images/recovered-stall.png) appears when the scheduler stops the card. The mark identifies who requested the stop even if you zoom past the request. An applied stop from **Repair Service** identifies that service. Proposing a repair alone leaves no mark. Automatic retries get one stall mark when the retry limit is reached. You can still inspect it after **Retry**. If a required task reopens, the umbrella’s return to `tasks` also stays visible after work resumes.
  - A [queued step change](images/queued-approval.png) shows where an operator’s edit moved the card. If the workflow [reuses a step name](images/reused-step.png), compare **From** and **To** to see Work change to Approval. Sending a second reply to the same Worker adds no mark if the card stays at the same step and status. Renaming a card or choosing a pipeline for a future restart leaves its current step unchanged. A circular plan gets one **Blocked** mark even if several scans flag it. When a workspace check sends a card back to Review, the mark shows which step it left.
  - To see what used a project’s slots, fold **Tasks** and **Runs** and leave **Stats** open. Each block represents a Worker run from a card or job. Select it to inspect the run. Staff, skipped jobs and refused starts use no slots.
  - Overlapping runs appear on separate tracks. **Peak** shows the most Workers running at once in this interval. **Limit** is the project’s current setting. A track can show different Workers as slots become free.
  - Read the token count beside a lane when a block is too narrow. The lane adds whole reports for all its overlapping runs. A question mark on a compact count flags a gap. To inspect each turn, focus the lane and press **Enter** or **Space**. If several events share it, choose **Inspect** beside a turn for its full count. **Escape** returns to the list.
  - In **All projects**, Technician and Repair Service belong to **Installation Staff** even when they answer a project Forum topic. **Standalone Ollama** shows one-off local runs under the agent name **Local**. They use no project slot. You can still inspect these runs while **Shared statistics** is folded. Direct Hermes and CLI chats outside Galère create no run here.
  - **Card disk now** shows the latest size of the [whole card scratch directory](CARDS.md#sessions-and-card-scratch-directories) alongside the run’s token count. Every run on the same card shares this reading, even in past intervals. Scheduled jobs have no card scratch directory.
  - **Estimated tokens** stacks a color for each agent. Point to a time or focus the chart and use the arrow keys to see each agent’s share. Galère spreads the total evenly across each run because individual calls have no timestamps in the timeline. Only the part inside the selected window contributes. The chart omits runs without reports and counts each run once even when it appears in two lanes.
  - **Machine health** shows the current CPU usage and temperature limits and the minimum available memory and free disk space from [Settings → System](#machine-limits). Each dashed red line starts with its limit in %, °C or MiB. The same limits appear over earlier readings. Setting a limit to zero hides both the line and its label.
  - **Free disk** shows available space in MiB below the CPU chart. If card checkouts use another device, the chart labels distinguish **Hermes free disk** from **Scratch disk free space**. Projects sharing a device share one chart in **All projects**. A settings change can leave cards on more than one device.
  - **CPU temperature** appears when the interval includes CPU readings. Each line tracks one sensor in °C. Point to a time or use the arrow keys to see each reading and the maximum across sensors at that time. A gap means the sensor had no reading. All sensors share one dashed red line when the temperature limit is enabled.
  - **Codex quota remaining** shows the percentage left in each reported account window. With [pacing enabled](#machine-limits), [**Codex quota used**](images/stats.png) plots usage as a solid line and the amount allowed so far as a dashed red line. The current allowance applies to past readings too. Point to a time or use the arrow keys to compare both values. A dash in the legend means the window timing was unavailable. A reset or a missed reading breaks the lines. Machine readings between quota polls leave them connected.
  - **Expected pickup** appears on the left of the [current timeline](images/quota-polling.png) beside the window holding up new work. It estimates when quota should allow a start if usage stays unchanged. Use **Later** to see the vertical bar in the [future interval](images/quota-pickup.png). If the bar is several intervals away, **Show pickup** jumps to it without changing the scale. The next check can come sooner. Stats updates the estimate after each check and hides it in past intervals. Other limits, dependencies and the scheduler interval can delay the actual start.
- **Events** gives a list for the same interval. Use it when blocks overlap or when you prefer text. Choose [**Filter**](images/event-filter.png) to search by agent, card name, card ID, status change or reason. Search for `Status change` to see just the marks. **Clear** brings back all events in the interval. Choose **Done** before you **Inspect** an event. If a launch was refused for low scratch disk space, [inspect the event](images/scratch-refusal.png) to compare the free space with the configured minimum.
- [**Replies**](images/reply-errors.png) lists each rejected Worker reply, the card name for card runs, the error category and field, the pipeline step, the Worker and model settings, and the final outcome. Use **View log** to inspect the redacted reply and the correction. A corrected attempt stays visible. Provider outages are recorded separately in **Stats → Event journal**.
- [**Usage**](images/agent-usage.png) shows each agent’s share of runs, working time, tokens, cost, rework and resends. Each pie shows a total and lists each contributing agent’s value and percentage. A metric appears only if its total is positive.
  - **All projects** combines agents with the same name. Select a project to see its shares or use the table below the charts to compare exact values by project.
  - Working time counts only the selected interval. Waiting time covers the rest of a card’s life in that window. Token and cost totals use available reports for entire overlapping runs. A dash in Cost means cost data is missing. Adjacent windows can both include the same run.

### Read token counts

A plain **0** is a measured zero. **Missing** means there was no usable report. **Partial** means some usage is missing. For example, if one call reported 48 tokens and a retry reported only its input, the run contributes **48 · partial**. With only input there is no total to add. **Unknown** marks ambiguous counts, including older runs with no evidence of completeness. **Pending** means work is still in progress. A merge check uses no model and shows a dash.

When reports have gaps, the chart and **Usage** flag the selection as incomplete. Percentages describe the available counts. The warning remains even when no agent has a positive count for a token pie. Use **Events** to find individual reports or select a project to check its totals separately.

For a 45-second run with 1,200 tokens, a window covering the last 15 seconds shows about 400 in **Estimated tokens** and 1,200 in **Usage**. A run that only touches an edge contributes nothing. An instantaneous report belongs to the window starting at that instant.

Time before a Worker starts counts as waiting. If a launch fails before the Worker takes the assignment, **Runs and skips** retains the failure. It adds no work, run or missing report to the timeline or **Usage**. A Worker that starts and then fails still contributes its working time and any reported tokens.

While Galère checks a saved reply, **Events**, **Inspect** and [**View session**](images/verification-session.png) show **Verifying reply** and the original Worker duration. For example, seven seconds of work followed by an hour of verification still shows **7s** and counts the saved 20 tokens once. The retry uses no Worker slot.

[![Four short Forum turns contribute 801 project tokens and 357 installation tokens. A standalone Ollama run adds 42 for 1,200 overall.](images/token-lanes.png)](images/token-lanes.png)

[![Stats timeline for a simulated Galère project, with status changes, Worker runs, Codex usage and allowance lines, and machine readings](images/stats.png)](images/stats.png)

## Diagnostic log

Choose **Logs** in the header to see recent operations across the installation. **View diagnostic log** beside a check opens the relevant history, newest first. The log in **Start automation** covers the current attempt, so you can see which steps succeeded after a retry. It refreshes while open. Closing the log leaves the operation running. Use **Show all operations** to see earlier attempts or related work, such as a scheduler check just before a backup.

| To investigate | Where to look |
|---|---|
| Startup stopped | Open the log in **Start automation**. Find the first failed step in the checklist. Check its time, build and result. Follow the fix beside the failed item. |
| No new tasks | Choose **Settings → System → View scheduler log**. Then check **Stats → Runs and skips** for the intake job, including reasons for skipped runs. |
| A plugin update failed | Open **Settings → Updates → View installations** for the failed step and reason. Check **View update checks** for source or network problems. Use `hermes galere-check` to confirm the installed revision before retrying. |
| A profile still runs the earlier version | Open **Settings → Updates → Verify a Galère update → View profile reloads**. Wait for any active turn to finish and [verify the update](SETUP.md#verify-an-update). |
| An agent is busy or failed | Choose **View log** on the run in Overview or on the card. In **Stats → Runs and skips**, choose **View run**. **History** in Schedules filters the list for that job. |
| Reply received | The supervisor has saved the result. Wait for the next scheduler check to apply it and release the slot. |
| Backup failed | Choose **Projects → project name → Settings → Backup → View sync log**. Review the failed Git step and the sync status before retrying. |

In **Stats → Event journal**, **Log** beside a background event opens the exact operation that produced it. A skipped job can link to the scheduler check or manual start that recorded the skip. The link disappears once the entry expires.

The operation history keeps the latest 100 actions and eight scheduler checks. It lists step names, timing, outcomes and build identifiers. **No confirmation** means the WebApp lost the reply or an operation has gone three minutes without a progress update. Check the current state before repeating an action. Key import status stays in the current tab. The operation history omits file contents, prompts, credentials and external responses. Agent session output can contain private repository details.

## History and retention

The installation keeps local session output and resource samples for up to 30 days within a shared 512 MiB budget by default. Session logs for new turns include the prompt sent to the agent when available. Galère redacts known credentials and omits the prompt for operator conversations and template resolution. Active logs are protected. A [merge proposal](CONFIGURATION.md#merge-a-template-update) is available for up to 24 hours for the same draft and saved revision. Older details can expire before their administrative events and run summaries. Ollama input and output counts measure local inference. Galère uses the redacted session logs for follow-up questions. Codex and Copilot maintain their own histories. Copilot reports cumulative session usage. Galère counts the difference for each run when it can identify a single turn. Usage can be incomplete after direct terminal conversations or missing reports. Treat all logs as sensitive and remove private information before sharing them.

If the gateway restarts, allow it to reconcile active processes before retrying work. A Worker can survive the restart. Check **Settings → System**, then **Stats → Runs and skips**. If the gateway has stopped checking in, [troubleshoot the scheduler](SETUP.md#9-troubleshooting).
