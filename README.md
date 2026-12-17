# Galère

**English** · [Français](README.fr.md) · [Русский](README.ru.md)

**An autonomous software development team for [Hermes Agent](https://github.com/NousResearch/hermes-agent).**

You set the goals for your project. Galère plans the work, assigns tasks, and follows each change through development and independent review. You decide what gets merged.

> We’re designing Galère. There’s no plugin to install yet.

## From issue to pull request

You open a GitHub issue and add the label for your Galère installation.

> If I mistype the model name during setup, let me correct it without losing my earlier answers.

1. The **GitHub Manager** creates a card linked to the issue. Galère starts the project’s pipeline when the card is eligible.
2. The **Developer** reproduces the problem, fixes the installer, and opens a pull request with test results.
3. The **Reviewer** tests the proposed revision. They mistype the model name, correct it, and check that the earlier answers are still there. If the check fails, the same card goes back to the Developer.
4. You approve the change. The **GitHub Manager** records your approval and the **Merger** integrates the fix once its dependencies are satisfied.

If a run stalls, the **Technician** attempts recovery and can call the **Repair Service**. Decisions that need your attention appear in the Hermes WebApp.

## How Galère fits into Hermes

Galère builds on the process in [Hermes Kanban Workflow](https://github.com/milyin/hermes-kanban-workflow). It will manage its own cards without depending on Hermes Kanban. Cards track assignments, dependencies, and progress. Requirements, technical discussions, and review findings stay in the linked issues, pull requests, and project documents.

Hermes profiles administer the workflow. Workers use Codex directly in the first release. The [first-release design](DESIGN.md) targets Linux and macOS and describes how Galère will reconnect to Workers after a gateway restart.

We plan to use the standard Hermes plugin installer and submit Galère to the [Nous Research plugin catalog](https://github.com/NousResearch/hermes-agent/tree/main/plugin-catalog).

## Why Galère?

In French, a *galère* is a ship powered by oars. It’s also what you call a hassle, like having to repeat an entire setup because of one typo. Russian-speaking developers jokingly call a contract software shop a *галера*.

*Laissez Galère gérer.* Let Galère handle it.
