# Which GitHub intake decisions need a model?

Findings for [#224](https://github.com/milyin/hermes-galere/issues/224), the first investigation under [#223](https://github.com/milyin/hermes-galere/issues/223). This describes a proposed change to Galère. The current intake job still starts a Staff turn.

**Make routine intake mechanical.** Use verified GitHub events and explicit facts from agents to update cards. Ask the GitHub Manager about a specific inconsistency or ambiguous instruction once, then wait for new evidence. Keep the optional classifier off until we know how many such cases remain. A prediction must never grant consent.

## What happens today

The [runtime](https://github.com/milyin/hermes-galere/blob/33abaefd02bbb8c186ba8c5e98c878b761be08fe/galere/runtime.py#L556-L563) calls [`Manager.reconcile()`](https://github.com/milyin/hermes-galere/blob/33abaefd02bbb8c186ba8c5e98c878b761be08fe/galere/manager.py#L126-L137) before scheduled GitHub Manager turns. It already refreshes prerequisites, conflicts, reports and plans. After a successful scan the runtime starts a model turn even if there is nothing to decide. The [role instructions](https://github.com/milyin/hermes-galere/blob/33abaefd02bbb8c186ba8c5e98c878b761be08fe/galere/templates/workflow.yaml#L410-L439) still assign discovery, dependency interpretation, feedback, approval and closure to that turn.

On one installation, two projects scheduled intake every ten minutes for 24 hours starting 28 December 2026 at 00:10 UTC. Of 288 opportunities, 45 were skipped for CPU load, two were missed and two overlapped a running job.

| What the model requested | Finished runs | Cumulative hours | Recorded input + output tokens |
| --- | ---: | ---: | ---: |
| No card or Forum write | 131 | 6.20 | 67,488,533 |
| Forum writes only | 16 | 0.85 | 11,341,599 |
| At least one card action | 92 | 5.21 | 75,173,801 |
| **Total** | **239** | **12.26** | **154,003,933** |

The median run lasted 174 seconds. The 131 runs without a write request also had no matching Manager create, accept, route, retry, edit, dependency or close event. Reconciliation can still refresh evidence. A requested write can fail. Durations overlap across projects and token counts include repeated context with no cache breakdown. These observations cannot establish billing savings.

Latency matters too. Just after this window, Galère recorded [a PR landing](https://github.com/milyin/prebindgen/pull/1229) at 00:33 UTC. The scheduler skipped the 00:40 scan because of CPU load. The Manager verified closure at 00:53 and [the dependent task](https://github.com/milyin/prebindgen/issues/1230) started 37 seconds later. A landing can trigger a small verification step directly.

## Which evidence was sufficient?

**PR approvals.** There were 68 acceptance events for 57 distinct cards. I checked the latest retained proof once per card. Three were issue-level objective decisions. All 54 implementation cards had the operator’s latest formal GitHub approval on the exact PR head, a task link, a signed Developer publication, a matching delivery head and an independent Reviewer acceptance for that revision. No later visible operator review, inline note or conversation comment intervened before acceptance.

Of those approvals, 28 had accompanying text. A formal approval can still conflict with a condition or a withdrawal. The sample includes delegated reviews and no operator-authored PRs. It establishes how often structured evidence was available. It cannot establish that every decision was safe to automate.

**Dependencies.** Of 59 newly admitted issues, 44 came from the configured App and 15 from the operator. I compared the saved dependencies with lines in issue bodies and comments available at card creation. I omitted one later-edited item whose original text was unavailable.

| Fact | Explicit markers matched | Recorded |
| --- | ---: | ---: |
| Prerequisite issue | 37 | 45 |
| Requires the merged result | 2 | 21 |
| Both sets matched for the whole card | 44 | 59 |

The scan looked for `Blocked by` followed by a full issue URL and for `Wait for merge` on that line or a separate line naming the issue. It found no extra dependencies. The text contained 132 other issue references, counted once per source. None of the 59 issues had [native GitHub dependencies](https://docs.github.com/en/rest/issues/issue-dependencies#list-dependencies-an-issue-is-blocked-by) at inspection. Some prerequisites were already integrated and described in prose. Later changes can also explain differences from the stored graph.

## What agents should make explicit

Keep the human explanation. Require agent-authored issues to say whether there are prerequisites and when each one releases the work. For example, an issue might contain this section.

```markdown
## Prerequisites
- Blocked by https://github.com/owner/repo/issues/12 — can start after review
- Blocked by https://github.com/owner/repo/issues/15 — wait for merge
```

A PR should link the exact task. Reuse the Worker’s delivery links, actual GitHub heads and targets, signed review evidence and existing plan checklist. Keep ordinary human issues and prerequisites without local cards valid. A reference to a parent objective alone must never block a child.

| Situation | Proposed behavior |
| --- | --- |
| New or reopened eligible issue | Apply existing label, author authorization, plan order and generation checks. Keep tracking active cards after label changes. |
| Known wait or verified landing | Preserve all prerequisites and holds. Recheck the target branch. Release a cleared blocker once. Leave integration to the merge queue. |
| Current native approval | Verify the operator, latest [review state and commit](https://docs.github.com/en/rest/pulls/reviews#list-reviews-for-a-pull-request), independent review and any superseding instructions on every delivery. Revalidate before landing. |
| Operator’s own PR, proposal or objective | Offer a copyable, unambiguous decision tied to the exact revision or proposal. Preserve [completed closure after successful objective review](https://github.com/milyin/hermes-galere/blob/33abaefd02bbb8c186ba8c5e98c878b761be08fe/galere/roadmap.py#L332-L370). |
| Incomplete or conflicting evidence | Keep the action pending. Retry transient API failures. Ask the Manager once per changed case, preserving direct Forum requests and operator decisions. |

An important boundary is [self-approval](https://github.com/milyin/hermes-galere/blob/33abaefd02bbb8c186ba8c5e98c878b761be08fe/galere/manager.py#L535-L571). Galère checks the comment’s author, freshness, nonempty body and separate review. The [issue decision path](https://github.com/milyin/hermes-galere/blob/33abaefd02bbb8c186ba8c5e98c878b761be08fe/galere/manager.py#L651-L705) also relies on the caller to understand intent. Supplying the latest comment to `confirm` merely because its author is the operator would drop that safeguard.

## Can a small local model recognize approval?

I tested 199 hand-labelled comments about a fictional operator-authored PR. There were 60 unconditional approvals, 60 holds or conditions and 79 unclear or out-of-scope comments. A false approval means accepting any of the latter 139. A missed approval means failing to recognize one of the first 60.

| Ollama tag | Three-way false approvals | Missed | Median ms | Boolean false approvals | Missed | Median ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `qwen3.5:2b` | 1 | 14 | 174 | 9 | 8 | 107 |
| `ministral-3:3b` | 2 | 18 | 177 | 0 | 39 | 149 |
| `qwen3:4b-instruct-2507-q4_K_M` | 10 | 2 | 113 | 7 | 5 | 89 |
| `qwen3.5:4b` | 16 | 0 | 256 | 7 | 1 | 208 |
| `gemma4:e2b` | 20 | 3 | 200 | 7 | 11 | 116 |
| `granite4:3b` | 24 | 3 | 99 | 22 | 10 | 81 |
| `qwen3.5:0.8b` | 29 | 9 | 90 | 25 | 6 | 121 |
| `qwen2.5-coder:7b` | 32 | 0 | 128 | 19 | 5 | 126 |
| `gemma3:1b` | 43 | 13 | 173 | 77 | 7 | 147 |

For advisory triage, **Qwen3.5 2B** with `approve`, `hold` and `unclear` produced the fewest false approvals among the three-way tests. Its one error in that direction was “I approve the rollback of this PR.” It missed 9 of 20 genuine approvals on the follow-up set alone. A negative classification must never silently discard operator input.

**Qwen3.5 4B** gave the most correct boolean answers, 191 of 199. It accepted approval for the wrong commit and approval to close a different objective. Ministral 3B avoided false approvals on this sample but recognized only 21 of 60 real approvals.

If enough exceptions remain, evaluate a separately configurable, tool-free classifier on new evidence only. Allow it to prioritize attention. Preserve uncertainty on unavailable, oversized or ambiguous input. Compare proposed decisions against real Manager decisions with writes disabled before trusting any automatic action.

### How to check the comparison

- Join [comments](comments.csv), [three-way predictions](triage.csv) and [boolean predictions](binary.csv) by `id`. Only `approve` maps to true. The first 135 examples and 64 follow-ups include English, Russian, French, quotations, typos, changed minds and wrong targets. These deliberately difficult examples do not estimate live error rates.
- Use the exact [three-way](triage.txt) or [boolean](binary.txt) system message. Expand literal `\n` in the comment and send one JSON object with a `comment` string as the user message to Ollama’s [structured chat API](https://docs.ollama.com/capabilities/structured-outputs). Require exactly the named property with its stated type or enum. Use a one-property object with no additional fields. The wording and schema both differ between formats.
- The host used Ollama 0.40.25, an RTX 2060 with 6 GiB VRAM and an i7-7700K. See [model digests and timings](models.csv). Use temperature 0, seed 42, context 2,048, output limit 40, repeat penalty 1, presence penalty 0, thinking and streaming off. Each request has a fresh conversation.
- Shuffle each set separately with Python’s `random.Random(208).shuffle`. Timings cover sequential warm calls under varying host load. A separate first request loaded each model. Some cold starts took seconds and the initial 2B request took almost six minutes. All 3,582 scored answers matched their schemas. Repeating the 2B three-way, 4B boolean and Ministral boolean tests with shuffle seed 79 reproduced all 597 decisions, including mistakes. An initial 0.8B load timed out and a temporary server stopped during a repeat. Only complete passes are counted.
