# Verification and limits

Run the [test suite](TESTING.md#run-the-tests) from a committed development checkout. Use temporary Hermes homes for installer tests. The suites below exercise the same scheduling, persistence and delivery code as the installed plugin.

## What to verify

| Behavior | How to check it |
| --- | --- |
| A Worker completes while the gateway is down | [Restart scenarios](scenarios/gateway-restart.yaml) and [process recovery](../tests/test_recovery.py) check ownership, slot accounting and collection of the saved reply. |
| A configuration change leaves started work intact | [Dispatch tests](../tests/test_dispatch.py) check that unstarted cards take the new definition and active cards retain their captured instructions, sessions and assignments. |
| A review can go to the operator | [Scratch directory tests](../tests/test_review_workspace.py) compare local checkouts with a disposable origin. They verify that selected evidence survives closure and interrupted collection. Unpublished commits or other files still send the card back for correction. |
| The merge queue can publish | [Delivery tests](../tests/test_delivery.py) use disposable Git repositories to exercise changing targets, generated files, partial delivery and restart. [Approval checks](../tests/test_manager.py) reject a changed PR head. |
| A project can be restored | [Project document tests](../tests/test_documents.py) cover typed resources, template edits and Git backups. [Storage tests](../tests/test_operations.py) verify that an incompatible database stays untouched. |
| A repair survives interruption | [Repair tests](../tests/test_patch_updates.py) interrupt a switch at each write boundary and check the active build, Git state and repair notebook. |
| Installation and updates work through Hermes | The [installed plugin test](TESTING.md#installed-hermes-and-browser) drives the CLI, gateway, cron script and WebApp with loopback services. The [installer tests](TESTING.md#live-installs-and-upgrades) exercise fresh installs and same-format updates. |

The [browser scenarios](TESTING.md#operator-tasks-and-accessibility) cover keyboard navigation, small screens and accessible names. Run them in Chromium and Firefox after changing the interface.

## Limits and checks for a real deployment

- **Live accounts.** The delivery tests use temporary repositories and scripted model replies. They verify routing for supplied agent decisions. Model judgment, real account access, token policies, GitHub protections, CI and project commands need a first small delivery under the operator's own settings. Follow [the first delivery procedure](FIRST-ISSUE.md).
- **Host behavior.** Use the default in-process plugin mode. A direct browser reload can show chat until the contributed page loads. Open **Settings**, then **Galère** in the Hermes sidebar to return. See [host reproducers](HERMES.md#host-limits-and-reproducers).
- **Process lifetime.** The Linux tests cover gateway restarts. A machine reboot can lose a live process. Recovery then uses durable results or bounded retries with retained harness history when available. macOS and the stock launchd gateway still require a native run. Windows is outside this release.
- **Access and costs.** Workers have the Hermes account’s full file and network access. Commands run without approval prompts. An unexpected request for human input still interrupts the turn. Stats record the usage reported by the harness. Monetary totals remain unavailable when an adapter provides no price.
- **Distribution.** The catalog file is a submission draft. Publish the exact reviewed commit and documentation, choose distribution terms and complete the [catalog review process](CATALOG.md) before advertising a public catalog install.
