# Galère

**English** · [Français](README.fr.md) · [Русский](README.ru.md)

**An autonomous software development team for [Hermes Agent](https://github.com/NousResearch/hermes-agent).**

You set the goals for your project. Galère plans the work, assigns tasks, and follows each change through development and independent review. You decide what gets merged.

> We’re designing Galère. There’s no plugin to install yet.

## From issue to pull request

Imagine a user opens an issue on GitHub.

> If I mistype the model name during setup, let me correct it without losing my earlier answers.

1. The **Architect** weighs the request against the project’s goals and sets its priority.
2. The **Coordinator** creates a card linked to the issue, checks dependencies, and assigns the work.
3. The **Developer** reproduces the problem, fixes the installer, and opens a pull request with test results.
4. The **Reviewer** tests the exact revision in the pull request. They mistype the model name, correct it, and check that the earlier answers are still there. If the check fails, the same card goes back to the original developer.

If work stalls, the Coordinator investigates and tries to get it moving again. If only you can make the next decision, the Coordinator explains what’s blocked and asks a specific question.

## How Galère fits into Hermes

Galère builds on the process in [Hermes Kanban Workflow](https://github.com/milyin/hermes-kanban-workflow). It will manage its own cards without depending on Hermes Kanban. Cards track assignments, dependencies, and progress. Requirements, technical discussions, and review findings stay in the linked issues, pull requests, and project documents.

We plan to use the standard Hermes plugin installer, provide a page in the Hermes Webapp, and submit Galère to the [Nous Research plugin catalog](https://github.com/NousResearch/hermes-agent/tree/main/plugin-catalog).

## Why Galère?

In French, a *galère* is a ship powered by oars. It’s also what you call a hassle, like having to repeat an entire setup because of one typo. Russian-speaking developers jokingly call a contract software shop a *галера*.

*Laissez Galère gérer.* Let Galère handle it.
