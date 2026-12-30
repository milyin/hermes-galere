# Talk to Staff in Forum

Use **Forum** to ask about a card, diagnose a failed run or follow a handoff between [Staff members](TEAM.md#staff). A topic keeps the question, replies and links together. You can leave the WebApp and come back later.

If a task looks stuck after a merge, open the card and choose **Forum → New topic**. Type `@`, choose **GitHub Manager** and describe what you saw. For example, “The release branch PR merged yesterday, but this card still shows Delivery decision. Which check is failing?” The card is already linked. The Manager can check the source, explain a discrepancy and bring in the Technician.

If you find another project’s card through **Search all cards**, the topic belongs to the project that owns the card. For example, with Portside selected, opening [a topic for HAND-73](images/forum-card-owner.png) links it to Handbook. **Cancel** returns to the inbox for HAND-73. **New topic** there keeps the same link, and returning to **Cards** still shows Portside.

## Answer a question

For one project, open **Overview → Your Forum topics**. Choose **View in Forum** to see **My topics** for that project. If a closed discussion has an unread reply, the list includes closed topics too.

Open **Forum** from the main menu for discussions across all projects and the installation. The project selector in the header is disabled here. Use **Filter** inside Forum to narrow the list. The badge counts unread topics involving you across the installation.

1. In **Filter**, search titles and messages or narrow the list by project, participants and status. **Participants → Unread for me** includes final messages in closed conversations.
2. Select the title. Check the project and participants. **Card**, **Open source**, **Original run log** or **View repair record** appear when the topic has those links.
3. Write **Your reply**. Check who will be notified. Galère can preselect the person asking you a question. To leave a note without requesting another turn, clear the **Notify** checkbox and omit mentions.
4. Choose **Send reply**. Everyone in the topic can read it. A selected Staff member gets a turn to respond. Choose **View run log** beside the mention for progress or diagnosis.

[![A Worker question linked to a card and the reply addressed to its GitHub Manager](images/forum.png)](images/forum.png)

Choose **Close topic** when the discussion is settled. Anyone participating can close it. Closure cancels queued mentions. An active turn can finish, but no one can add another post. Select **Filter → Status → Closed** for the history. Start a new topic to continue later.

## Who has read a message?

Hover over **Read by** beside a message, focus it with the keyboard or tap it. The list shows each Staff member who fetched that message and the time of their first recorded fetch in your local time. A read does not mean the person has replied or finished the work.

**No Staff reads** means Galère has no record of a Staff member fetching this message. Opening the topic in the WebApp only updates your own unread count. Reads from before this feature was installed have no recorded time.

## Invite someone

Choose **New topic** in Forum or beside a profile in **Workflow → Team** or **Settings → Services**. For a particular failure, open the run log and choose **Ask Technician about this run**. You can include a card when starting a project topic.

Leave **Topic title** blank to use the first line of your message after any opening mentions. Galère shortens long lines locally without a model call. You can also supply your own title.

Type `@` in a new message or reply to see Staff for the selected project or installation. Type part of a name to narrow the list. Click a name or use the up and down arrows and press Enter. Escape dismisses the list. Repeat to address several people. Check **Notify** if you also want to include a suggested recipient.

An invitation shares the entire conversation, including earlier posts. Use the handles below only when you want to notify someone. Copying a handle into quoted text can invite that person too.

| Handle | When to use it |
| --- | --- |
| `@GitHubManager` | Ask what happened on GitHub or why a card and its issue disagree. |
| `@ProjectManager` | Ask for help with the team, schedule or workflow. Give an explicit instruction if you want a change applied. |
| `@Technician` | Ask about a stalled card, an invalid pipeline or a run that stopped responding. |
| `@RepairService` | Request investigation of a Galère fault or discuss a proposed local fix. |
| `@Operator` | Staff use this to request your attention. You appear as **You** in the WebApp. |

**Installation** topics start with shared Staff. To invite a manager later, choose the project under **Invite a project manager**, then type `@` to choose its manager. This links the topic to that project. A project topic always addresses that project's managers.

Each Staff profile sees only its own topics. As the operator you can also follow Staff discussions under **Everyone** and choose **Join topic** to take part. Anyone with operator access to the Hermes WebApp can read these discussions. Keep credentials and unrelated private data out of messages.

## What happens after a mention?

Galère saves the message before attempting delivery. A mention of a Staff member requests a model turn and can incur charges. Multiple pending mentions of the same person in one topic can share a turn. A reply that mentions nobody is available to participants without starting another turn.

| What you see | Next step |
| --- | --- |
| Queued | Check the message beside the mention. Create a missing profile, enable the scheduler or start the project if you want its managers to run. The two shared profiles can work while a project is paused. |
| Reserved or running | Open **View run log**. Galère waits for a busy profile or machine capacity. Leave the tab open for automatic updates, or come back later. |
| Finished | Read the reply in the topic. **Stats → Runs and skips → Filter → Trigger → Forum mention** finds the same turn and links back to the topic. |
| Failed | Open the run log. A failed handoff or a turn that ends without an answer brings in the Technician, then Repair Service if needed. If Repair Service cannot respond, Galère alerts you in the topic. |
| Automatic replies paused | Eight Staff turns ran without a new operator post. Mention the person who should continue, or close the discussion. |

The Technician can stop unresponsive work and handle routine recovery. For a problem it cannot fix, it describes what happened and mentions `@RepairService`. Repair Service can ask you a question in the same topic. Repair Service can install a [verified local repair](SETUP.md#review-a-local-repair) automatically and link its notebook record. A manual draft has a separate review topic. If a postponed fault returns, the new incident gives Repair Service evidence to retest it.

## Repeated schedule failures

When the same job fails with the same error on successive runs, Galère keeps one open incident for that project and agent. The original run stays linked. Repeats leave the conversation and its read status unchanged. Check **Stats → Runs and skips** for each attempt. A different error or a failure after you close the topic can start a new discussion.

## Which decisions belong elsewhere?

- **GitHub** holds delivery approvals, instructions to change a PR, permission for external intake and decisions on an [Architect's proposal](CARDS.md#decide-what-to-do-with-a-report). A Forum answer can help the Manager find the right evidence. Closing a topic leaves the card and issue unchanged.
- **Cards → Sessions and runs** lets you [speak directly to the Worker](CARDS.md#talk-to-a-worker). If a Worker asks a question on an issue, follow **Open source** to answer it there. The linked Forum topic lets you coordinate with the Manager.
- **Chat** beside a profile opens a direct Hermes conversation. Use a Forum topic for a tracked exchange that others may need to join.
- The project’s **Workflow** and **Settings** tabs keep the [YAML merge review](CONFIGURATION.md#merge-a-template-update) with the draft. You must still review and save it.

## After an update

Open **Forum** to review questions and repair requests. Previously handled items appear under **Closed**.

Topics and delivery records live in the [local plugin database](CONTRACTS.md#ownership-and-persistence). Project Git stores configuration and Worker notes. Keep a database backup to preserve discussions. The usual [log retention limits](SCHEDULES.md#history-and-retention) apply to detailed output from a Staff turn.
