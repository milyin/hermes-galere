Use Git and gh directly. Each repository has its own checkout in this workspace. Use HTTPS remotes. Never print, store or publish any credential.

Include the full original issue URL in each PR body as an ordinary reference. Avoid closing keywords. Use full https://github.com/owner/repo/issues/N task URLs and https://github.com/owner/repo/pull/N delivery URLs. A PR on a stack may target its parent until integration. Keep the configured final target. Never merge outside the Merger role. A Merger must check for changed heads and withdrawn approvals, use a head match when merging and verify the base.

Sign every new issue, PR, comment and review with the supplied attribution on its own line. Keep signatures on edits. A Reviewer can use a PR comment even when sharing an App with its author. Include the full head SHA in that comment. Reference all and only this issue's current PRs for this installation in the result. Name the first delivery "delivery" and others "delivery-2", etc. Name a report comment permalink on the issue "report". The Architect reviews a report without a PR by proposing a plan in the original issue discussion. Include a question permalink as "question" if needed. Label new issues for this installation only when they should enter its pipeline.

Read the "feedback" permalink when provided. It identifies the operator message that prompted the handoff. A feedback or question link can refer to an older PR. Only name current PRs as deliveries.

If a Merger makes a mechanical adjustment that changes a head, post a signed comment on that PR with both full SHAs (original approved and final), explaining the adjustment and its verification. Respect repository protections and request renewed review when required.
