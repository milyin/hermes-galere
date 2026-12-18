# Set up Galère

Use this guide on the **gateway machine**, under the same OS account that runs Hermes. The WebApp can be on another device. The plugin, Codex, Git, the GitHub CLI and all working directories are on the gateway.

Galère 0.1.0 uses GitHub.com and Codex CLI. It targets Linux and macOS. The [verification record](VERIFICATION.md) describes the Linux tests and the remaining macOS and live-service checks.

## 1. Prepare Hermes and the command-line tools

Install [Hermes Agent](https://github.com/NousResearch/hermes-agent) 1.0.5 or later, [Git](https://git-scm.com/downloads), [GitHub CLI](https://cli.github.com/) and [Codex CLI](https://developers.openai.com/codex/cli/). Start with an ordinary working chat in your default Hermes profile. Check the tools from the gateway account.

```sh
hermes --version
git --version
gh --version
codex --version
codex login status
```

Sign in with `codex login` if needed. Hermes Staff use the providers selected in Hermes. Workers start a separate local `codex app-server` process and use Codex's own configuration and sign-in. A subscription connected only inside Hermes may still require the CLI sign-in. Personal `gh auth login` is unnecessary for Galère. Workers use a temporary GitHub App identity.

A system service can have a different `PATH`, `HOME` or `CODEX_HOME` from your terminal. Ensure the service can find all four executables and the intended Codex installation. Restart the gateway after changing its environment. Keep the default `plugins.isolation` value of `in_process` for this plugin. The optional `host` mode in Hermes 1.0.5 omits plugin CLI commands and cannot run Galère's scheduler. Galère detects this and leaves automation off.

### Codex access

The Worker must be able to edit its checkouts, run the project's toolchain, and reach GitHub from inside a shell command. Galère leaves that policy to Codex and refuses to answer interactive approvals on your behalf. Review your policies before enabling unattended work. Use a gateway account and repositories you trust. Issue text, repository files, tests and model output can all influence what runs with that account's permissions.

One configuration tested with Codex CLI 0.178.0 uses these entries in the gateway user's Codex `config.toml`, normally under `~/.codex`. Merge them with your existing settings only if appropriate.

```toml
sandbox_mode = "workspace-write"

[sandbox_workspace_write]
network_access = true
```

If you use Codex permission profiles, choose equivalent access in your existing profile. Do not mix `default_permissions` with these legacy settings. See the [Codex configuration reference](https://developers.openai.com/codex/config-reference/). A custom shell environment policy must pass through `GH_TOKEN`, additional `GH_TOKEN_*` variables, `GH_CONFIG_DIR` and Git's `GIT_CONFIG_*` variables. Keep tokens out of prompts and logs. A tool request that needs a person stops the turn and appears in its session log.

## 2. Create and install a GitHub App

**Already at the GitHub keys prompt?** Press Enter to leave it unchanged and choose **Done**. Hermes saves whatever you type in that advanced field. To use a downloaded file, [import the key in Galère or from the terminal](#3-install-the-plugin-and-set-its-key).

### Why Galère needs an App

The App gives Galère its own GitHub identity. For example, `acme-galere[bot]` can read labeled issues, push branches, open pull requests and post reviews. You approve delivery from your human account. Galère checks who wrote each approval so the bot's own reviews cannot authorize a merge. One App can serve the entire team. You can [assign different Apps to individual roles](#several-repositories-or-apps) later.

You choose which repositories the App can access and what it can do there. Galère uses the private key on the Hermes gateway to sign a request for a [short-lived installation token](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app). Git and `gh` receive a token scoped to the requested repositories. The token expires after one hour. The default 50-minute turn limit leaves a margin.

### Register the bot

1. For a personal repository, open [Settings → Developer settings → GitHub Apps](https://github.com/settings/apps). For an organization, open **Your organizations → Settings** next to its name, then **Developer settings → GitHub Apps**. Choose **New GitHub App**. Ask an organization owner for help if you lack access.
2. Choose a unique **GitHub App name** such as `acme-galere`. Use the repository or project URL for **Homepage URL**.
3. Leave the callback URL empty and leave user authorization and device flow off. Under **Webhook**, clear **Active**. Galère checks GitHub on a schedule, so it needs no public endpoint.
4. Open **Permissions → Repository permissions**. For the standard team, set **Contents**, **Issues** and **Pull requests** to **Read and write**. Leave other optional permissions off unless your project needs them.
5. Under **Where can this GitHub App be installed?**, choose **Only on this account** when the account owns all target repositories. Select **Create GitHub App**.
6. On the registration page, record the numeric **App ID**. Use the App's public link to find its **slug**. For `https://github.com/apps/acme-galere` the slug is `acme-galere`, without `[bot]`. Galère does not ask for a Client ID, client secret, personal access token or SSH key.

| Repository permission | Normal single-App setting | Purpose |
|---|---|---|
| Metadata | Read | Repository metadata |
| Contents | Read and write | Clone, fetch, publish branches, merge approved work, optional configuration backup |
| Issues | Read and write | Read tasks and comments, apply labels, create issues and confirm closure |
| Pull requests | Read and write | Open and update PRs, publish reviews and integrate changes |
| Checks and Actions | Read if your project needs it | Inspect CI status and logs |
| Discussions | As required by your project | Read or publish in project discussion boards |
| Workflows | Write only if required | Changes to workflow files |

Keep branch protections in place. A shared bot can post an independent assessment as a signed PR comment. A comment does not satisfy a GitHub rule requiring a formal review from a different account. Arrange the required reviews and status checks. Galère never grants a branch-protection bypass.

### Grant access to your repositories

1. On the App's settings page, choose **Install App**, then **Install** next to the repository owner.
2. Choose **Only select repositories**. Add the project repositories and, if you plan to back up configuration with this App, the private backup repository. Confirm **Install**. An organization owner may need to approve the request.
3. Open **Configure** for the installation. Record the **Installation ID** from the end of the URL. For example, `https://github.com/settings/installations/987654` gives `987654`. The App ID identifies the bot. The Installation ID identifies its grant on one account or organization.

See GitHub's [registration guide](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app) and [installation guide](https://docs.github.com/en/apps/using-github-apps/installing-your-own-github-app).

### Download the private key

1. Return to the App owner's **Developer settings → [GitHub Apps](https://github.com/settings/apps)** and select **Edit** beside the App. The key belongs to the App registration. The repository's settings and the installation's **Configure** page manage access.
2. Open **Credentials → Key pairs → New key**. If your page shows **Private keys**, click **Generate a private key** there. GitHub downloads a file with a name like `acme-galere.2026-12-17.private-key.pem`. Keep it safe. GitHub keeps only the public key. If you lose the download, [generate a replacement](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/managing-private-keys-for-github-apps) and revoke the lost key.
3. Keep the download private. Anyone who can read it can act as the App. You can import the file straight from **Downloads**, even when the browser and the gateway run on different machines. Keep keys out of Git, chats, prompts and project settings.

## 3. Install the plugin and set its key

Use the default Hermes profile. If you already installed Galère, skip the first command. If Hermes asks for **GitHub keys**, leave the advanced field unchanged.

```sh
hermes plugins install milyin/hermes-galere --enable
hermes webapp
```

<details>
<summary>Install from a local checkout or Git bundle</summary>

If you received a Git bundle, first run `git clone /path/to/hermes-galere-0.1.0.bundle hermes-galere` and `cd hermes-galere`. From the checkout root, run `hermes plugins install "file://$PWD" --enable`. Hermes clones the committed revision. Keep that checkout for updates. The browser bundle is included.

Hermes asks you to review a source installation. The public catalog uses separate, maintainer-reviewed pins. See [catalog preparation](CATALOG.md).

</details>

For a headless gateway, `hermes webapp --no-open` prints a one-use sign-in link. Keep it private. If you already start your gateway with an explicit listener, save `hermes config set webapp.enabled true` and restart the gateway before opening the WebApp. Use Hermes' own authentication and connection instructions for a remote machine. Avoid exposing a new unauthenticated listener.

In **Hermes Market**, open Galère. Check that the Agent component is enabled, then turn on the **Desktop** component if needed. In a browser the component is still called Desktop. The Galère sidebar entry opens the WebApp without requiring Electron.

### Import the downloaded key

1. Open **Galère → Connect a project** over localhost or HTTPS. Use the default Hermes profile.
2. Enter the numeric **App ID** from the App registration. Select **Import .pem** and choose the downloaded file. The browser sends the contents to Hermes without a filename or path. The same button is available under **Settings → GitHub Apps** for an existing project.
3. Wait for **Key imported**. Galère checks that Hermes can read the saved key back. You can now delete the downloaded file. Import saves the key immediately, even if you close the form without saving a project.
4. [Complete the connection form](#4-connect-an-existing-repository) and select **Verify access**. Import checks the file format locally. Verification checks the App identity and repository access with GitHub.

### Import from a terminal instead

If the download is on the gateway, run the following command as the gateway user in the default Hermes profile.

```sh
hermes galere-import-key
```

Enter the numeric **App ID**, then the file path at the hidden prompt. For example, type `~/Downloads/acme-galere.2026-12-17.private-key.pem` and press Enter. Paths with spaces work. The command reads the file once and discards the path. After a successful import you can remove or move the file. Continue with **Verify access** in the WebApp.

For unattended setup, `hermes galere-import-key --app-id 123456` reads the PEM bytes from standard input when piped. Add `--replace` only when intentionally rotating an existing key. Never put the key itself in a command argument.

### Storage and rotation

Galère accepts one unencrypted RSA private key per file, up to 64 KiB. It saves the key under its App ID in the default Hermes profile's `GALERE_GITHUB_KEYS` secret. The standard local Hermes store uses the profile's `.env` file. Base64 is reversible. Protect the profile and its backups as carefully as the original download. The project Git history, card database and managed Staff profiles receive no copy from the importer.

Every project using the same App ID shares the key. To rotate it, generate and import a new key for that ID, confirm **Replace key**, and run **Verify access** before revoking the old key on GitHub. Keys for other Apps stay in place.

Existing single-line base64 keys and JSON maps of App IDs to base64 keys still work. The optional **GitHub keys** field in `hermes plugins config galere` accepts those encoded values directly. Never enter a file path in that field. If you previously entered one, import the file using one of the methods above and confirm replacement.

## 4. Connect an existing repository

Create an intake label in the repository under **Issues → Labels**. Pick a distinctive label, for example `galere-main`. You can also use your own GitHub CLI account to create the label.

```sh
gh label create galere-main --repo acme/widget --color 467A71 --description "Ready for Galère on main"
```

Review the open issues that already carry this label. Galère may start working on them as soon as the project is active.

Open **Galère → Connect a project → Existing repository**. Use **Settings → Connect a project** to add another. The **Setup guide** in the project form opens a local checklist. Select **Back** to return to the same form with your entries intact.

| Field | Example | How it is used |
|---|---|---|
| Project name | Widget | Name in the WebApp. Defaults to the repository name. |
| Operator account | alex | Exact human GitHub login whose instructions and agreement count. |
| Repository | acme/widget | Use `owner/repository` without a URL or `.git` suffix. |
| Target branch | main | Existing branch where approved work should land. |
| Intake label | galere-main | Selects open issues for new cards. |
| App slug | acme-galere | App name used by GitHub in URLs. |
| App ID | 123456 | Numeric ID from the registration. |
| Installation ID | 987654 | Numeric ID of this App's installation on the repository owner. |

1. Select **Verify access**. Check the returned bot name and repository. Galère reads the App identity, requests a scoped token and checks the target branch and operator. It compares the [permissions reported by GitHub](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app) with the normal needs of the roles assigned to that App. It makes no test commit. Branch rules and provider access still matter.
2. Select **Create project**. It starts paused. Choose **Keep paused** to customize it first. You can run **Settings → Check Codex** without sending a model request.
3. In **Team**, review the Workers' models and reasoning settings. A blank model uses the Codex or Hermes profile default. Add build and test commands, repository conventions and project boundaries under **Settings → Project instructions**. Role-specific prompt overrides belong in **Team → Edit**. Put the task itself in the issue.
4. Check **Schedules**. The GitHub Manager's `intake` pass runs every ten minutes in UTC. The Architect, QA and periodic Technician jobs start disabled. Their roles remain available. The Project Manager is interactive. One Worker slot is allocated to the project by default.

### Give Staff access to models

A single **Enable and start** operation checks the tools and the App, creates missing Hermes profiles, registers one Hermes cron job for the installation and resumes this project. If your provider needs per-profile setup, provision the profiles first while the project stays paused.

If GitHub reports limited permissions, Galère shows the affected App, repository and permissions before provisioning. Review the installation and any pending permission changes in GitHub. For a deliberately restricted App, **Start with these permissions** repeats the check and accepts the listed limits. Galère cannot grant permissions itself.

- Go to **Team** and select **Create profile** for the GitHub Manager, Project Manager, Technician and Repair Service. The first two profiles belong to this project. Other projects reuse the Technician and Repair Service.
- The profile names appear in **Team** and `hermes profile list`. Galère requests new profiles without copying the owner's credentials. Hermes may resolve an existing shared sign-in. If the provider requires an API key in each profile, use Hermes' own model setup for that profile, for example `hermes -p galere-technician setup`. Never put model keys in the project document.
- Use **Team → Chat** to confirm each profile can answer in Hermes. For the Project Manager try “Show me the current pipeline and suggest a review checklist. Leave the configuration unchanged.” The GitHub Manager's repository commands are available during a scheduled or manually started Manager pass.
- Select a strong tool-capable model for the Repair Service and ensure its reasoning setting is supported. It can use Hermes file and terminal tools under Hermes' normal approval policy.

Return to **Overview** or **Settings → Hermes scheduler** and start automation. A profile name collision stops provisioning. Galère will not take over an unrelated profile. In **Settings** check that the last pulse advances. **Gateway active** means the scheduler recently checked in. An explicit project pause remains in effect until you resume it.

## 5. Follow the first delivery

Start with a small, testable issue that you write as the configured operator. For example, document a missing command in the repository README and check that it works in a clean checkout. State the expected evidence. Apply the intake label.

1. Wait for the next Manager pass or select **Schedules → intake → Run now**. **Activity** records intake. **Cards** shows a single card for the issue. If a Manager pass is already running, the next occurrence is skipped.
2. The Developer works from the issue, publishes a branch and signed PR and checks the published revision. The Reviewer checks it in a separate checkout. Open the card to follow each invocation and its transcript. Requested changes return to development.
3. When **Overview** asks for approval, review the PR, its base branch, CI and the independent review. Approve the current PR head from the operator account, or write a clear issue comment explicitly accepting the current work for closure. For several PRs, approve each current head or identify the complete set in your issue comment. Give change requests on GitHub if more work is needed.
4. On the next Manager pass the operator's agreement is checked. The Merger waits for unresolved prerequisites. It checks the integration locally before pushing. The Manager verifies delivery and closes the issue on a later pass. A report published on the issue needs independent review and an operator comment accepting it. It goes straight to verification.
5. Check the merged revision in GitHub and the closed card under **Cards**. **Stats** shows the Developer, Reviewer, scheduling and merge records, including time spent waiting for approval.

Use ordinary issue URLs in PRs. Avoid closing keywords such as `Fixes #12`, automatic merge rules and competing automations that could close issues before the Manager verifies all deliveries. Keep your repository's own protections. Bot role boundaries are instructions and workflow checks. A Worker that has repository write access can act directly through GitHub.

An issue from an outside contributor needs an explicit comment from the configured operator authorizing intake by default. Labeling alone does not grant that authorization. Use **Settings → Outside contributions** only if you intend to change that policy. Removing an intake label leaves an existing card in place. Closed issues are ignored for intake. A parked card reserves its issue. Deleting the card permits a new intake with fresh context if the issue is still eligible.

### Taking control

Open a card and select its Worker session. Viewing a log leaves it running. Take control to hold the card and send a message to the selected Worker. A message waits for the current turn to finish and a free project slot. A new Codex turn uses the same thread when available. It cannot advance a held card. Return the card to the workflow explicitly when you finish the discussion.

**Park** stops the work and removes its checkouts, including uncommitted changes. **Unpark** creates clean checkouts on demand and uses retained Codex history when available. **Restart Card** discards every session association and checkout for the card, captures the latest assigned pipeline and begins at step one. Existing issues, PRs and comments stay in GitHub. Restarting cannot undo a publication.

## 6. Configure a larger project

Use **Team** for named Workers, their role, harness, model, reasoning level, App, instructions and memory. Scheduled Workers get a new thread each time. The most recent 12,000 characters of their own project memory are included in work prompts. Use **Memory** to review, correct or shorten the notes. Each Worker has a separate file in the project's configuration Git. A Worker can also return a short memory update with a result.

In **Pipelines**, build a fixed sequence and select a Merger for approved delivery. The default is Developer → Reviewer. Add label rules to select another sequence at intake. The first matching rule wins. Use distinct labels for routing and intake. A new invocation picks up the current Worker settings. An existing card keeps the pipeline captured on its first start until you restart it or the Technician repairs an invalid pipeline.

In **Schedules**, use five numeric cron fields in UTC. For example, `0 8 * * 1-5` runs at 08:00 UTC on weekdays. You can enable scheduled Architect or QA checks, customize their instructions and add other Worker jobs. **Run now** works on disabled schedules when the project is active. Each Worker consumes one project slot. Staff use their own Hermes processes. Skipped occurrences have a reason and create no backlog. Keep the one-minute Hermes scheduler enabled for dispatch, result collection, maintenance and sync.

### Several repositories or Apps

Add repositories in **Settings**. A Worker receives a separate checkout for each repository in its workspace. Its prompt lists the target branches, checkout names, identities and environment variable names for Git and `gh`. A single issue can cover coordinated PRs in several repositories. Each PR body must include that issue's full URL. Use separate issues with explicit dependencies for separate tasks.

For distinct Apps, import one key per numeric **App ID**. Use `hermes galere-import-key` for each App or **Import .pem** next to the corresponding App in **Settings → GitHub Apps**. The project document contains public IDs, slugs and assignments only.

In **Settings → Edit JSON** update the existing document. Here is a fragment for assigning a separate review identity.

```json
{
  "apps": {
    "default": {"id": 123456, "installation": 111111, "slug": "acme-galere"},
    "review": {"id": 987654, "installation": 222222, "slug": "acme-review"}
  },
  "repositories": [
    {"name": "acme/widget", "branch": "main", "app": "default",
     "identities": {"Reviewer": "review"}}
  ]
}
```

A repository's per-agent mapping takes precedence over a Worker's App choice and the repository default. Each installation belongs to one owner. To use the same App in multiple organizations, give each installation its own alias with its installation ID and the same App ID and slug. Save and run **Verify access**. Recheck access after changing permissions, rotating keys or adding repositories. A role using the same App as another role still signs its own publications.

### Two installations on the same repository

For example, use the `galere-main` label with target `main` and the `galere-lts` label with target `release/1.x`. On the first project set `"peers": {"galere-lts": "release/1.x"}` in the full document. Set `"peers": {"galere-main": "main"}` on the second. Use separate backup branches.

Both installations can take the same issue. When both labels are present, the Manager checks for merged PRs referencing the same issue on the other target before closing. Removing a peer label can allow closure earlier. Keep the labels until both deliveries land. Use distinct target branches so the Manager can distinguish their deliveries.

## 7. Back up or restore configuration

Each project has an independent local Git repository under the owner's `plugin-data/galere/projects/<project-id>/configuration`. Edits to `project.json` and `memory/<Worker>.md` are committed automatically. Keep the serialized project document within 2 MB and each Worker's memory within 256 KB. No GitHub backup is required for local operation.

To set up automatic synchronization, create a **dedicated, private GitHub repository** that you trust. Initialize its base branch with a README and grant the backup App read and write access to contents. Limit who can update the base. Its configuration can change the operator, repositories, prompts and schedules that drive future work.

1. In **Settings**, enable configuration backup. Enter the repository, App, **Merge from** branch (usually `main`) and **Back up to** branch (for example `galere/active`). Choose a fresh backup branch. Save to Git and select **Sync now**.
2. Check that the backup branch contains `project.json`. The local branch pushes there without force. Galère fetches and merges only the specified base branch. It pushes the merged revision to the backup and leaves the base untouched. The scheduler checks for a project due for sync about every ten minutes, one project per pulse.
3. If you want to maintain upstream defaults, start from the synchronized backup contents. Publish reviewed changes to the base branch. Use ordinary text files named `project.json`, `memory/<Worker>.md`, `README.md` or `LICENSE`. Exclude workflows, links, executable files, credentials and unrelated content. Make App and backup connection changes locally.
4. A conflict or invalid document raises an Overview notice and leaves the last working settings active. Reconcile conflicting edits in the base branch using the current backup as a reference. Run **Sync now** again. If someone edited the backup branch directly, preserve the divergent history and choose a fresh backup branch.

To restore on another installation, install Galère and choose **Connect a project → Restore backup**. Enter the public App details for backup access, import its key and supply the repository and backup branch. The restored project is paused. Import keys for any other Apps in **Settings**. Review the saved operator, Apps, labels, branches, models and schedules. Stop the old installation before enabling a replacement with the same label and target.

This restores project settings and Worker memory. Local cards, histories, holds, Staff memory, sessions, repair records and credentials remain machine-specific. The next Manager pass can reconstruct cards from open eligible issues. Parked issues with the label can therefore reappear.

## 8. Maintenance and repair

**Pause** stops new work on one project and lets active turns finish. Leave the scheduler enabled until outstanding turns have been collected. **Settings → Hermes scheduler → Disable** removes the installation-wide cron job and managed script. It does not terminate running Workers. **Remove project** stops the project's work, removes its checkouts, local configuration Git and managed project profiles and retires its cards. Verify the backup first. Remote code and backups stay in place. The shared Technician and Repair Service remain available on the installation.

For a normal source update, review the new version and use the same source you installed from. A local file installation follows the original checkout's committed branch. Keep that checkout available. Run these commands in the default profile.

```sh
hermes plugins update galere
hermes plugins doctor galere
```

Restart your Hermes gateway after a plugin replacement and reload the WebApp. Check your projects and last pulse. Removing the plugin code through `hermes plugins remove galere` preserves its local plugin data on the verified Hermes version. First disable the scheduler if the plugin is leaving the machine.

### Review a local repair

The Technician can stop unresponsive project invocations and calls the Repair Service when it cannot recover. Review **Settings → Repair notebook** for the diagnosis, candidate path, test command, failing and passing observations and rollback plan. The Repair Service works in its own local Git checkout. Test observations are reported by the model. Review the diff and reproduce its test before adopting it.

For a proposed local replacement, pause the projects and disable the scheduler after outstanding work finishes. Record the original plugin source and exact revision and make an offline copy of the owner's plugin data before switching versions. In particular, keep the data snapshot with its matching plugin if a schema migration is involved. Review the candidate before running anything in it.

```sh
candidate=/absolute/path/from/the/repair/notebook/candidate
git -C "$candidate" log --oneline
git -C "$candidate" diff HEAD~1 HEAD
hermes plugins validate "$candidate" --install-deps
```

Only if you accept the local code, replace the installed component through Hermes. The following commands switch the installation source to the reviewed local Git checkout.

```sh
hermes plugins remove galere
hermes plugins install "file://$candidate" --enable --yes-deps
```

To switch back, disable scheduling, remove the local component in Hermes and reinstall from the recorded original source or select the reviewed catalog version in Hermes Market. Restore the matching offline data snapshot with Hermes stopped if the old version cannot read the newer database. Re-enable scheduling when ready. The Repair Service can assess retained fixes against newer upstream releases. Installing a version never applies all retained patches automatically.

## 9. Troubleshooting

| Symptom | What to check |
|---|---|
| No sidebar entry | Enable both components in Hermes Market, reload the browser and check the plugin diagnostics. Start in the default Hermes profile. |
| Reloading the Galère page shows a chat | Hermes 1.0.5 can restore the page before it has loaded plugin routes. Click **Chats**, then **Galère**. This changes only the view. |
| Missing key | Switch to the default Hermes profile. Check the numeric App ID and choose **Import .pem**. If the running gateway still uses a previous setting after a CLI import, restart it. |
| Cannot read the file in the terminal | Check that the gateway user can read the download. If the file is on the browser device, use **Import .pem** there. |
| Invalid private key | Choose the original `.pem` downloaded under the App's **Credentials → Key pairs**. Use one unencrypted RSA key per file. A manually entered base64 value must encode the whole file exactly once. |
| App verification fails | Match the App ID, slug and installation ID. Check that the key belongs to that App. Check repository selection, the target branch, human login and gateway clock. Review any pending organization approval. |
| Codex unavailable | Check the service's PATH, HOME, Codex sign-in and network policy. A connected Hermes model and a connected Codex CLI are separate checks. |
| No pulse | Check the gateway, global Hermes pause and `hermes cron list`. The `galere-pulse` job belongs to the default profile. Enable it from Settings. Check that Hermes can load plugin CLI commands. |
| Manager sees no task | Check open state, exact repository, intake label and external authorization. Read Activity and the last Manager run. Test the managed profile's model access. |
| Waiting for delivery | Check the operator account, current PR heads, signed review comments, outstanding dependencies and peer labels. The issue URL must be present in each PR body. |
| A run stalled | Inspect its session and events. Check resource floors, access, model reasoning support, approvals and the checkout. After resolving the cause, retry the step from the card. Restart only if you intend to discard all local work for the card. |
| Project is active but no Worker starts | Check the project slot count and **Stats** for CPU, memory or disk refusal markers. Also check operator holds, missing Workers and the project's next due Manager pass. |
| Frequent missed runs | Check **Schedules** for overlap, slow invocations and resource pressure. Adjust intervals or project slots before increasing the alert threshold. |

Use [the contracts](CONTRACTS.md) to interpret recorded states and [the test guide](TESTING.md) to reproduce an incident without real credentials. Redact private links, transcripts, local paths and customer material before sharing a report.
