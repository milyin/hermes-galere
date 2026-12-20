# Schedule work and read Stats

Use **Schedules** to control when agents check a project. Use **Activity** to follow decisions and **Stats** to investigate delays, machine use and reported costs.

## Scheduler and schedules

The **scheduler** is a shared Hermes cron job called `galere-pulse`. A **pulse** is one check by the gateway, normally every minute. It collects finished runs, starts eligible work, checks health and handles cleanup and backup. A **schedule** tells Galère when to request a particular agent. It can run much less often than the scheduler.

| Schedule | Agent | Default in UTC |
| --- | --- | --- |
| `intake` | GitHub Manager | Every 10 minutes, enabled |
| `plan` | Architect | Daily at 08:00, enabled |
| Installation check | Technician | Every 15 minutes, disabled |

The Architect compares all goals, orders shared work and checks for broken stacks, regressions or partial merges. If one repository landed a coordinated change and another failed, the Architect reproduces the mismatch and opens or reuses a repair issue. The first enabled job assigned **Review project plans and priorities** can also react when a [plan](CARDS.md#umbrella-issues) arrives, an operator updates it, a target revision changes or a task reaches a decision. A new assessment can run sooner when the queue has no eligible work, even if other tasks still need approvals. Repeated checks of an unchanged idle board never trigger another turn. Automatic assessments group changes within five minutes of the previous planning start when idle, or thirty minutes when work remains. They use the normal Worker slots and machine limits. There is no queue of missed planning runs.

A [report discussion](CARDS.md#decide-what-to-do-with-a-report) runs on its card, even when daily planning is off. The Architect’s turns share the project’s Worker slots and run separately from its scheduled planning pass. The Manager still needs to check GitHub for your reply. Scheduled planning leaves open investigations to their own discussions. When a report closes, the next assessment can use the recorded decision. A verified change to a waiting umbrella’s task list takes effect before the next dispatch. New umbrellas enter the project at the next Manager scan.

**Overview → Project direction** shows the ranked goals. **Latest planning log** opens the most recent available run. **Schedules → plan → Run now** requests a fresh assessment without changing the schedule. Disabling the Architect job also stops its automatic reactions. Each [umbrella card](CARDS.md#umbrella-issues) runs its own assessment when the last subtask closes or is deleted, even with no planning schedule. The Reviewer independently checks the integrated goal before you decide whether to close it.

Turning off `intake` pauses automatic GitHub checks including approvals. It leaves existing card work eligible. **Overview → Pause project** stops new project work and lets active turns finish. Backups can still sync. **Settings → Installation → Disable scheduler** affects every project, including collecting results. See [maintenance and repair](SETUP.md#8-maintenance-and-repair) before disabling it.

## Set a schedule

1. Choose **Schedules → New schedule** or **Edit** beside a job. Pick the GitHub Manager or a project Worker. The Merger needs an approved card. Configure the shared Technician separately in **Settings → Installation**. For a Worker, choose **Scheduled assignment**. Use **Run the scheduled prompt** for an ordinary job. Choose **Review project plans and priorities** for a project-wide pass, then set the extra triggers for new evidence during active work and when the queue becomes idle.
2. Choose a preset or enter **Cron in UTC**. A cron expression has five fields, in order, for minute, hour, day of month, month and day of week. For example, `0 8 * * 1-5` means 08:00 UTC every weekday. `*/10 * * * *` means every ten minutes.
3. Check the next three times in your local time zone. Fixed UTC times can shift by an hour locally when daylight saving time changes.
4. Add a **Scheduled prompt** with the purpose of this run and the evidence to publish. A scheduled Worker starts a fresh session with its [project memory](PIPELINES.md#worker-memory). Clear **Run automatically on this schedule** to test a job manually first. Choose **Save changes**.
5. On an active project, **Run now** requests a real turn, even for an off schedule. Check for model charges and possible GitHub writes first. Check **Recent runs and skips** and **Activity** for the outcome.

## Worker slots

A **slot** is capacity for one Worker invocation in a project. **Settings → Project → Worker slots** defaults to one. Card turns, scheduled Workers and conversations use slots. Staff run separately. Projects have independent limits. Extra slots can increase machine use and cost.

If all slots are busy, a ready card waits. A scheduled occurrence that cannot start is skipped. When the previous instance of a job is still running, Galère also skips the next occurrence. Skips create no backlog. Check the reason before choosing **Run now**.

The gateway can check just before a job becomes due. Galère allows the next check to start the latest occurrence up to one polling interval plus 15 seconds late. With one-minute polling, a 10:00 intake can still start at 10:01:04. If the job runs every minute, only the 10:01 occurrence is eligible at that time. Earlier ones appear as missed. A profile reload or cleanup during the same check does not shorten this window.

## Machine limits

**Settings → Installation** applies to all projects. The default limits prevent new Staff and Worker starts when available memory is below 1,024 MiB, free disk space is below 2,048 MiB or CPU use reaches 95%. Active turns can finish. Check machine use before increasing the slot count.

A missing or invalid Worker reply triggers up to two resends by default. The Worker checks its session, workspace and publications first. It returns an existing result or finishes any missing work. If the attempts fail, the card stalls. Check the log, correct the cause and choose **Retry step** to preserve its session. The default turn timeout is 50 minutes. Increasing it can outlast the one-hour GitHub installation token.

Galère counts scheduled failures and skips across services, excluding skips due to pause. By default six misses in 60 minutes trigger a [Repair Service](TEAM.md#repair-service) incident. Investigate overlapping schedules, missing tools and resource constraints before changing the threshold.

## Activity and Stats

Use **Activity** to trace what happened to a card or a job. Check timestamps, the named agent and the last result before retrying. In **Stats**, choose the project or **All projects**, an interval and an earlier time window. Use **Now** to return to the current interval.

- **Timeline** places time across the screen. Each card or job has a lane. Inspect a block to see which agent ran. Compare gaps with skipped starts, available slots and machine readings.
- **Events** gives a list for the same interval. Use it when blocks overlap or when you prefer text.
- **Replies** lists each rejected Worker reply, the error category and field, the pipeline step, the Worker and model settings, and the final outcome. Use **View log** to inspect the redacted reply and the correction. A corrected attempt stays visible. Provider outages are recorded separately in Activity.
- **Usage** counts working time inside the interval. Waiting time covers the rest of a card’s life in that window. Token and cost totals use available reports for entire overlapping runs. A dash means cost data is missing. Adjacent windows can count the same run’s reported cost twice.

[![Stats timeline for a simulated Galère project, with Worker runs and machine readings](images/stats.png)](images/stats.png)

## Diagnostic log

Choose **Logs** in the header to see recent operations across the installation. **View diagnostic log** beside a check opens the relevant history, newest first. The log in **Start automation** covers the current attempt, so you can see which steps succeeded after a retry. It refreshes while open. Closing the log leaves the operation running. Use **Show all operations** to see earlier attempts or related work, such as a scheduler check just before a backup.

| To investigate | Where to look |
|---|---|
| Startup stopped | Open the log in **Start automation**. Find the first failed step in the checklist. Check its time, build and result. Follow the fix beside the failed item. |
| No new tasks | Choose **Settings → Installation → View scheduler log**. Then check **Schedules → Recent runs and skips** for the intake job, including reasons for skipped runs. |
| A profile still runs the earlier version | Open **Settings → Installation → View profile reloads**. Wait for any active turn to finish and [verify the update](SETUP.md#verify-an-update). |
| An agent is busy or failed | Choose **View log** on the run in Overview or on the card. In **Activity**, use **Log** beside the event. **View run log** in Schedules opens the same output. |
| Reply received | The supervisor has saved the result. Wait for the next scheduler check to apply it and release the slot. |
| Backup failed | Choose **Settings → Backup → View sync log**. Review the failed Git step and the sync status before retrying. |

In **Activity**, **Log** beside a background event opens the exact operation that produced it. A skipped job can link to the scheduler check or manual start that recorded the skip. The link disappears once the entry expires.

The operation history keeps the latest 100 actions and eight scheduler checks. It lists step names, timing, outcomes and build identifiers. **No confirmation** means the WebApp lost the reply or an operation has gone three minutes without a progress update. Check the current state before repeating an action. Key import status stays in the current tab. The operation history omits file contents, prompts, credentials and external responses. Agent session output can contain private repository details.

## History and retention

The installation keeps local session output and resource samples for up to 30 days within a shared 512 MiB budget by default. Active logs are protected. Older details can expire before their administrative events and run summaries. Codex maintains its own history. Treat all logs as sensitive and remove private information before sharing them.

If the gateway restarts, allow it to reconcile active processes before retrying work. A Worker can survive the restart. Check **Settings → Installation**, then **Activity**. If the gateway has stopped checking in, [troubleshoot the scheduler](SETUP.md#9-troubleshooting).
