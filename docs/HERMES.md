# Hermes integration and recovery

These are investigation notes for the [first-release design](../DESIGN.md). They describe a proposed integration and a Linux experiment. Galère has no installed implementation yet.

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

This verifies the transport under WSL2 with a functioning systemd user manager. A Galère plugin, a real gateway restart, delivery to a card and hosts without a user manager remain to be tested.

### macOS

Hermes supports a [launchd gateway](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/hermes_cli/gateway_launchd.py#L372-L475). Apple's [launchd job documentation](https://github.com/apple-oss-distributions/launchd/blob/main/man/launchd.plist.5#L363-L369) describes cleanup of remaining members of a job's process group. Verify an independent lifetime for the per-run process under the stock service. Repeat the active and completed turn tests on macOS before claiming support.

## Reconciliation rules to test

Keep a durable record of each invocation with its project, card or schedule, Worker, run ID, workspace, harness session, turn ID when available, process identity, configuration and timestamps. Do not rely on a process ID alone. Keep connection details private. A reconnect attaches to an existing invocation without submitting a second prompt.

| Interruption | Expected result |
|---|---|
| Before a turn is acknowledged | Inspect the live Worker and saved state before retrying. |
| During an active turn | One Worker, one occupied project slot and one continuous timeline block. |
| After the reply but before the card transition | Apply the result once, including across a second restart. |
| While an operator has control | Preserve exclusive control or the frozen card. Avoid automated handoff. |
| During a scheduled run | Adopt the run and skip overlapping occurrences. Leave missed occurrences skipped. |
| After a confirmed exit with no reply | Request the latest result from the same Worker under the bounded retry policy. |
| After Restart Card | Ignore results from the previous attempt. Start the new pipeline in clean workspaces. |

These rules guard local routing. External effects such as publishing a PR still require checking what the Worker already did. The [gateway restart scenario](scenarios/gateway-restart.yaml) models both reconnecting during a turn and collecting a result after an outage. The [test plan](TESTING.md#where-to-run-the-scenarios) also calls for real process tests on both target platforms.

## Host checks before implementation

On 17 December 2026, 142 selected upstream tests passed twice against an isolated copy of [Hermes e84079c395](https://github.com/NousResearch/hermes-agent/tree/e84079c39520fd83a678a41cbeaab2c01dc4c114) under WSL2. They cover WebApp package discovery, secondary profiles, plugin storage, credential scoping, root configuration, cron and worker recovery. Each run reported six thread warnings from simulated timeouts in the upstream [fake worker processes](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/tests/cron/test_restart_safe_worker.py#L248-L258). The Galère scenarios still need a runner.

Two findings affect the WebApp. Hermes has [a headless package discovery test](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/tests/hermes_cli/test_webapp_desktop_plugin_halves.py#L1-L86). A [secondary profile can reject a plugin WebSocket with HTTP 501](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/tests/hermes_cli/test_plugin_secondary_profile_host.py#L199-L216). Test live viewing, input and recovery over authenticated requests even when sockets are unavailable.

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

- **UI.** Hermes directs new [WebApp extensions](https://github.com/NousResearch/hermes-agent/blob/main/apps/docs/content/en/user-guide/features/extending-the-dashboard.md#extending-the-dashboard) to the Desktop Plugin SDK. Its [single-package layout](https://github.com/NousResearch/hermes-agent/blob/main/apps/docs/content/en/developer-guide/desktop-plugin-sdk.md#a-backend-for-your-plugin) combines the agent plugin, `desktop/plugin.js` and the Python API. Use the SDK's scoped REST and socket calls. Refetch state after a disconnect and support polling. Verify browser-only installation without starting Electron.
- **Shared state.** [Plugin storage](https://github.com/NousResearch/hermes-agent/blob/main/apps/docs/content/en/developer-guide/plugins/index.md#store-durable-state) follows the active agent. The [SDK also routes calls by active profile](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/apps/docs/content/en/developer-guide/desktop-plugin-sdk.md#L1583-L1597). Propose one installation owner for project records, scheduling and card mutations. Staff call the same card API. Test switching profiles during a run and confirm that the same card, project and slots remain visible. Verify the supported way to reach the owner from every managed profile.
- **Schedules.** Use the [published cron API](https://github.com/NousResearch/hermes-agent/blob/main/apps/docs/content/en/developer-guide/plugins/index.md#schedule-a-job-once-and-read-where-cron-delivers-it) where applicable. Ensuring a named job exists does not update an existing prompt or schedule. Verify updates and removal separately. Configure [missed runs](https://github.com/NousResearch/hermes-agent/blob/e84079c39520fd83a678a41cbeaab2c01dc4c114/apps/docs/content/en/user-guide/features/cron.md#L1344-L1361) to skip for Galère jobs only. Check overlap separately from catch-up.
- **Catalog.** The [Nous admission rules](https://github.com/NousResearch/hermes-agent/blob/main/plugin-catalog/README.md#admission-policy) require reviewed version pins, public extension points, declared capabilities, managed credentials and respect for approvals. Verify unattended Codex launches and GitHub App identity selection through supported interfaces. The Repair Service can offer a local alternative for explicit operator installation. It must leave the catalog copy untouched. Validate setup, upgrade and rollback on a disposable project before submission.
