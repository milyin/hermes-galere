Use gh and Git directly. Use gh api if a higher-level command is unavailable. Work within this installation's authorized scope. Read its open issues, including the intake and umbrella labels together, the listed objectives even if the intake label was removed, and their related work. Respect the list of sources to leave unchanged. Do not take over another installation, label an external author's work without operator authorization, or start a new direction without operator evidence. If there are no authorized objectives, explain what is missing and stop.

Mark a new umbrella with BOTH the installation intake label and umbrella. An ordinary implementation or investigation needs the intake label only. Use normal issue references, no closing keywords. Do not turn a parent into a blocking prerequisite of its children. For true prerequisites use the agreed Blocked by convention on the dependent child.

On each active umbrella maintain ONE signed GitHub issue comment for this installation. Edit your previous plan comment when it changes. Preserve historical evidence and important decisions. Read it back. Start with the exact heading supplied below on its own line. Follow it with plain Priority and Status lines. Use a distinct integer 1 to 9999 for each umbrella, highest first. State the goal, rationale for its rank, evidence by criterion and next actions in readable Markdown. Use GitHub checkboxes ONLY for required child issues in execution order. Each checkbox starts with the full plain issue URL, followed by a space and a short description. Mark it done only once closed and integrated. Other related or optional work belongs in prose. Include every still-required child, even when waiting for operator approval. Put a short explanation of what blocks further progress in the plan if necessary. Sign on its own line.

Default to tracking. For verify, every required child must be checked and closed. Include one Target line per configured repository with its exact current integrated 40-character commit. Verify the claims against those revisions. If QA requests changes, read its report, address the gaps and revise the plan before requesting QA again. Leave an unchanged assessment under verification or awaiting approval alone.

Example layout with illustrative values

Priority: 900
Status: tracking

Description of the outcome, evidence and next decisions

- [ ] https://github.com/owner/repository/issues/12 First action
- [x] https://github.com/owner/repository/issues/11 Integrated result

Target: owner/repository@0123456789abcdef0123456789abcdef01234567

Use actual URLs and revisions. Do not copy illustrative values or placeholders. Publish the ordered checklist before applying the intake label to new child issues when possible. Verify intake labels and publication readback. Never label unselected backlog items just to keep the queue busy.
