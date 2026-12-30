# Hermes integration and recovery

These notes describe the [design](../DESIGN.md) and its integration with Hermes. See [Contracts](CONTRACTS.md) for the interfaces and [Verification](VERIFICATION.md) for checks of the installed plugin.

## Keeping a Worker alive

Hermes should own scheduling. A short-lived process dedicated to a single invocation should own its harness connection and save the result even when the gateway is unavailable. That process can exit after the run. The new gateway can then resume observation or read the saved result. A browser connection has no role in keeping the Worker alive.

The distinction matters for three reasons.

- Hermes cancels [plugin background tasks](https://github.com/NousResearch/hermes-agent/blob/main/apps/docs/content/en/developer-guide/plugins/index.md#clean-up-on-unload-and-run-supervised-background-tasks) when it unloads a plugin. An in-memory task can watch a Worker, but it cannot guarantee the Worker's lifetime.
- The previous workflow's [Codex supervisor](https://github.com/milyin/hermes-kanban-workflow/blob/e066441c5c4e180e69d7925824598fc90a59624b/workflow/codex_session.py#L321-L349) terminates the app server when the launcher's control pipe closes. The process holding that pipe would itself have to survive.
- Codex separates [resuming a thread](https://developers.openai.com/codex/app-server/) from starting a turn. [Live event replay](https://github.com/openai/codex/blob/main/codex-rs/app-server/README.md#rejoining-a-running-thread) is best effort. A reconnect should read the recorded state before relying on live events.

### Linux

The [gateway service definition](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/hermes_cli/gateway_systemd_unit_text.py#L75-L83) uses [systemd's mixed kill mode](https://www.freedesktop.org/software/systemd/man/latest/systemd.kill.html). A child left in the gateway's control group can be killed during restart. Hermes runs some [scheduled work in a separate user scope](https://github.com/NousResearch/hermes-agent/blob/main/apps/docs/content/en/user-guide/features/cron.md#restart-safe-workers-under-systemd). Its [scheduler](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/cron/scheduler.py#L718-L736) distinguishes scoped script jobs from agent turns. There is no general guarantee for plugin children.

On 17 December 2026 a disposable test used systemd 249, Codex CLI 0.178.0, a temporary Codex home and a local simulated model response. No project, real model, credentials or running Hermes service participated.

1. A temporary service with the gateway's kill mode launched a Codex app server in its own transient user scope. The test client opened a thread on a private Unix socket, started one turn and disconnected while the local endpoint held the response.
2. The service restarted. A fresh client reconnected to the original socket and resumed the same thread. Codex reported the turn as active.
3. The service stopped again. The local endpoint finished the response with the controller offline. After starting a replacement service, a fresh client retrieved the completed turn by its original ID.

Three consecutive trials each produced one endpoint request and one completed turn. An earlier check using an empty thread returned no saved conversation on resume. Save the invocation record before starting work and reconcile the boundary between creating a thread and starting its first turn.

This early experiment verified the transport under WSL2 with a functioning systemd user manager. The implementation uses stdio between each supervisor and Codex. The [installed-plugin test](../tests/native.py) separately exercises card delivery across actual gateway restarts.

### macOS

Hermes supports a [launchd gateway](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/hermes_cli/gateway_launchd.py#L372-L475). Apple's [launchd job documentation](https://github.com/apple-oss-distributions/launchd/blob/main/man/launchd.plist.5#L363-L369) describes cleanup of remaining members of a job's process group. Verify an independent lifetime for the per-run process under the stock service. Repeat the active and completed turn tests on macOS before claiming support.

## Reconciliation rules to test

Keep a durable record of each invocation with its project, card or schedule, Worker, run ID, scratch directory, harness session, turn ID when available, process identity, configuration and timestamps. Do not rely on a process ID alone. Keep connection details private. A reconnect attaches to an existing invocation without submitting a second prompt.

| Interruption | Expected result |
|---|---|
| Before a turn is acknowledged | Inspect the live Worker and saved state before retrying. |
| During an active turn | One Worker, one occupied project slot and one continuous timeline block. |
| After the reply but before the card transition | Apply the result once, including across a second restart. |
| While an operator has control | Preserve exclusive control or the frozen card. Avoid automated handoff. |
| During a scheduled run | Adopt the run and skip overlapping occurrences. Leave missed occurrences skipped. |
| After a confirmed exit with no reply | Request the latest result from the same Worker under the bounded retry policy. |
| After Restart Card | Ignore results from the previous attempt. Start the new pipeline in clean checkouts. |

These rules guard local routing. External effects such as publishing a PR still require checking what the Worker already did. The [gateway restart scenario](scenarios/gateway-restart.yaml) models both reconnecting during a turn and collecting a result after an outage. The [test plan](TESTING.md#where-to-run-the-scenarios) also calls for real process tests on both target platforms.

## Host checks before implementation

On 17 December 2026, 142 selected upstream tests passed twice against an isolated copy of [Hermes e84079c395](https://github.com/NousResearch/hermes-agent/tree/e84079c39520fd83a678a41cbeaab2c01dc4c114) under WSL2. They cover WebApp package discovery, secondary profiles, plugin storage, credential scoping, root configuration, cron and worker recovery. Each run reported six thread warnings from simulated timeouts in the upstream [fake worker processes](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/tests/cron/test_restart_safe_worker.py#L248-L258). The [Galère runner](../tests/replay.py) is a separate suite.

Two findings affect the WebApp. Hermes has [a headless package discovery test](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/tests/hermes_cli/test_webapp_desktop_plugin_halves.py#L1-L86). A [secondary profile can reject a plugin WebSocket with HTTP 501](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/tests/hermes_cli/test_plugin_secondary_profile_host.py#L199-L216). Galère uses authenticated requests for both viewing and input, including on secondary profiles.

To reproduce these checks, run the following from the pinned Hermes source with its test dependencies, a disposable home and no inherited credentials. Let the individual test fixtures choose their installation directories. Setting a shared `HERMES_INSTALL_STATE_DIR` caused five failures in the first restart test run.

```sh
python -m pytest -q \
  tests/hermes_cli/test_webapp_desktop_plugin_halves.py \
  tests/hermes_cli/test_dashboard_plugin_routes_secret_scope.py \
  tests/plugins/test_plugin_storage.py \
  tests/cron/test_cron_plugin_api.py \
  tests/hermes_cli/test_plugin_secondary_profile_host.py \
  tests/hermes_cli/test_config_effective.py::test_load_root_config_reads_root_keys_and_secrets_from_inside_a_profile_scope \
  tests/cron/test_restart_safe_worker.py \
  tests/cron/test_restart_safe_worker_death_evidence.py
```

## Public integration points

- **WebApp** uses the [Desktop Plugin SDK](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/apps/docs/content/en/developer-guide/desktop-plugin-sdk.md). The single repository contains the Python plugin, `desktop/plugin.js`, `dashboard/manifest.json` and `dashboard/plugin_api.py`. The latter mounts the [profile-aware API](API.md). The frontend registers a sidebar entry and a page, uses `ctx.rest` with a [gateway connection for live upgrades](#how-an-update-reaches-a-running-webapp) and opens profile conversations with `host.newChat`. The operator does not need Electron.
- **Text selection** uses [Hermes’ selectable text attribute](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/apps/desktop/src/styles.css#L1529-L1539) on Galère views. Developer settings, the Hermes plugin settings page and the command palette share the `allowTextSelection` preference in [`ctx.storage`](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/apps/desktop/src/contrib/plugin.ts#L222-L242). It stays in the browser across project changes. The command palette can change it with a form open.
- **Profiles** use [plugin storage](https://github.com/NousResearch/hermes-agent/blob/main/apps/docs/content/en/developer-guide/plugins/index.md#store-durable-state) and the standard Hermes profile tree. Galère creates profiles with `hermes profile create`, enables the owner’s plugin through linked local installations, and records which profiles it manages. The owner resolves the App secret through `agent.secret_scope.get_secret`. The profiles share a database and never receive the private key in a tool result. See [the ownership rules](CONTRACTS.md#ownership-and-persistence).
- **GitHub App keys** are imported in the default profile through the WebApp or `hermes galere-import-key`. Both use the [public Hermes secret store](https://github.com/NousResearch/hermes-agent/tree/e84079c39520fd83a678a41cbeaab2c01dc4c114/hermes_secret_port). The local provider checks the active profile and credential administration rights. Galère stores the encoded key by App ID in the `GALERE_GITHUB_KEYS` secret. The [installer and import walkthrough](TESTING.md#terminal-and-installation-prompts) checks that installation skips the settings editor and the operator can import a key afterwards.
- **Scheduling** uses the Hermes CLI to create, edit, resume and remove one `--no-agent` script job in the default profile, with `--catch-up off`. The script runs the registered internal command `hermes -p default galere-pulse`. Galère's own UTC timers handle project and Staff occurrences. Repeated settings edits preserve an unchanged job's due time.
- **Staff** use a registered `galere_staff` tool and a `pre_llm_call` hook for role instructions. Scheduled calls run through `hermes -p <name> chat`. A `pre_tool_call` hook limits managed profiles to the Staff tool, memory and tool discovery, including interactive chats. Staff repository changes go through App-backed actions. The Project Manager is interactive. The GitHub Manager's repository actions run inside an authorized Manager pass. The Technician and Repair Service are installation-wide.
- **Installation and catalog** use the [Nous plugin admission rules](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/plugin-catalog/README.md#admission-policy). [Catalog preparation](CATALOG.md) records the manifest, capability disclosures and review steps.

## How an update reaches a running WebApp

Hermes can reload a plugin in the gateway while an older WebApp API is still serving requests. On Hermes 1.0.7 we reproduced this after both CLI update paths. The old API returned HTTP 200 and rejected the newly introduced `check_prerequisites` command. Reopening the browser did not replace those routes.

[Hermes scopes plugin REST calls to the focused chat](https://github.com/NousResearch/hermes-agent/blob/064c0c9df2d1df27a813b5978bcd11fd757dcb2d/apps/desktop/src/store/focused-agent.ts). A different profile may have no Galère routes. For a non-default chat, the WebApp uses `host.profileRoutes` to find the default backend on the chat’s connection and calls `plugin.galere.webapp` through `host.requestProfile`. This leaves the chat selected. A missing route prompts the operator to open Default. Key import, plugin updates and repair controls still require the default profile.

With Default selected, the WebApp reads `overview` using the [Desktop SDK](https://hermesagent.com/docs/developer-guide/desktop-plugin-sdk) helper `ctx.rest`. A successful overview includes the dashboard and installed builds. If the API instead returns HTTP 200 with `ok: false`, the WebApp requests `GET /status` on that same connection. This endpoint reads the builds without parsing installation settings. When the builds differ, the WebApp checks the same overview using `host.request` and the [plugin RPC](https://hermesagent.com/docs/developer-guide/plugins) registered as `plugin.galere.webapp`. The tab switches only after the gateway overview confirms the same installed build as the HTTP API and the tab. Both paths use [the same Python handlers](../galere/api.py), validation and profile rules. The WebApp never changes connections on a permission or network error, or retries a write automatically.

The [verification command](../galere/activation.py) uses the [Hermes gateway client protocol](https://hermesagent.com/docs/developer-guide/gateway-ssh-clients) to query both connections with one-use credentials. It compares the gateway instance identifiers and reports a stale standalone HTTP API separately.

An explicit `--refresh-http` asks Hermes to [activate Galère](https://github.com/NousResearch/hermes-agent/blob/364f6582025d4c9c85690e1030924699f175b02d/hermes_cli/web_routers/dashboard_ui.py#L310) in the default profile when only the HTTP API is behind. Hermes checks the profile and [reloads changed dashboard routes](https://github.com/NousResearch/hermes-agent/blob/364f6582025d4c9c85690e1030924699f175b02d/hermes_cli/web_server_plugin_remount.py#L151). Galère verifies both builds through fresh connections to the same gateway. The command leaves restart decisions to the operator.

Hermes watches Python code and manifests inside `dashboard/`. To include edits to the sibling `galere/` package, prompts and frontend, [the build](../ui/build.mjs) stamps the same content identifier into the dashboard manifest and the browser bundle. Rebuild both after changing runtime files. [Installation checks](API.md#installation-checks) detect mixed versions, including an old browser tab. [Replay the upgrade](TESTING.md#live-installs-and-upgrades) before release.

## Local repairs and Hermes updates

The [Updates page](SETUP.md#verify-an-update) rechecks the exact offer with `hermes plugins check-updates --json`, delegates to `hermes plugins update galere` in Default and verifies the installed revision and bundle. The [Hermes transaction](https://github.com/NousResearch/hermes-agent/blob/064c0c9df2d1df27a813b5978bcd11fd757dcb2d/hermes_cli/plugins_transaction.py) owns staging, source and policy checks, activation and the installation record. Hermes can update independently of Galère's WebApp.

A [repair](../galere/patches.py) belongs to one upstream commit. The notebook and candidate Git repositories live in the owner's plugin data, outside the installed checkout. Galère verifies the saved diff, builds the candidate tree in a temporary Git index and checks the stamped bundle and Python sources. It records an intent before switching trees. On interruption the next check restores the last confirmed index and ref only if they match that intent. The switch shares the owner's [Hermes plugin update lock](https://github.com/NousResearch/hermes-agent/blob/064c0c9df2d1df27a813b5978bcd11fd757dcb2d/hermes_cli/plugins_auto_update.py). Galère releases that lock before calling the native installer.

Git shows the active local commit through `refs/replace/<upstream commit>`. Its parents follow the upstream history, including a shallow boundary. Stacked repairs replace the same ref and each keeps its own diff. The branch and Hermes revision still identify upstream. A fast-forward checks out the new tree, including upstream versions of repaired files and deletion of local additions. No stash, Git hook or merge is needed. To inspect an installation, run these read-only commands inside its plugin directory.

```sh
git status --short --branch
git log -1 --oneline --decorate
git replace -l
git --no-replace-objects log -1 --oneline
git --no-replace-objects diff HEAD
```

The [release check](../galere/reassessment.py) runs on the first owner overview and on scheduler checks. It compares revision and build, removes only the recorded obsolete ref and checks saved source hunks without generated build IDs or tests. A closed PR alone does not establish that the fix is present. An uncertain active fix becomes a durable Repair Service task. New local builds on the same base leave the remaining queue intact. A new upstream release invalidates decisions still in progress. Existing job supervisors keep their turns, and busy profiles reload after collection. A disabled scheduler or Hermes emergency stop prevents new review turns.

## Host limits and reproducers

1. **Plugin isolation.** In an isolated Hermes 1.0.5 home set `plugins.isolation` to `host`, enable the plugin and run `hermes galere-pulse --help`. The external host mode omits `ctx.register_cli_command`, as also reported by `hermes plugins validate`. Galère checks command availability before enabling cron. Use Hermes' default in-process plugin mode for automation.
2. **Direct page reload.** On the Hermes 1.0.5 browser renderer, enable the Desktop component, open Galère, then reload the browser tab while on `#/galere/`. The host can render the chat before contributed routes load. Open **Settings**, then **Galère** in the Hermes sidebar. This restored the page and its text selection preference in both Chromium and Firefox. The trailing slash prevents the host from treating `galere` as a stored chat ID during startup. The plugin leaves the host router untouched.
3. **Interactive requests.** Galère requests full access for [Codex](SETUP.md#how-codex-runs) and [Copilot](SETUP.md#how-copilot-runs) commands when starting and resuming its own sessions. A tool can still ask for input. The supervisor stops that turn and records the request in its session log.
