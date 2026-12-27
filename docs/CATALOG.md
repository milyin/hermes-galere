# Preparing Galère for the Hermes catalog

The source installation is usable independently of the catalog. A catalog entry needs a public revision and human review from Nous. No entry is submitted by Galère.

## Release procedure

1. Read the [catalog admission policy](https://github.com/NousResearch/hermes-agent/blob/main/plugin-catalog/README.md#admission-policy) and [submission guide](https://github.com/NousResearch/hermes-agent/blob/main/apps/docs/content/en/developer-guide/plugins/catalog-submission.md). The implementation targets the interfaces in [Hermes v1.0.5](https://github.com/NousResearch/hermes-agent/tree/e84079c39520fd83a678a41cbeaab2c01dc4c114). Review the latest policy and supported versions when publishing.
2. Run the [test suite and the installed-plugin exercise](TESTING.md). Check the intended platforms. macOS remains a target awaiting a native test. Confirm the runtime and installation disclosures in all three introductions. Decide on distribution terms before a public release. The repository currently makes no explicit license grant.
3. Use the same new version in `plugin.yaml` and `galere/__init__.py`. Run `npm run build --prefix ui` and commit both `desktop/plugin.js` and `dashboard/manifest.json` along with the reviewed files and screenshots. Run `npm test --prefix ui` and the [live upgrade test](TESTING.md#live-installs-and-upgrades) on the candidate commit. Check that the release tree has no credentials, test environments or private reports.
4. Run the validation commands below from the root of a clean checkout at the exact revision intended for submission. Use a disposable Hermes home for tests. The Python entry generator needs PyYAML.

```sh
hermes plugins validate "$PWD" --install-deps
hermes plugins doctor "$PWD" --ci
mkdir -p dist
python scripts/catalog_entry.py HEAD > dist/galere.yaml
git rev-parse HEAD
```

5. Inspect the generated entry. Check that `docs_url` opens the [published documentation](https://milyin.github.io/hermes-galere/docs/). Confirm that an unauthenticated clone of `https://github.com/milyin/hermes-galere` contains the full pinned SHA and all referenced documentation and images. A local validation with a Git mirror cannot establish public reachability.
6. The owner or a major contributor can submit a pull request to `NousResearch/hermes-agent` adding only `plugin-catalog/galere.yaml`. Include the functionality, why it is useful, the following disclosures, tests and remaining limitations. The entry uses the community tier and automation category. Review or merge is up to the maintainers. New pins require new reviews.

## What to disclose in the submission

Galère manages projects through its own card engine, configurable Worker pipelines and a browser UI in Hermes. GitHub Manager and Project Manager profiles administer each project. A Technician and Repair Service are shared. Workers use Codex or GitHub Copilot CLI, selected per Worker. Three editable pipelines cover code delivery, investigation reports and whole-goal review. The operator decides whether to approve an integration, plan change or completed objective. The project keeps requirements and results in its existing repositories.

| Surface | Use |
|---|---|
| `plugin.yaml` and `__init__.py` | Register one tool, `galere_staff`, the `pre_llm_call` Staff context and `pre_tool_call` managed tool hooks, the `webapp` plugin RPC, the operator commands `galere-import-key`, `galere-check` and `galere-session` and internal scheduler command `galere-pulse`. |
| `desktop/plugin.js` | Readable browser bundle built from `ui/` with esbuild. Uses Hermes SDK contributions and scoped REST. When Hermes still serves an older dashboard, the [authenticated gateway RPC](HERMES.md#how-an-update-reaches-a-running-webapp) reaches the same handlers in the updated plugin. React and the SDK come from the host. No runtime download of UI code. |
| `dashboard/` | Python API on the authenticated Hermes plugin mount. No separate public server. Private Unix sockets carry GitHub Manager requests during authorized passes. |
| Credentials | The default profile can import an RSA PEM through the authenticated WebApp or `hermes galere-import-key`. The importer saves the encoded key by App ID via the Hermes secret store. It discards the file path. Galère reads `GALERE_GITHUB_KEYS` to sign GitHub App assertions. Git and `gh` share private temporary App configurations for GitHub Manager runs, automated Workers and configuration backups. Direct Worker terminals supply renewable App access to each `gh` command and Git credential request. Each CLI handles its own model credentials. |
| Dependencies | Hermes supplies the Python runtime libraries, including Pydantic for reply validation. Test-only packages are listed in `requirements-dev.txt`. The operator supplies `hermes`, `git`, `gh` and at least one of `codex` and `copilot` on the gateway PATH. No external binary installer is included. |
| Files and processes | Reads model settings, profile locations, pause state, available machine resources and process identity. Creates managed profiles and links, an explicitly enabled native Hermes cron script and one supervisor per invocation. A supervisor can survive gateway restart. The UI can request cancellation. |
| Network and side effects | Uses GitHub.com and the selected model providers. Model use can incur charges. All Staff have the Hermes terminal, including during local repair. Galère runs Worker commands without a sandbox or approval prompts. Workers can change any file and access any network destination available to the Hermes account. They can post issues, comments, reviews, commits and PRs. Repair Service can edit project and workflow settings. The merge queue integrates approved PRs and runs commands configured by the operator or Repair Service with the Hermes account’s access. Managed policies and branch protections still apply. |
| [Forum](FORUM.md) | Staff use topics to discuss problems with one another and the operator. A mention shares all earlier messages with that participant. Mentioning Staff may start a model turn. Anyone with operator access to the WebApp can read all discussions. |
| Retention | Keeps local cards, Forum posts, history, diagnostics, checkouts, metrics and repair records. Age and disk limits govern details. Commits project configuration and Worker memory in Git and optionally pushes them to a dedicated backup branch. A trusted base can change the active project settings. No usage telemetry is sent by Galère. |
| Updates | Repair Service can change the running plugin automatically after testing a local patch in a separate checkout. Hermes installs releases independently. Each new revision triggers reassessment of local fixes. GitHub publication requires confirmation. Catalog updates use a new reviewed pin. |

The default in-process plugin mode is needed for the cron entry point. Keep the risks, setup and recovery instructions visible in the [README](../README.md) and [setup guide](SETUP.md). See the [verification record](VERIFICATION.md) for what has actually been exercised.

## WebApp gallery

These are [reproducible browser captures](TESTING.md#operator-tasks-and-accessibility) of the shipped WebApp component with a synthetic project. The displayed scheduler, grants, workload and machine readings are simulated.

![Merge queues with approved revisions, current checks and a coordinated delivery](images/merge-queues.png)

![Prerequisites showing installed tools, missing App key and the next setup action](images/prerequisites.png)

![Register a GitHub App with a prefilled form, permission guidance and App ID](images/setup.png)

![Overview with approvals, an operator question and two active Workers](images/overview.png)

![Replying to a card question and choosing which Staff to notify](images/forum.png)

![Cards in dark mode with dependencies and inherited priority](images/cards.png)

![Six-hour timeline with card and schedule lanes, occupied slots and machine readings](images/stats.png)
