# Set up Galère

Start with a repository you trust and one small GitHub issue. You’ll decide which issues the bot may take, review a proposed change and approve it from your own account. Connecting a repository leaves the project paused.

Use trusted projects only. Agents can run repository code with the gateway user’s permissions, publish changes and incur model charges. Review [what you authorize](TEAM.md#what-runs-with-your-permissions) before starting.

Install Galère first. Then [import your GitHub App key](#3-import-the-private-key) in the WebApp under **Prerequisites → Set up GitHub App** or use `hermes galere-import-key`.

[Check prerequisites](#prerequisites) · [Register an App](#register-the-bot) · [Use an existing App](#use-an-existing-app) · [Rotate a key](#storage-and-rotation) · [Start](#start-automation) · [Restore](#7-back-up-or-restore-configuration) · [Troubleshooting](#9-troubleshooting)

## 1. Install Galère and open the WebApp

Run the following in the default Hermes profile on the [gateway machine](TEAM.md#gateway), the computer that runs Hermes. The WebApp and your GitHub browser can be on another device. Galère projects use GitHub.com and can mix Workers using Codex CLI, GitHub Copilot CLI and local Ollama. For a text task without GitHub, see [How Ollama runs](#how-ollama-runs). Galère targets Linux and macOS. See [verified environments and limits](VERIFICATION.md).

Use [Hermes Agent](https://github.com/NousResearch/hermes-agent) 1.0.5 or later. Check that you can chat in the default profile. Review the source and permissions when Hermes asks. If Galère is already installed, use the second command to open it. For a newer release, follow [Verify an update](#verify-an-update).

```sh
hermes plugins install milyin/hermes-galere --enable
hermes webapp
```

<details>
<summary>Install from a local checkout or Git bundle</summary>

If you received a Git bundle, first run `git clone /path/to/hermes-galere-0.9.0.bundle hermes-galere` and `cd hermes-galere`. From the checkout root, run `hermes plugins install "file://$PWD" --enable`. Hermes clones the committed revision. Keep that checkout for updates. The browser bundle is included.

Hermes asks you to review a source installation. The public catalog uses separate, maintainer-reviewed pins. See [catalog preparation](CATALOG.md).

</details>

Open **Galère** in the sidebar. If the entry is missing, go to **Hermes Market → Galère**, check that **Agent** is enabled and turn on **Desktop**. This switch also enables the browser interface. You can use it without Electron.

You can leave a chat with another profile selected. Galère opens the default profile’s installation on the same connection. Select **Default** to import an App key, manage Galère updates or apply or publish repairs.

<details>
<summary>Open a remote or headless gateway</summary>

For a headless gateway, `hermes webapp --no-open` prints a one-use sign-in link. Keep it private. If you already start your gateway with an explicit listener, save `hermes config set webapp.enabled true` and restart the gateway before opening the WebApp. Use Hermes' own authentication and connection instructions for a remote machine. Avoid exposing a new unauthenticated listener.

</details>

### Prerequisites

Open **Galère** in the sidebar. On your first visit, the [Prerequisites table](images/prerequisites.png) checks the computer running Hermes. For later visits use **Settings → System → Prerequisites**. The browser can be on a different device.

**Availability** shows what Galère found. **Configuration** shows what works and what to fix. Complete both **Required** rows, configure at least one Worker harness and set up at least one GitHub App. When one harness is ready, the others are optional. A [one-off local task](#how-ollama-runs) only needs Galère, curl and an installed local model. After a change outside Galère, choose **Check again**.

If a check is still running, keep the Prerequisites table open and press [**Refresh** in the header](images/refresh-installed.png) once. This starts a new check. Only the latest result determines whether you can connect a project. Automatic updates skip these checks.

| Item | What Galère checks | What to do if it needs attention |
|---|---|---|
| Git | Creates a temporary repository in Galère’s data directory, saves an empty commit and removes the test directory. | [Install Git](https://git-scm.com/downloads) and check disk space and write access. Galère supplies its own commit identity. |
| GitHub CLI (`gh`) | Checks whether the Git credential helper accepts a local test token. | [Install or update GitHub CLI](https://cli.github.com/). Galère supplies [App credentials](https://cli.github.com/manual/gh_help_environment) at runtime. You can skip personal `gh auth login`. |
| Codex CLI | Opens a temporary session to check the account, model list and [access Galère requests](#how-codex-runs). No model turn is sent. | [Install Codex](https://developers.openai.com/codex/cli/). If sign-in is required, run `codex login` as the user running Hermes. |
| GitHub Copilot CLI | Checks the [Copilot sign-in and model list](#how-copilot-runs) without sending a prompt. | [Install GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli) and run `copilot login` as the user running Hermes. |
| Ollama | Checks for curl, then looks for an eligible local chat model without sending a prompt. | Make [curl](https://curl.se/download.html) available on the gateway’s `PATH`, start the local service and [choose a model](#how-ollama-runs). |
| GitHub App | Checks a saved key with GitHub and looks for an active [installation](https://docs.github.com/en/rest/apps/apps#list-installations-for-the-authenticated-app) with the required permissions. | Choose **Set up GitHub App**. [Register a bot](#register-the-bot) or [use an existing App](#use-an-existing-app), install it and [import the private key](#3-import-the-private-key). |

**Connect a project** becomes available when the tools and one App are ready. If several keys are saved, the check stops after the first suitable App. Choose **Add or check App** to test a specific ID. Each repository still needs [its own access check](#review-the-connection). An App with only Contents read and write access can unlock [Restore backup](#7-back-up-or-restore-configuration).

### Check gateway tools

If a command works in your terminal but the table reports a problem, run these checks as the operating system account that runs Hermes.

```sh
git --version
gh --version
```

For Codex, check the installed version and login status. Run `codex login` if needed.

```sh
codex --version
codex login status
```

For Copilot, check the installed version. On first use, run `copilot login` and follow the instructions in the terminal. Use an account with access to GitHub Copilot.

```sh
copilot --version
copilot login
```

Each program has its own sign-in. A system service can have a different `PATH`, `HOME`, `CODEX_HOME` or `COPILOT_HOME` from your terminal. Restart the gateway after changing its environment. Then choose **Check again** in [Prerequisites](#prerequisites).

Keep the default `plugins.isolation` value of `in_process` for this plugin. The optional `host` mode in Hermes 1.0.5 omits plugin CLI commands and cannot run Galère's scheduler. Galère detects this and leaves automation off.

<span id="configure-codex-for-unattended-work"></span>

### How Codex runs

**You can leave your personal Codex permissions unchanged.** Galère requests [full access](https://developers.openai.com/codex/agent-approvals-security/) when it starts or resumes each Codex session. It applies these settings to its own work, including scheduled runs and replies in an existing session. It leaves your Codex configuration file alone.

Codex runs commands without asking you to approve each one. It can reach the same network destinations and change the same files as the operating system account running Hermes, including files outside the checkout. Use trusted repositories and review the issues eligible for automation. Your [approval on GitHub](CARDS.md#approval-and-delivery) is still required for delivery.

Operating system permissions and managed Codex policies still apply. If Codex cannot grant the requested access, Galère reports the problem.

**Check again** verifies the session without running your code. It cannot test your subscription, every model or the project’s build commands. Try a [small first issue](FIRST-ISSUE.md) before assigning more work.

### How Copilot runs

Galère starts the standalone **GitHub Copilot CLI** with [`--allow-all`](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference). Copilot can run commands, access the network and change files anywhere the Hermes account can. This includes files outside the checkout. For these processes Galère trusts the Worker directory, including local configuration and hooks. Only connect repositories you trust. Your personal CLI settings stay unchanged. Host permissions and organization policies still apply.

The [Copilot login](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli) pays for model calls. The [GitHub App](TEAM.md#github-app) identifies the Worker on GitHub. Galère keeps these separate. Git and `gh` use the Worker’s short-lived App credentials. Galère turns off Copilot’s bundled GitHub MCP servers in these sessions so they cannot publish as your personal account. Your GitHub approval is still required for delivery.

To try Copilot for review, leave the Developer on Codex. Open **Workflow → Team → Edit Reviewer**, set **Harness** to **Copilot** and choose **Load Copilot models** if the list is empty. Select a model and reasoning level, then **Apply to draft → Save changes**. The check lists available models without starting a conversation or spending model credits. [See how the default model is chosen](PIPELINES.md#choose-a-model-and-instructions).

### How Ollama runs

Galère calls the local service through curl. If the service already has a local chat model, setup and project startup work without the Ollama CLI on the gateway’s `PATH`.

For a new installation, install [Ollama](https://ollama.com/download) and curl on the computer running Hermes. Start the service, then use the Ollama CLI to list installed tags and pull a model only if needed.

```sh
ollama list
# First-time setup if this model is missing
ollama pull qwen2.5-coder:7b
hermes galere-local --list
hermes galere-local --model qwen2.5-coder:7b "Return only the failing test name. Login PASS, Export FAIL."
printf '%s\n' 'Summarize in one sentence. The build passed. Packaging is still pending.' | hermes galere-local --json
```

**One-off tasks** use a single text-only Worker. Only one can run at a time, and it counts toward the [global Worker limit](SCHEDULES.md#worker-slots). No GitHub App, project, running gateway, schedule or subscription is needed. This command never starts Staff, opens files for the model or enables shell access. Supply up to 32,000 characters. Short messages use a 4,096-token context. Galère requests 8,192 tokens for longer inputs and limits replies to 1,024 tokens. Shorten the input if it exceeds the model's context. Use standard input for text that should stay out of the process list. Galère keeps a redacted local log and administrative run history. Avoid supplying secrets.

The command exits with 0 for a completed task, 2 for a blocked assignment and 1 for an execution error. Use `--json` to see the run ID, model, answer, status and local token counts. A count measures work done on the machine. Check the answer against the input, especially for names, dates and numbers.

Check the last task with `hermes galere-local --status` or `--status --json`. Its prompt and answer stay out of the status report. To stop the current standalone task, use Ctrl+C in its terminal or `hermes galere-local --cancel` in another terminal. Allow a few seconds for the Worker to stop. Both methods record the task as `cancelled`. Ctrl+C exits with code 130. These commands leave project Workers and Staff alone.

**Model selection** uses Ollama's [local model list](https://docs.ollama.com/api/tags) and [chat API](https://docs.ollama.com/api/chat) at `http://127.0.0.1:11434`. Galère ignores proxy settings and `OLLAMA_HOST`, rejects cloud tags and remote aliases, and appends `:local` to the inference request. Use a current Ollama release that accepts this suffix. Enter the ordinary tag shown by `hermes galere-local --list` in Galère, without the extra suffix. The default is `qwen2.5-coder:7b` if available, then the first eligible tag alphabetically. Set a specific model to pin the choice. An unavailable selection stops the turn. Galère never pulls a model or retries the task through a different provider.

`hermes galere-local --list --http-only` verifies that the local service answers. An [optional Linux CPU runner](../contrib/ollama-cpu/README.md) can use the installed Qwen weights directly when loopback is unavailable. It is installed separately, stays local and reports `backend: cpu`. Use `--http-only` to exclude it. A failure during generation never triggers a second backend.

See [Ollama instructions](CONFIGURATION.md#ollama-instructions) to change the standalone system prompt or edit a project’s system, tool and final reply instructions.

**Project Workers** use the normal GitHub App, checkouts, slots and validation rules. [Select Ollama in Team](PIPELINES.md#choose-a-model-and-instructions). Read-only Workers can analyze the supplied instructions, links and recent commit subjects. They cannot follow links or publish. Enable **Allow shell commands** only for trusted projects and tools. A shell-enabled routine can run one script and report what it observed. Card sessions can make up to 12 tool turns. Commands run under the gateway account with its file and network access and the Worker's scoped App identity. A command can incur external charges, as can other Workers and Staff. Leave shell access off for text processing.

For a small machine, start with one Worker slot. Watch `ollama ps` during a run to see CPU and GPU placement. Shorten long assignments if the model reaches its context limit.

### Choose a repository

Decide which trusted repositories the bot may use. You’ll select them during GitHub App installation. If the table already shows a suitable bot, [enter the repository details](#enter-repository-details). Otherwise choose **Set up GitHub App** in the table.

## 2. Create and install a GitHub App

### Why Galère needs an App

The App gives Galère its own GitHub identity. For example, `acme-galere[bot]` can read labeled issues, push branches, open pull requests and post reviews. You approve delivery from your human account. Galère checks who wrote each approval so the bot's own reviews cannot authorize a merge. One App can serve the entire team. You can [assign different Apps to individual roles](#several-repositories-or-apps) later.

You choose which repositories the App can access and what it can do there. Galère uses the private key on the Hermes gateway to sign a request for a [short-lived installation token](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app). Git and `gh` receive a token scoped to the requested repositories. The token expires after one hour. The default 50-minute turn limit leaves a margin. In an [operator terminal](CARDS.md#connect-in-a-terminal), Galère requests a replacement on the next GitHub command after 55 minutes. Idle terminals make no renewal requests.

### Register the bot

1. In **Galère → Prerequisites**, choose **Set up GitHub App → Register a new App**. If a bot is already connected, choose **Add or check App**. Set **App owner** to your personal account or the organization that owns the repository. Enter the GitHub username or organization name to prepare the form. A private App can only be installed on its owner’s repositories. Ask an organization owner for help if necessary.
2. Select **Open prefilled GitHub form**. Galère uses [GitHub’s registration parameters](https://docs.github.com/en/apps/sharing-github-apps/registering-a-github-app-using-url-parameters). Your browser opens GitHub with suggested settings. Review the values below even if GitHub already filled them in.
3. Choose **Create GitHub App**. Return to Galère, enter the numeric **App ID** from **General**, then choose **Continue to access**. The client ID, client secret, personal tokens and SSH keys are unnecessary.

| On the GitHub form | What to enter or select | Why |
|---|---|---|
| GitHub App name | A unique name such as `galere-acme`. If taken, add a suffix and stay within 34 characters. | Appears on bot publications. |
| Description and homepage URL | Keep the suggested description and public owner URL, e.g. `https://github.com/acme`. | Identifies the App without publishing private details. |
| Callback URL, setup URL, user authorization, device flow | Leave optional URLs empty and options off. | The bot uses an installation token. |
| Webhook | Clear **Active**. Leave URL, secret and subscriptions empty. | GitHub Manager checks periodically. No public webhook endpoint is required. |
| Repository permissions | **Contents**, **Issues**, **Pull requests** set to **Read and write** for the standard team. Set **Checks** and **Commit statuses** to **Read-only**. | See the permission breakdown below. |
| Where can this GitHub App be installed? | **Only on this account** | Restricts the App to this owner. |

If the form fails to open, go to [personal GitHub Apps](https://github.com/settings/apps) or the organization’s **Settings → Developer settings → GitHub Apps**. Choose **New GitHub App** and use the same table. See the [registration screenshot](images/setup.png) and [GitHub’s registration guide](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app).

### Use an existing App

In [Prerequisites](#prerequisites), choose **Set up GitHub App** or **Add or check App**, then **Use existing App**. Open **GitHub Apps → Edit** beside your App. Check its permissions and copy the number next to **App ID** on **General**. Enter the ID in Galère or pick a saved key. Choose **Continue to access**. If the key is already in Hermes, choose **Check App**. Check that the installation includes the new repository.

<details>
<summary>Understand permissions and branch protection</summary>

| Repository permission | Normal single-App setting | Purpose |
|---|---|---|
| Metadata | Read | Repository metadata |
| Contents | Read and write | Clone, fetch, publish branches, merge approved work, optional configuration backup |
| Issues | Read and write | Read tasks and comments, apply labels, create issues and confirm closure |
| Pull requests | Read and write | Open and update PRs, publish reviews and integrate changes. The GitHub Manager needs write access to mark reviewed drafts ready. |
| Checks and Commit statuses | Read | Show [CI results on cards](CARDS.md#approval-and-delivery) and verify them before merging. Grant both to the GitHub Manager and merge queue Apps. |
| Discussions | As required by your project | Read or publish in project discussion boards |
| Workflows | Write only if required | Changes to workflow files |

Keep branch protections in place. A shared bot can post an independent assessment as a signed PR comment. A comment does not satisfy a GitHub rule requiring a formal review from a different account. Arrange the required reviews and status checks. Galère never grants a branch-protection bypass.

A separate App used only for configuration backup needs **Contents** read and write on the configuration repository. In the App setup dialog, expand **Restoring a configuration backup?** and select **Request only Contents access for backups**. The prefilled form will request only this permission.

</details>

### Grant access to your repositories

1. On the App's settings page, choose **Install App**, then **Install** next to the repository owner.
2. Choose **Only select repositories**. Add the project repositories and, if you plan to back up configuration with this App, the private backup repository. Confirm **Install**. An organization owner may need to approve the request.
3. For an existing installation, choose **Configure** to check repository selection. You can return to Galère without copying any more IDs. See [installing your own GitHub App](https://docs.github.com/en/apps/using-github-apps/installing-your-own-github-app).

### Download the private key

1. Return to the App owner's **Developer settings → [GitHub Apps](https://github.com/settings/apps)** and select **Edit** beside the App. The key belongs to the App registration. The repository's settings and the installation's **Configure** page manage access.
2. Open **Credentials → Key pairs → New key**. If your page shows **Private keys**, click **Generate a private key** there. GitHub downloads a file with a name like `acme-galere.2026-12-17.private-key.pem`. Keep it safe. GitHub keeps only the public key. If you lose the download, [generate a replacement](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/managing-private-keys-for-github-apps) and revoke the lost key.
3. Keep the download private. Anyone who can read it can act as the App. You can import the file straight from **Downloads**, even when the browser and the gateway run on different machines. Keep keys out of Git, chats, prompts and project settings.

## 3. Import the private key

First [download the App’s private key](#download-the-private-key). You can select the file directly from Downloads. Hermes keeps the key itself and discards the path.

1. In **Prerequisites → Set up GitHub App**, enter the numeric **App ID** and choose **Continue to access**. Use the default Hermes profile over localhost or HTTPS. If the key is already in Hermes, go straight to **Check App**.
2. Choose **Import .pem** and select the file. The browser sends the contents without the filename or path. The same button is available under **Projects → project name → Settings → GitHub access** for an existing project.
3. Wait for **Key imported**. Galère checks that Hermes can read the saved key back. You can now delete the downloaded file. Import saves the key immediately, even if you close the form without saving a project.
4. Select **Check App**. Galère tests the key and installation permissions on GitHub. Once the other [prerequisites](#prerequisites) are ready, choose **Connect a project**. You’ll verify the specific repository, branch and account there.

### Import from a terminal instead

If the download is on the gateway, run the following command as the gateway user in the default Hermes profile.

```sh
hermes galere-import-key
```

Enter the numeric **App ID**, then the file path at the hidden prompt. For example, type `~/Downloads/acme-galere.2026-12-17.private-key.pem` and press Enter. Paths with spaces work. The command reads the file once and discards the path. After a successful import you can remove or move the file. Return to **Prerequisites → Check again** in the WebApp.

For unattended setup, `hermes galere-import-key --app-id 123456` reads the PEM bytes from standard input when piped. Add `--replace` only when intentionally rotating an existing key. Never put the key itself in a command argument.

### Storage and rotation

Galère accepts one unencrypted RSA private key per file, up to 64 KiB. It saves the key under its App ID in the default Hermes profile's `GALERE_GITHUB_KEYS` secret. The standard local Hermes store uses the profile's `.env` file. Base64 is reversible. Protect the profile and its backups as carefully as the original download. The project Git history, card database and managed Staff profiles receive no copy from the importer.

Every project using the same App ID shares the key. To rotate it, generate and import a new key for that ID, confirm **Replace key**, and run **Verify access** before revoking the old key on GitHub. Keys for other Apps stay in place.

The key store requires a JSON map of App IDs to base64 keys. An unsupported setting blocks import. Preserve the original keys securely and restore a valid map before adding an App.

### Assign Apps to profiles

Open [**Settings → GitHub**](images/github-settings.png) in the default Hermes profile. **Add App** opens the setup guide. The list includes keys imported from the command line and from project setup. Each row shows the App ID, the bot name when known and the services and projects that use the key.

- **Service profiles** apply across projects. Choose an App for the Repair Service before [enabling publication](#review-a-local-repair). The Technician can have an App assigned but has no GitHub actions.
- In **Project profiles**, select the project to configure. Choose a GitHub Manager or Project Manager App for each repository. Galère looks up the installation, reuses a matching alias or adds one, and saves the assignment to project Git. Choose **Repository default** to clear an override. [Worker assignments](#several-repositories-or-apps) stay in **Projects → project name → Settings → General**.

To remove a key, clear or change its assignments first, including any backup. Choose **Remove** and confirm. Keep a secure backup if you plan to use the key again. Removing it from Hermes leaves the GitHub App, its installations and unused project aliases in place.

## 4. Connect an existing repository

Complete [Prerequisites](#prerequisites) first. Connecting creates a paused project. You can inspect the configuration before any agents start.

### Enter repository details

Open **Galère → Connect a project**. For additional projects use **Projects → Add project** or **Settings → System → Connect a project**. To recover a previous configuration, choose [Restore backup](#7-back-up-or-restore-configuration) instead.

| Field | Example | How Galère uses it |
|---|---|---|
| Repository | `https://github.com/acme/widget` | Paste a repository URL or enter `acme/widget`. You can add more repositories later. |
| Operator account | `alex` | Your personal GitHub login. Galère checks instructions and approvals against this account. |
| Target branch | `main` | Existing branch for approved changes. Look in the repository’s branch selector. |
| Intake label | `galere` | The default [label for new cards](CARDS.md#intake-label). Use a distinct label per installation. |
| Project name | `Widget` | Optional display name. The default is the repository name. |
| GitHub App | `galere-acme[bot]` | Select the App installed on this repository. If the key is missing, choose **Set up another App**. |

Two labels must exist in each repository before you can connect it or start automation. Choose a separate intake label for this installation. Also create `umbrella` for [ongoing project goals](CARDS.md#umbrella-issues). For an ordinary task use the intake label alone. For a goal use both. Choose **Find or create a label** beside **Intake label**. If the label is missing, choose **New label** on GitHub, enter the same name, pick a color and save. Leave the label off issues until you are ready to assign them. Review issues already carrying it before starting. You can also create the label with your own GitHub CLI account.

```sh
gh api repos/acme/widget/labels -X POST -f name=galere -f color=467A71 -f description="Ready for Galère on main"
gh api repos/acme/widget/labels -X POST -f name=umbrella -f color=6554C0 -f description="Project goal and ordered work maintained by the Architect"
```

Choose **Verify access**. **Back** preserves answers in the current dialog. Closing the dialog discards the project draft after confirmation. Imported keys remain in Hermes.

### Review the connection

**Verify access** looks up the [App and its installation on the repository](https://docs.github.com/en/rest/apps/apps?apiVersion=2022-11-28#get-a-repository-installation-for-the-authenticated-app), requests a scoped token and checks the branch, operator, intake and umbrella labels and [reported permissions](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app). It leaves the repository unchanged. Check the returned bot name, branch and account. Each row in **Project prerequisites** is required. Branch rules, model access and CI still need a small real test.

| Status | Next step |
|---|---|
| Ready | Continue when every App and repository shows ready. |
| Missing | Follow the link on that row. Create the label, select another branch or grant the required permissions. Use **Back** to edit your answers. |
| Unverified | Check the key, installation, network and reported error. A failed request leaves the check unresolved. |
| Not checked | Fix the App connection first so Galère can read the repository. |

Choose **Check again** after a fix. To test changes later, open **Projects → project name → Settings → GitHub access → Verify access**. This checks the draft. Saving changes to repository access, the target branch, operator or label runs fresh checks before activating them. If a check fails, keep your draft open and use **View diagnostic log** to [trace the attempt](SCHEDULES.md#diagnostic-log).

After a Galère update, the scheduler checks fresh repository grants for running projects. **Projects** lists any confirmed permission gap with the App and repository. For example, an older installation can still read a private pull request while missing **Checks** and **Commit statuses**. If GitHub denies CI reads on an outstanding approved pull request, the queue waits without spending a merge retry. Unrelated work can still start.

The queue reconciles pull requests that already landed and verifies CI on the outstanding approved commits. A public pull request with readable, passing CI can proceed even while its App has a permission warning.

Update the App on GitHub, accept the updated permissions for its installation, then choose **Open GitHub access → Verify access**. The notice clears after a successful automatic retry. Retries become due after five minutes and run on the scheduler. If the warning button has keyboard focus when it clears, focus returns to **Filter** on Projects or **Timeline** on Overview.

[![Projects shows the App’s missing Checks and Commit statuses permissions and a button to open GitHub access.](images/github-permission-warning.png)](images/github-permission-warning.png)

For a first project, keep the supplied workflow. If you already have a trusted team and pipeline definition, select **Use an existing workflow.yaml** on the review page. Choose a file or paste the text and select **Validate workflow**. [Reusing a workflow](CONFIGURATION.md#reuse-a-workflow) leaves the repository, operator and credentials on this installation.

[![A missing intake label disables Create project. The failed row links to the repository’s labels.](images/project-prerequisites.png)](images/project-prerequisites.png)

<details>
<summary>Enter App details manually</summary>

Choose **Enter App details manually** under the GitHub App selector. Paste the public App URL (`https://github.com/apps/galere-acme`) or its slug (`galere-acme`). For **Installation ID**, paste the installation’s **Configure** URL or its final number, for example `987654` in `https://github.com/settings/installations/987654`. **App ID** identifies the bot. **Installation ID** identifies its grant on one account. Manual entry still requires **Verify access**. If the installation lacks the required permissions, update them on GitHub and have the owner approve the change.

</details>

Under **Coding tools**, select a CLI for each Worker if both are ready. For example, choose **Copilot** for Reviewer and leave Developer on **Codex**. With only one CLI ready, all new Workers use it. If you supply a `workflow.yaml`, its settings take precedence.

1. Choose **Create project → Keep paused** to customize it first. Galère rechecks the tools and the selected repository access before saving. If a check fails, keep the dialog open, fix the problem and retry with your existing answers.
2. In **Workflow → Team**, review the Workers' models and reasoning settings. A blank model uses the [default for that CLI or profile](PIPELINES.md#choose-a-model-and-instructions). Add build and test commands, repository conventions and project boundaries under **Projects → project name → Settings → General → Project instructions**. Role-specific prompt overrides belong in **Workflow → Team → Edit**. Put the task itself in the issue.
3. Check **Workflow → Schedules**. The GitHub Manager's `intake` pass runs every ten minutes in UTC. The Architect runs daily at 08:00 UTC and [reacts to new evidence](SCHEDULES.md#scheduler-and-schedules). It can create issues and label them for work. Review the project direction and costs before enabling automation. The Technician schedule starts disabled. The Reviewer independently checks the whole goal on each umbrella card. The Project Manager is interactive. One Worker slot is allocated to the project by default.

### Give Staff access to models

If your provider needs per-profile setup, prepare Staff while the project stays paused. Otherwise you can let Galère create the profiles at startup.

- In **Workflow → Team**, select **Create profile** for the GitHub Manager and Project Manager. In **Settings → Services**, create the shared Technician and Repair Service profiles.
- The profile names appear beside the roles and in `hermes profile list`. For **My Tools**, Galère creates `galere-gm-my-tools` and `galere-pm-my-tools`. If another project uses the same names, the next pair gets `-2`. When the project name has no usable letters or digits for Hermes, Galère tries the first repository name. Existing profiles keep their names after a project rename.
- Select **Edit** beside a Staff member. Compare **Hermes chat** for that profile with **Main profile**. Choose a provider and model from the local Hermes catalog or the profile’s custom endpoints, or use **Enter IDs manually**. Choose **Reasoning**. For a manager, use **Apply to draft → Save changes**. For a shared service, select **Save changes**.
- Galère creates profiles without copying the owner’s credentials. Hermes may resolve an existing shared sign-in. The suggestions do not test account access. For sign-in, API keys, endpoint configuration or live discovery, run the command shown in **Edit** on the gateway, for example `hermes -p galere-technician model`. The Hermes wizard needs an interactive terminal. Keep keys out of project files and prompts. Choose **Refresh profiles** afterward and check for overrides before saving.
- Use **Chat** beside each role to confirm the profile can answer in Hermes. For the Project Manager try “Show me the current pipeline and suggest a review checklist. Leave the configuration unchanged.” The GitHub Manager's repository commands are available during a scheduled or manually started Manager pass.
- Select a strong tool-capable model for the Repair Service and ensure its reasoning setting is supported. All four Staff profiles can run terminal commands under Hermes policy. Trust them with access to the gateway account’s files and network. A repair checkout separates proposed edits from the installation but does not sandbox commands.

### Start automation

Use **Overview → Start automation**. Check eligible issues, who can approve, model costs and the projects affected. **Enable scheduler and start** turns on the shared one-minute Hermes cron job and starts this project. With an existing scheduler the button says **Start project**. Both paths check every CLI needed by the team and its started cards, verify GitHub again and prepare the managed profiles. A profile name collision stops setup and leaves the unrelated profile alone.

The startup checklist shows which step is running. You can open **View diagnostic log** during the check and return to it without interrupting setup. Galère checks local tools and repository access before preparing the four profiles. It then verifies the project revision, enables the shared scheduler if requested and checks access again before starting.

[![Startup in progress. Galère is preparing the Technician and the remaining steps are waiting.](images/starting.png)](images/starting.png)

- **Startup stopped** shows the failed step. Follow its link, fix the cause and choose **Retry startup**. A missing or unverified label blocks startup. Prepared profiles remain available. If the scheduler was enabled, it stays on for other projects. Check the project status before retrying after a connection loss.
- **Automation started** confirms activation. Choose **View runs** to follow the first run, or **Done** to return to Overview. **Logs** keeps recent checks available after you close the dialog.

**Scheduler active** means the gateway checked in recently. Open **Settings → System** for the last check and affected projects. **Start Galère** checks system prerequisites, the optional Repair Service grant and unpaused projects before enabling automation. Paused projects stay paused. If a project fails its checks, correct the settings or pause that project before trying again. Unpaused projects can dispatch work when scheduling resumes. Closing your browser leaves automation running.

## 5. Follow the first delivery

For a complete exercise, [follow your first issue](FIRST-ISSUE.md). For questions about an existing task, see [card steps and approvals](CARDS.md#understand-a-cards-status).

Start with a small, testable issue that you write as the configured operator. For example, document a missing command in the repository README and check that it works in a clean checkout. State the expected evidence. Apply the intake label.

1. Wait for the next Manager pass or select **Workflow → Schedules → intake → Run now**. **Stats → Runs and skips** records intake. **Cards** shows a single card for the issue. If a Manager pass is already running, the next occurrence is skipped.
2. The Developer works from the issue, publishes a branch and signed PR and checks the published revision. The Reviewer checks it in a separate checkout. Open the card to follow each invocation and its transcript. Requested changes return to development.
3. When **Overview** asks for approval, review the PR, its base branch, automated checks and the independent review. Approve the current PR head from the operator account to tie your approval to that commit. For several PRs, approve each current head. You can also explicitly accept the complete set in an [issue comment](CARDS.md#approval-and-delivery). Give change requests on GitHub if more work is needed.
4. The Manager verifies your agreement. Follow the [merge queue](CARDS.md#merge-queues) as it waits for prerequisites to close, checks the approved revisions and integrates the PR. A later Manager pass verifies the result and closes the issue.
5. Check the merged revision in GitHub and the closed card under **Cards**. **Stats** shows the Developer, Reviewer, scheduling and merge records, including time spent waiting for approval.

**Did you receive a report without a PR?** Wait for the Architect’s proposed next steps. [Discuss the plan on the original issue](CARDS.md#decide-what-to-do-with-a-report). Your final approval authorizes the Architect to update the affected umbrellas and close that investigation.

Use ordinary issue URLs in PRs. Avoid closing keywords such as `Fixes #12`, automatic merge rules and competing automations that could close issues before the Manager verifies all deliveries. Keep your repository's own protections. Bot role boundaries are instructions and workflow checks. A Worker that has repository write access can act directly through GitHub.

An issue from an outside contributor needs an explicit comment from the configured operator authorizing intake by default. Labeling alone does not grant that authorization. Use **Projects → project name → Settings → General → Outside contributions** only if you intend to change that policy. Removing an intake label leaves an existing card in place. Closed issues are ignored for intake. A parked card reserves its issue. Deleting the card permits a new intake with fresh context if the issue is still eligible.

### Taking control

To [resume the Worker’s own conversation in Codex or Copilot](CARDS.md#connect-in-a-terminal), open the card, choose **Sessions and runs ↓** and copy the command beside the Worker. Run it in a terminal as the gateway user. Exit the CLI and choose **Return to workflow** when you want automation to resume.

To chat in the WebApp, open a card and choose **View log** for a Worker. Reading the log leaves the card in automation. Choose **Take control** to hold it, type your question and select **Queue message**. A message waits for the current turn to finish and a free project slot. The selected CLI reuses the same session when available. The Worker cannot advance a held card. Wait for the reply or discard a queued message, then choose **Return to workflow**. Closing the session alone leaves the card on hold.

**Park** stops the work and removes its checkouts, including uncommitted changes. **Unpark** creates clean checkouts on demand and uses retained CLI history when available. **Restart card** clears session associations, [saves the old card scratch directory for recovery](CARDS.md#retry-park-restart-or-delete) and returns the card to the queue. The next start captures the latest workflow. Keep the default entry or choose another **Starting step** when you restart. Existing issues, PRs and comments stay in GitHub. Restarting cannot undo a publication.

## 6. Configure a larger project

Start with a connected project. You can [define the team and pipelines](PIPELINES.md), [change schedules](SCHEDULES.md) and assign separate Apps to roles. See the [configuration reference](CONFIGURATION.md) for all fields and defaults.

Use **Workflow → Team** for named Workers, their role, harness, model, reasoning level, instructions and memory. Assign Apps in **Projects → project name → Settings → General**. Scheduled Workers get a new thread each time. The most recent 12,000 characters of their own project memory are included in work prompts. Use **Memory** to review, correct or shorten the notes. Each Worker has a separate file in the project's configuration Git. A Worker can also return a short memory update with a result.

In [**Workflow**](PIPELINES.md), open **Operations** to review each Worker’s prompt, choices and evidence requirements. Open **Pipelines** to follow the routes. `develop` takes a delivery through development, review, your decision and integration. A `report` result transfers the card to `report` for discussion. The `umbrella` label selects the objective pipeline for goals. Ordinary tasks use the default pipeline. The first dispatch captures the routes, Worker settings and prompts for the whole card. Waiting cards still pick up changes. See [when workflow edits apply](PIPELINES.md#change-a-running-pipeline).

In **Workflow → Schedules**, use a preset or enter five numeric cron fields in UTC. Check the preview of the next three times in your local time zone. For example, `0 8 * * 1-5` runs at 08:00 UTC on weekdays. Customize the Architect’s instructions, choose when to revisit plans or add other Worker jobs. Choose **Apply to draft** and **Save changes**. **Run now** works on disabled schedules when the project is active. Each Worker consumes one project slot. Staff use their own Hermes processes. Read skip reasons under **Stats → Runs and skips**. Skipped occurrences create no backlog. Keep the one-minute Hermes scheduler enabled for dispatch, result collection, maintenance and sync.

### Several repositories or Apps

Open **Projects → project name → Settings → General → Project resources** and choose **Add GitHub repository**. Enter the repository URL or `owner/repo`, choose its **Destination branch** and select its **Default App**. Repeat for each repository. The example below sends code changes to `main` and documentation changes to `release/2`.

[![Two GitHub repositories with different destination branches](images/project-resources.png)](images/project-resources.png)

Each Worker gets a separate checkout for each repository in the [card scratch directory](CARDS.md#sessions-and-card-scratch-directories). Its prompt lists the resource types, destination branches, checkout names, identities and environment variable names for Git and `gh`. A single issue can cover coordinated PRs in several repositories. Each PR body must include that issue's full URL. Use separate issues with explicit dependencies for separate tasks.

**A task needs another repository.** Suppose a Worker sees only `acme/widget` and also needs `acme/workspace`. Each `gh` configuration covers only the project repositories assigned to that App for the role. Even `gh api installation/repositories` can omit a repository the installation already covers.

1. Check **General → Project resources**. If the workspace is missing, add it to the draft with its destination branch and App.
2. Under **GitHub access**, enter `acme/workspace` as the App’s **Lookup repository** and choose **Find installation**. Check the returned installation ID before saving, especially if other repositories share the alias.
3. Run [**Verify access**](#review-the-connection) on the draft. If the App and permissions are ready but a label is missing, [create the missing label](#enter-repository-details). Check the destination branch, intake label and `umbrella` separately. An unverified result leaves access unresolved. Change the installation only for a confirmed gap.

For existing projects, [review the workflow update](CONFIGURATION.md#upgrading-an-existing-workflow) to adopt the GitHub Manager and Worker guidance in `base_prompts.GitHubManager` and `prompt_templates.app_access`. Started cards keep their captured instructions.

To assign a separate identity to the Reviewer, open **Projects → project name → Settings → GitHub access → Add App**.

1. Choose a local alias such as `review`. Register a separate App or choose an existing one, enter its numeric **App ID** and select **Add to draft**.
2. Install the App on the repository, import its key if needed and use **Find installation** with the correct lookup repository. Each App ID needs one key. Installation IDs and aliases can differ across repository owners.
3. Switch to **General**, open **Assign Apps by agent** for the repository and choose `review` for **Reviewer identity**. Return to **GitHub access → Verify access**. This checks assigned identities against the draft. It skips unassigned aliases and the dedicated backup repository.
4. Choose **Save changes**. General, GitHub access, Backup and project.yaml share a draft. Importing a key is immediate. Saving assignments commits public IDs and aliases to the project’s Git history.

<details>
<summary>Make the same change in project.yaml</summary>

Open **Projects → project name → Settings → project.yaml**. Update these fields in your existing file using your own App and installation IDs. Keep unrelated entries. Choose **Validate**, then **GitHub access → Verify access** and **Save changes**.

```yaml
apps:
  default: {id: 123456, installation: 111111, slug: acme-galere}
  review: {id: 987654, installation: 222222, slug: acme-review}
resources:
  - type: github_repository
    name: acme/widget
    branch: main
    app: default
    identities:
      Reviewer: review
  - type: github_repository
    name: acme/docs
    branch: release/2
```

</details>

A repository's per-agent mapping takes precedence over a Worker's App choice and the repository default. Each installation belongs to one owner. To use the same App in multiple organizations, give each installation its own alias with its installation ID and the same App ID and slug. Save and run **Verify access**. Recheck access after changing permissions, rotating keys or adding repositories. A role using the same App as another role still signs its own publications.

### Two installations on the same repository

For example, use the `galere-main` intake label with target `main` and `galere-lts` with target `release/1.x`. Use separate backup branches.

Each installation can close its own issues independently. Apply only one intake label to each issue. If both branches need work, create a separate issue for each installation.

## 7. Back up or restore configuration

Each project has an independent local Git repository under the owner's `plugin-data/galere/projects/<project-id>/configuration`. Saving commits `workflow.yaml`, `project.yaml` and accepted template bases under `.galere/templates/`. Changes to `memory/<Worker>.md` have their own commits. See [reuse and merge a workflow](CONFIGURATION.md#reuse-a-workflow). Keep each file and the combined configuration within 2 MB and each Worker's memory within 256 KB. No GitHub backup is required for local operation.

To set up automatic synchronization, create a **dedicated, private GitHub repository** that you trust. Initialize its base branch with a README and grant the backup App read and write access to contents. Limit who can update the base. Its configuration can change the operator, repositories, prompts and schedules that drive future work.

1. In **Projects → project name → Settings → Backup**, check **Sync this project with GitHub**. Enter the repository, App, **Merge from** branch (usually `main`) and **Back up to** branch (for example `galere/active`). Choose a fresh backup branch. Choose **Save changes**, then **Sync now**. An enabled scheduler can sync even while a project is paused.
2. Check that the backup branch contains `workflow.yaml`, `project.yaml` and both files under `.galere/templates/`. The local branch pushes there without force. Galère fetches and merges only the specified base branch. It pushes the merged revision to the backup and leaves the base untouched. The scheduler checks for a project due for sync about every ten minutes, one project per pulse.
3. If you want to maintain upstream defaults, start from the synchronized backup contents. Publish reviewed changes to the base branch. Keep both YAML files and their template bases. Optional files include `memory/<Worker>.md`, `README.md` and `LICENSE`. Keep GitHub Actions, symlinks, executable files, credentials and unrelated content out of the backup. Make App and backup connection changes locally.
4. A conflict or invalid document raises an Overview notice and leaves the last working settings active. Reconcile conflicting edits in the base branch using the current backup as a reference. Run **Sync now** again. If someone edited the backup branch directly, preserve the divergent history and choose a fresh backup branch.

To restore on another installation, first stop the old installation from writing to the backup branch. Install Galère and open [Prerequisites](#prerequisites). Set up the backup App and check its key. A backup-only App needs **Contents** read and write access. Choose **Restore backup** on the first page or in **Projects**. Enter the configuration repository and backup branch. Select the backup App and choose **Find installation → Restore project**. The backup supplies its own base branch. The restored project is paused. Import keys for other Apps in **Projects → project name → Settings → GitHub access**. Review the saved operator, Apps, labels, branches, models and schedules. Give parallel installations different backup branches and intake labels.

This restores project settings and Worker memory. Local cards, histories, holds, Staff memory, sessions, repair records and credentials remain machine-specific. The next Manager pass can reconstruct cards from open eligible issues. Parked issues with the label can therefore reappear.

## 8. Maintenance and repair

**Overview → Pause project** stops new work on one project and lets active turns finish. Leave the scheduler enabled until outstanding turns have been collected. **Settings → System → Stop Galère** removes the installation-wide cron job and managed script. It does not terminate running Workers. **Projects → project name → Settings → General → Remove project** stops the project's work, removes its checkouts, local configuration Git and managed project profiles and retires its cards. Verify the backup first. Remote code and backups stay in place. The shared Technician and Repair Service remain available on the installation.

If removal reports a saved result, leave the scheduler enabled so it can collect the reply. A successful Ollama turn can leave a background command running. If Galère reports one, let it finish or stop it on the host before retrying removal. In either case the deferred request leaves the project and its other runs unchanged.

### Verify an update

Check the [database and configuration requirements](CONFIGURATION.md#upgrading) before installing an update. This build requires database format 7. It refuses incompatible data without modifying it.

In the default Hermes profile, open **Settings → Updates → Check for updates**. Choose **Update Galère** and confirm, or run the same installer on the gateway machine.

```sh
hermes plugins update galere
```

Save unsaved WebApp drafts first. Leave the scheduler and running jobs alone. Hermes installs from its recorded source. Git revisions can change while the version number stays the same. Deliberate pins, source checks and Hermes approval requirements still apply. For a local Git source, commit the changes there first.

[![Updates showing the upstream revision, a local fix and a pending review](images/updates.png)](images/updates.png)

The new release starts independently of the [repair review](#review-a-local-repair). Galère keeps project files, sessions and repair records. No patch selection, stash or conflict resolution is needed for recorded repairs. Reload an open tab to use the new interface. The scheduler works even with the browser closed.

**Check an installation.** Open **Settings → Updates → View installations** for the button’s result or **View update checks** for a source check. A failure includes the step and a reason, with command output omitted. If a connection drops, verify the revision before trying again.

```sh
hermes galere-check
```

The check reports the upstream commit and build, and identifies an active local repair separately. Compare the build with **Settings → Updates**. For more information about the recorded source use `hermes plugins doctor galere`. If Hermes requires interactive review, use its terminal installer. If the log reports unrelated local edits, inspect `git status` in the installed plugin and preserve them before reinstalling.

[![Installation log explaining why unrecorded edits were left untouched](images/update-diagnostics.png)](images/update-diagnostics.png)

Hermes can reload the default profile while other profiles still have an earlier copy of Galère in memory. The scheduler checks for build changes after collecting replies and refreshes idle managed profiles before dispatching new work. It leaves a running Galère turn alone until the scheduler collects its result. Follow **Settings → Updates → Verify a Galère update → View profile reloads** to see which profiles were refreshed.

If scheduling is off, or a profile still reports an older build after its turn finishes, run the following in the default Hermes profile.

```sh
hermes galere-check --refresh-staff
```

This requests a plugin reload for each outdated, idle managed profile, then checks the response from that profile. It leaves other profiles and project settings alone.

If work was running during the update, check **Overview → In progress** and **View log**. A running turn can finish on the earlier build. **Reply received** means Galère is waiting for the next scheduler check to apply its result. Follow **Stats → Runs and skips** to confirm the next step. Avoid retrying a turn just because you reloaded the WebApp. Use [the scheduler log](SCHEDULES.md#diagnostic-log) if results stop arriving.

| What the check reports | What to do |
|---|---|
| Everything matches | Continue in Galère. |
| Could not confirm the installed build in a named profile | Let the current turn finish. Check **View profile reloads** and run `hermes galere-check --refresh-staff`. If the check still fails, verify that Hermes serves the named profile and that it has Galère enabled. |
| The gateway matches but the HTTP API is older | Reopen Galère. If Projects stays unavailable or a script needs HTTP, [refresh the API](#refresh-the-http-api). |
| Different gateway build or no Galère check on the gateway | Check that Galère is enabled. If the warning persists, restart the gateway when safe and check again. |
| Incomplete or inconsistent files | Check the source and preserve any local edits before reinstalling. For an unmodified GitHub install, use `hermes plugins install milyin/hermes-galere --enable --force` and reload the tab. |

If a restart is necessary, wait until you can interrupt other Hermes work. Run `hermes gateway restart`, reopen Galère and check again. For a self-managed foreground gateway, stop and start it the same way you normally do.

To confirm a particular Git revision, supply `--expect` followed by the first 7 to 40 hexadecimal digits of the intended commit. A matching installation alone cannot tell you whether the upstream branch has newer commits.

If the source was pinned with `--ref`, Hermes can retain that commit even after `--force`. To move a deliberate GitHub pin, review the new commit first, then include `--ref` and its full 40-character SHA on the install command. Check the result with `hermes galere-check --expect` followed by that SHA. Leave `--ref` off ordinary first installs to follow upstream updates.

If `hermes galere-check` itself is unknown, check the installed source and version with `hermes plugins list` and `hermes plugins doctor galere`. Use the default in-process plugin mode. A successful Plugin Doctor run checks code in a separate process. The live gateway can still have an earlier API loaded.

### Which workflow will my existing cards use?

Review [configuration requirements](CONFIGURATION.md#upgrading) before resuming projects.

Updating the plugin leaves saved project prompts and workflows in place. Return to **Settings → Updates → Project templates** to [review changes for each project](CONFIGURATION.md#merge-a-template-update). Only **Save changes** in a project editor activates that draft. Started cards keep their captured workflows.

Open a card and look for **Waiting to start** or **Captured pipeline**. Each waiting card takes the latest definition when it [gets its first slot](PIPELINES.md#change-a-running-pipeline). To follow future changes to the project default, choose **Edit → Pipeline → Project default**. Unstarted umbrellas follow the umbrella default.

### Refresh the HTTP API

After an update, the older HTTP API can reject a newly saved setting and suggest removing an unrecognized project field. Leave your projects unchanged. A fresh Galère tab checks the HTTP build and tries the same read through the gateway if the API is behind. The terminal check can verify the available builds but cannot tell which connection your tab uses.

If **Finish updating Galère** shows different HTTP and installed builds, run `hermes galere-check --refresh-http --require-http` in the default Hermes profile and press **Check again**. If the check reports an outdated gateway too, restart it when safe and reload the tab. Check the current state before repeating any interrupted change.

[![HTTP and installed builds, recovery commands and keyboard focus on Check again](images/stale-http.png)](images/stale-http.png)

If the builds match but the overview still fails, Galère shows the current error. For example, if you see **Access denied**, check your profile and permissions. Focus stays on **Try again** so you can press Enter after correcting the problem. Changes stay paused until the overview loads successfully.

[![Access denied with keyboard focus on Try again after the HTTP API catches up](images/overview-retry.png)](images/overview-retry.png)

For a script that calls the [HTTP API](API.md#installation-checks) directly, run `hermes galere-check --require-http` before sending commands. If it reports an older API, run this in the default profile.

```sh
hermes galere-check --refresh-http
```

This asks Hermes to reload Galère only if the running gateway already matches the installed build and the HTTP API is behind. Hermes rescans plugins during activation. Galère checks both connections again before reporting success. Follow progress under **Settings → Updates → Verify a Galère update → View API reloads**. If your Hermes version cannot reload the API, arrange a gateway restart when other work can be interrupted and repeat the check.

### Remove the plugin

Disable the scheduler first. Removing the plugin code through `hermes plugins remove galere` preserves its local plugin data on the verified Hermes version.

### Review a local repair

The Technician reports unresolved faults in [Forum](FORUM.md) to `@RepairService`. The Repair Service reproduces a fault in a separate checkout, tests its correction and records the patch, diagnosis, test, before and after results and rollback plan. A verified Galère repair can take effect automatically. This gives Repair Service the ability to change code that runs in Hermes. Use a trusted model and account. The model reports test results and its terminal has normal host and network access.

[![Repair notebook with applied, reassessing, closed and postponed fixes](images/repairs.png)](images/repairs.png)

**After an update**, the first scheduler check or opening the updated WebApp compares the new Git revision and build with the notebook. Repair Service handles the following decisions automatically.

| What the new release does | What happens to the repair |
|---|---|
| Includes the recorded source fix, or passes the original regression with a verified upstream correction | **Closed**. The original evidence and any issue or PR links remain available. |
| Still exhibits the fault | **Reassessing** while Repair Service adapts the patch in a fresh checkout and retests it. The corrected patch becomes **Applied** and the earlier record becomes **Superseded**. |
| May have fixed the problem, or a safe correction cannot be verified | **Postponed**. A new incident mentioning Repair Service can prompt a fresh reproduction and a linked correction. Routine updates leave postponed fixes alone. |

Retests run one at a time under the normal machine limits and can use model tokens. A paused scheduler keeps the queue until it resumes. After three inconclusive attempts Galère postpones the fix. A failed review leaves the release running. Follow **Stats → Runs and skips → Filter → Trigger → Repair reassessment** and **Settings → Repairs** for the evidence and decision history.

**How a local repair works.** Galère verifies the patch against a separate Git index, checks the Python files and browser build and associates the resulting tree with just the current Git commit using a local Git replacement. Hermes keeps the original branch, remote and revision. The next upstream commit checks out cleanly, even for overlapping edits. Unrecorded edits stop the update and remain available for inspection. See [the installation details](HERMES.md#local-repairs-and-hermes-updates) for Git inspection commands.

**Manual drafts.** A proposal kept as a draft has no effect on the installation. To adopt a draft yourself, inspect its recorded diff, reproduce the test and check the rollback instructions. Let current work finish, stop scheduling in **Settings → System**, then choose **Apply local patch** and confirm. Verify the build before restarting scheduling. Automatic repairs do not require these steps.

**Recovery.** For an emergency return to the released files, stop scheduling after outstanding work finishes and keep a copy of the owner's plugin data and notebook. For the standard unpinned GitHub installation, reinstall the same source with `hermes plugins install milyin/hermes-galere --enable --force`. Verify the installed revision before resuming. Use the recorded source and pin for a pinned installation. Keep a database snapshot with its matching version when rolling back a schema change.

To share a proposed or active Galère patch, [assign an App to the Repair Service](#assign-apps-to-profiles) in the default Hermes profile. In [**Settings → Repairs**](images/repairs.png), select **Allow Repair Service to publish issues and pull requests**. The checkbox stays disabled until you assign an App. Galère checks that installation for **Issues**, **Contents** and **Pull requests** write permission on `milyin/hermes-galere`.

Clearing the checkbox keeps the App assigned. Changing or clearing the assignment disables publication. An App already enabled before the update remains assigned and enabled. Local application works independently.

Review the title, diagnosis, test, before and after results and the entire patch for private data. If you choose **Create issue and PR** and confirm, Galère checks access again, applies the patch to a clean copy of upstream `main` and publishes an issue, branch and pull request. The record links to the verified issue and PR and shows the head revision. A retry checks earlier publications first. No merge happens here. If upstream has changed the files since the test, publication stops for a fresh test on that base. Local repair and update review never publish to GitHub.

For an incorrect local record, Repair Service can instead request a **local state change**. Review the object key, old and new values and reason in the dedicated Forum topic. Check the underlying evidence yourself. In particular, verify approvals, merged targets and issue closure before overriding a card’s phase. Reply exactly `@RepairService apply` in that topic to authorize that change. To decline, close the topic. A newer reply supersedes authorization until application. Review the result in the topic and the `repair.applied` event. To undo a field change, request a fresh repair with the previous value. Closing a card also schedules scratch directory cleanup, so preserve any unpublished work first.

### Publish a Hermes repair

For a bug in Hermes Agent itself, ask Repair Service in Forum to reproduce it against the configured branch of `NousResearch/hermes-agent`. This requires an active Galère project with that repository. The repository’s configured GitHub App needs **Contents** and **Pull requests** write access directly on the upstream repository. Access to a personal fork alone is insufficient. Without permission, keep the proposal local. Use the separate controls above for Galère plugin patches.

Repair Service fetches a separate public checkout, tests there and records its test observations. In **Settings → Repairs**, check the baseline, reproduce the test and inspect the complete `repair.patch`, including new files and regression cases. Only ordinary UTF-8 text files outside GitHub workflows are supported. The new contents of changed files together must fit within 2 MB. Never install this checkout as a Galère plugin.

Review the bot, target, patch digest, PR title, problem explanation, fix and tests in the separate **Publish a Hermes repair upstream?** topic. Remove private details from the patch and text before approving. Automated checks cannot identify all private information. Reply exactly `@RepairService publish` there to authorize the public branch and PR. Close the topic to decline. Local review and `@RepairService apply` do not authorize GitHub writes.

The latest reply must still authorize each write. Withdrawing approval stops subsequent writes and leaves any published content in place. If interrupted, ask Repair Service to retry the same topic and renew the exact authorization if needed. If the base moved before publication, request a fresh candidate and test it again. The verified PR URL and head appear in the topic and repair record. Publication leaves installation and integration decisions with you.

## 9. Troubleshooting

| Symptom | What to check |
|---|---|
| No sidebar entry | Enable both components in Hermes Market, reload the browser and check the plugin diagnostics. Start in the default Hermes profile. |
| Blank prerequisite checks or “Unknown operator command” after an update | [Verify the running version](#verify-an-update). A new tab can still reach an old gateway. Keep your project and key in place. |
| Finish updating Galère | Copy any unsaved edits. Follow the message to reload the tab or restart the gateway when safe. After the gateway is available, choose **Check again**. |
| Can’t select interface text to copy | Turn on **Allow text selection** in **Galère → Settings → Developer settings** or **Hermes Settings → Plugins → Galère**. With a form open, press **Ctrl+K** or **⌘K** and choose **Toggle Galère text selection** to keep your draft. Drag across the text, then press **Ctrl+C** or **⌘C**. Hermes remembers the choice for all Galère projects in this browser. |
| Reloading the Galère page shows a chat | Hermes 1.0.5 can restore the page before it has loaded plugin routes. In the Hermes sidebar, open **Settings**, then **Galère**. |
| Connect a project is disabled | Open [Prerequisites](#prerequisites). Check every required row and the App’s installation permissions. For a project, add Issues and Pull requests read and write access and Checks and Commit statuses read access to a backup-only App. Choose **Check again** after a change. |
| Missing key | Switch to the default Hermes profile. Check the numeric App ID and choose **Import .pem**. If the running gateway still uses a previous setting after a CLI import, restart it. |
| Cannot read the file in the terminal | Check that the gateway user can read the download. If the file is on the browser device, use **Import .pem** there. |
| Invalid private key | Choose the original `.pem` downloaded under the App's **Credentials → Key pairs**. Use one unencrypted RSA key per file. A manually entered base64 value must encode the whole file exactly once. |
| App verification fails | Match the App ID, slug and installation ID. Check that the key belongs to that App. Check repository selection, the target branch, human login and gateway clock. Review any pending organization approval. |
| Copilot unavailable | Check that the **gateway user** can run `copilot --version`. Run `copilot login` as that user, then **Check again**. If the CLI cannot report its settings, update the standalone CLI. See [Copilot setup](#how-copilot-runs). |
| Model or reasoning level unavailable | In **Workflow → Team**, edit the Worker and choose **Load Codex models**, **Load Copilot models** or **Load Ollama models**. For a saved list, choose **Check models again**. Choose an available model and level. If a started card still uses an old setting, [review the effects of restarting](CARDS.md#retry-park-restart-or-delete) before replacing its saved workflow. |
| Codex unavailable | Check the service’s `PATH` and `HOME`, then run `codex login status` as the user running Hermes. Codex needs working model access even if Hermes chat already works. |
| Codex could not open a session or grant full access | Check that Codex starts under the Hermes account. If an organization manages that account, ask its administrator whether it allows [unattended sessions with full access](#how-codex-runs). |
| Codex needs interactive attention | Open the session log. If a tool needs you to sign in or answer a question, resolve it and retry the step. Galère never invents an answer. |
| App authenticates but no installation is found | Check the repository spelling. In GitHub Apps open **Edit → Install App → Configure** and add that repository. Check for pending organization approval. |
| Label missing or unknown | Open the repository’s labels. Create or correct the exact label, confirm Issues access and try **Verify access** again. |
| A form says settings changed | Keep a copy of your edits. Reload the current project, review the newer values, then reapply only the changes still needed. |
| Showing the last available data | Reconnect to Hermes and choose **Try again**. If a submission lost its reply, refresh to check whether it succeeded before repeating it. |
| Waiting for gateway | Check the gateway, global Hermes pause and `hermes cron list`. The `galere-pulse` job belongs to the default profile. Enable it from **Settings → System**. Check that Hermes can load plugin CLI commands. |
| No progress after a group of tasks | Open [Project direction](CARDS.md#umbrella-issues). Check outstanding links, holds and dependencies on the umbrella card. Its assessment runs without a schedule. For a project-wide review inspect the planning log, schedule and optional triggers. |
| Verifying reply | Open the card’s run log. Galère keeps the answer and retries verification automatically. Check access and connectivity if it persists. |
| A Worker keeps returning invalid replies | Open **Stats → Replies**. Inspect the field and the correction in **View log**, then try a sample in [Test reply](PIPELINES.md#test-a-reply). A running card keeps its captured contract. |
| Manager sees no task | Check open state, exact repository, intake label and external authorization. Read **Stats → Runs and skips** and the last Manager run. Test the managed profile's model access. |
| Waiting for delivery | Check the operator account, current PR heads, signed review comments and outstanding dependencies. The issue URL must be present in each PR body. |
| A run stalled | Inspect its session and events. Check resource floors, access, model reasoning support, approvals and the checkout. Retry keeps the original workflow. To use edited settings, restart the card after preserving unpublished work or have the Technician repair it. |
| Project is active but no Worker starts | Check **Overview → Processing → Stats · Worker slots** for [project and global usage](SCHEDULES.md#worker-slots) and **Stats** for CPU, memory or disk refusal markers. Also check operator holds, missing Workers and the project's next due Manager pass. |
| Staff have not answered a Forum message | Check the selected recipients and the status beside each mention. [Check delivery](FORUM.md#what-happens-after-a-mention) and open the linked run log. |
| Frequent missed runs | Check **Stats → Runs and skips** for overlap, slow invocations and resource pressure. Adjust intervals or project slots before increasing the alert threshold. |

Use the [WebApp API and Staff reference](API.md) for request formats, [the contracts](CONTRACTS.md) to interpret recorded states and [the test guide](TESTING.md) to reproduce an incident without real credentials. Redact private links, transcripts, local paths and customer material before sharing a report.
