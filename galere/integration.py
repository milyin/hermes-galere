"""Supervisor for the built-in merge check. Never invokes a Worker harness."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote

from . import cards, ci, host, issue_dependencies, logs, queues
from .config import selected_app
from .github import GitHubResponseError, InvalidAgreement, Unavailable, cli_environment, reference
from .merge_git import Candidate, MergeConflict, MissingGenerators, Rework
from .store import Error, encode


class PendingCI(Error):
    """Wait for GitHub without charging an integration retry."""


class Paused(Error):
    """Stop before publishing. Release all destinations without charging a retry."""


@dataclass
class Delivery:
    url: str
    repo: str
    branch: str
    number: int
    head: str
    base: str
    candidate: str
    generators: list[str]
    git: Candidate


class Integration:
    def __init__(self, manager, run, check, log):
        self.manager, self.run, self.check, self.log = manager, run, check, log
        self.store = manager.store
        self.gh = manager.gh
        self.metrics = {"landings": []}

    def progress(self, message, **data):
        self.check()
        self.log.write("progress", message)
        self.metrics.update(activity=message, **data)
        with self.store.transaction("supervisor") as tx:
            tx.execute(
                "UPDATE runs SET metrics=? WHERE id=? AND handled=0", encode(self.metrics), self.run["id"]
            )

    def guard(self):
        """Re-read live controls and the reservation immediately before each external write."""
        self.check()
        run = self.run
        with self.store.transaction(read=True) as tx:
            current = tx.run(run["id"])
            project = tx.project(run["project"])
            row = cards.board(tx, run["project"]).get(run["card"])
            if (
                not row
                or current["handled"]
                or current["cancel"]
                or row["run"] != run["id"]
                or row["generation"] != run["generation"]
                or row["phase"] != "delivery"
                or cards.current(row).get("operation") != "merge"
                or row["acceptance"] != run["context"]["evidence"]
                or row["links"] != run["context"]["links"]
            ):
                raise Paused("The reservation or card changed.")
            if (
                project["paused"]
                or tx.option("cron", {}).get("enabled") is False
                or host.paused(self.store)
                or row["hold"]
                or row["waiting"]
                or any(queues.paused(tx, k) for k in run["context"]["destinations"])
            ):
                raise Paused("Paused or waiting for prerequisites.")
            if project["revision"] != run["config"]["version"]:
                raise Paused("Project settings changed. Recheck under the new revision.")
            return row

    def live(self, *, promote=False):
        row = self.guard()
        if row["issue_dependencies"]:
            issue_dependencies.refresh(self.manager, row["id"])
            row = self.guard()
        if not row["source"] or not row["acceptance"].get("pulls"):
            raise InvalidAgreement("Expected an approved pull request delivery.")
        if promote and "conflict_review" in row["acceptance"]:
            pulls = self.manager.preflight(row, retained_drafts=True)
            for url in pulls:
                pull = pulls[url]
                if pull.get("draft") and not pull["merged"]:
                    self.guard()
                    self.gh.set_draft(url, pull, draft=False)
                    pulls = self.manager.preflight(self.guard(), retained_drafts=True)
            if any(p.get("draft") for p in pulls.values()):
                raise InvalidAgreement("A delivery returned to draft during verification.")
            return pulls
        return self.manager.preflight(row)

    def check_ci(self, pulls):
        # Re-read all outstanding heads before each publication, including after
        # a stacked PR changes target. The override only applies to known failures.
        current = {url: p for url, p in pulls.items() if not p["merged"]}
        denied = set()
        results = ci.inspect(
            self.gh,
            self.manager.cfg,
            current,
            marked=self.run["context"].get("dormant_suites", ()),
            denied=denied,
        )
        self.metrics["ci"] = results
        for url in current:
            if url in denied:
                repo = reference(self.manager.cfg, url, "pull")[0]
                app = selected_app(self.manager.cfg, repo, "MergeQueue")["slug"]
                raise PendingCI(
                    f"GitHub denied CI reads for {url} using {app}. Check GitHub access → Verify access."
                )
        ignore = self.run["context"].get("ignore_failed_ci") is True
        for result in results:
            if result["state"] == "Unknown" or any(p["state"] == "unavailable" for p in result["problems"]):
                raise Unavailable(
                    f"Cannot verify CI for {result['url']}. Check for incomplete results "
                    "or missing Checks and Commit statuses read access."
                )
        for result in results:
            if result["state"] == "Failed" and not ignore:
                failed = next(p for p in result["problems"] if p["state"] in ci.FAILURES)
                url = result["url"]
                fresh = self.live()
                if fresh[url]["merged"]:
                    raise Unavailable("The PR landed during CI verification.")
                landed = [link for link, pull in fresh.items() if pull["merged"]]
                resource = reference(self.manager.cfg, url, "pull")[0]
                self.metrics["rework"] = dict(
                    url=url,
                    head=result["head"],
                    repository=resource["name"],
                    branch=resource["branch"],
                    base=self.gh.target(resource),
                    landed=landed,
                    ci=dict(failed, name=logs.redact(failed["name"], self.gh.grants.values())),
                )
                guidance = (
                    " Resubmit only outstanding PRs. Already merged " + ", ".join(landed) if landed else ""
                )
                raise Rework(
                    f"{result['url']} at {result['head']} failed CI. "
                    f"{failed['name']} · {failed['state']} · {failed['url']}.{guidance}"
                )
        for result in results:
            if any(p["state"] in ci.PENDING for p in result["problems"]):
                raise PendingCI(f"Waiting for CI on {result['url']}. Recheck in 30 seconds.")

    def plan(self, pulls, prepare, access):
        config = self.manager.cfg
        open_pulls = {url: p for url, p in pulls.items() if not p["merged"]}
        if not open_pulls:
            return []
        by_repo = {}
        resources = {}
        for url, pull in open_pulls.items():
            repo, _, number = reference(config, url)
            resources[repo["name"]] = repo
            by_repo.setdefault(repo["name"], {})[url] = (pull, number)
        context = dict(self.run["context"], project=dict(config, resources=list(resources.values())))
        # An invocation directory is disposable. Never reuse any Worker's checkout,
        # Git configuration or untracked files for an approved publication.
        folder, env, checkouts = prepare(self.store, dict(self.run, card=None, context=context), access)
        plan = []
        for checkout in checkouts:
            name, branch = checkout["name"], checkout["branch"]
            git = Candidate(
                folder / checkout["directory"],
                dict(env, GH_CONFIG_DIR=env[checkout["config_variable"]]),
                resources[name].get("merge"),
                self.check,
                self.log,
                analyze=config.get("mergeability_analysis"),
            )
            original = base = git.rev("refs/remotes/origin/" + branch)
            pending = by_repo[name]
            for pull, number in pending.values():
                git.require_head(number, pull["head"]["sha"])
            while pending:
                # A non-target PR base has to be present in the destination
                # or in an earlier, independently approved delivery in this set.
                for url, (pull, number) in pending.items():
                    parent = pull["base"]
                    if parent["ref"] == branch or (parent.get("sha") and git.ancestor(parent["sha"], base)):
                        break
                else:
                    raise Error("The PR stack has an unlanded predecessor. Check prerequisites and PR bases.")
                del pending[url]
                head = pull["head"]["sha"]
                self.progress(
                    f"Preparing {name} #{number} on {branch}",
                    url=url,
                    base=base,
                    head=head,
                    destination=queues.destination(name, branch),
                )
                try:
                    candidate, groups = git.prepare(base, head, number, self.progress)
                except Rework as exc:
                    # Do not send an obsolete conflict to the Developer.
                    current = self.live()
                    if current[url]["merged"]:
                        raise Unavailable("The PR landed during preparation.") from exc
                    self.verify_base(git, branch, original)
                    landed = [link for link, pr in current.items() if pr["merged"]]
                    # The intermediate merge commits exist only in this disposable checkout.
                    preceding = [d.head for d in plan if d.repo == name]
                    self.metrics.update(base=original, preceding_heads=preceding)
                    self.metrics["rework"] = dict(
                        url=url,
                        head=head,
                        repository=name,
                        branch=branch,
                        base=original,
                        preceding_heads=preceding,
                        landed=landed,
                        **exc.details(self.gh.grants.values()),
                    )
                    guidance = "Reproduce against the destination, update the PR and request fresh review."
                    if landed:
                        guidance += " Resubmit only outstanding PRs. Already merged " + ", ".join(landed)
                    elif isinstance(exc, MergeConflict):
                        self.metrics["conflict"] = dict(url=url, base=original, preceding_heads=preceding)
                    raise Rework(
                        f"{url} at {head} against {name} {branch} {original}. {exc} {guidance}"
                    ) from exc
                plan.append(Delivery(url, name, branch, number, head, base, candidate, groups, git))
                base = candidate
        if {d.url for d in plan} != open_pulls.keys():
            raise Error("Missing checkouts for approved deliveries.")
        return plan

    @staticmethod
    def verify_base(git, branch, base):
        ref = "refs/heads/" + branch
        current = git.git("ls-remote", "--refs", "origin", ref).split()
        if not current or current[0].decode() != base:
            raise Unavailable("Destination advanced during verification. Rebuild on the latest revision.")

    def generated_target(self, d, pull, base):
        target = self.gh.api(d.repo, "branches/" + quote(d.branch, safe=""))
        if (
            target.get("protected") is not False
            or pull.get("mergeable_state") == "blocked"
            or (pull.get("mergeable_state") == "unstable" and not self.run["context"].get("ignore_failed_ci"))
        ):
            raise Error("Generated conflicts require an unprotected destination. Check branch rules.")
        if target["commit"]["sha"] != base:
            raise Unavailable("Destination changed before publishing regenerated files.")

    def event(self, kind, **details):
        with self.store.transaction("supervisor") as tx:
            tx.event(kind, self.run["project"], card=self.run["card"], run=self.run["id"], **details)

    def landing(self, receipt, commit):
        record = dict(receipt, commit=commit)
        self.event("merge.landed", **record)
        self.metrics["landings"].append(record)

    def reconcile(self, pulls):
        """Check a write whose supervisor stopped before confirming its tree."""
        if not any(p["merged"] for p in pulls.values()):
            return
        with self.store.transaction(read=True) as tx:
            events = tx.all(
                """SELECT e.kind, e.details FROM events e JOIN runs r ON r.id=e.run
                   WHERE e.card=? AND r.generation=? AND e.kind IN ('merge.publishing','merge.landed')
                   ORDER BY e.seq""",
                self.run["card"],
                self.run["generation"],
            )
        last = {e["details"]["url"]: e for e in events}
        for url, pull in pulls.items():
            previous = last.get(url)
            if not pull["merged"] or not previous or previous["kind"] == "merge.landed":
                continue
            receipt = previous["details"]
            commit = pull.get("merge_commit_sha")
            if not commit:
                raise Unavailable("Waiting for the merged revision on GitHub.")
            repo = reference(self.manager.cfg, url)[0]["name"]
            obj = self.gh.api(repo, "git/commits/" + commit)
            if obj["tree"]["sha"] != receipt["tree"] or [p["sha"] for p in obj["parents"]] != [
                receipt["base"],
                receipt["head"],
            ]:
                raise Error(
                    "The landed tree or parents differ from the checked integration. Inspect the destination."
                )
            self.landing(receipt, commit)

    def publish(self, delivery, base):
        d = delivery
        self.progress(
            f"Publishing {d.repo} #{d.number} to {d.branch}",
            url=d.url,
            base=base,
            head=d.head,
            destination=queues.destination(d.repo, d.branch),
        )
        pulls = self.live()
        pull = pulls[d.url]
        if pull["merged"]:
            raise Unavailable("A delivery landed during preparation. Reconcile all destinations.")
        self.verify_base(d.git, d.branch, base)
        if pull["base"]["ref"] != d.branch:
            previous = pull["base"].get("sha")
            if not previous or not d.git.ancestor(previous, base):
                raise InvalidAgreement("The stacked PR base changed before publication.")
            self.guard()
            self.gh.api(d.repo, f"pulls/{d.number}", "PATCH", {"base": d.branch})
            pulls = self.live()
            pull = pulls[d.url]
            if pull["base"]["ref"] != d.branch or pull["merged"]:
                raise InvalidAgreement("The PR could not be retargeted to the approved branch.")
            self.verify_base(d.git, d.branch, base)

        self.check_ci(pulls)
        # A peer can move during the paginated CI reads.
        fresh = self.live()
        if any(
            fresh[url]["merged"] != p["merged"] or fresh[url]["base"]["ref"] != p["base"]["ref"]
            for url, p in pulls.items()
        ):
            raise Unavailable("Delivery changed during CI verification.")
        pull = fresh[d.url]
        receipt = dict(
            destination=queues.destination(d.repo, d.branch),
            url=d.url,
            base=base,
            head=d.head,
            tree=d.git.rev(d.candidate + "^{tree}"),
            generators=d.generators,
        )
        if d.generators:
            # GitHub's merge API cannot express a tree with rebuilt files.
            # Only publish a verified fast-forward on an unprotected target.
            # Both parents are pinned and no approved PR head is rewritten.
            self.generated_target(d, pull, base)
            ref = "refs/heads/" + d.branch
            commit = d.candidate
            if base != d.base:
                commit = (
                    d.git.git(
                        "commit-tree",
                        receipt["tree"],
                        "-p",
                        base,
                        "-p",
                        d.head,
                        "-m",
                        f"Merge pull request #{d.number} via Galère",
                    )
                    .decode()
                    .strip()
                )
            if d.git.rev(commit + "^1") != base or d.git.rev(commit + "^2") != d.head:
                raise Error("Refusing to publish a candidate with different parents.")
            self.guard()
            self.event("merge.publishing", **receipt)
            try:
                d.git.git("push", "--force-with-lease=" + ref + ":" + base, "origin", commit + ":" + ref)
            except Error:
                self.verify_base(d.git, d.branch, base)
                raise
            landed = commit
        else:
            self.guard()
            self.event("merge.publishing", **receipt)
            result = self.gh.api(
                d.repo, f"pulls/{d.number}/merge", "PUT", {"sha": d.head, "merge_method": "merge"}
            )
            if not result.get("merged") or not result.get("sha"):
                raise Unavailable("GitHub has not confirmed the merge. Recheck the PR.")
            landed = result["sha"]
        d.git.git("fetch", "--no-tags", "origin", "refs/heads/" + d.branch)
        if not d.git.ancestor(landed, d.git.rev("FETCH_HEAD")):
            raise Unavailable("The forge has not yet exposed the landed revision.")
        if (
            d.git.rev(landed + "^{tree}") != receipt["tree"]
            or d.git.rev(landed + "^1") != base
            or d.git.rev(landed + "^2") != d.head
        ):
            raise Error("The landed tree differs from the checked integration. Inspect the destination.")
        verified = self.gh.pull(d.url)
        if not verified["merged"]:
            raise Unavailable("Waiting for GitHub to confirm the PR on its destination.")
        if verified["base"]["ref"] != d.branch or verified["head"]["sha"] != d.head:
            raise InvalidAgreement("The landed PR differs from the approved delivery.")
        self.landing(receipt, landed)
        return landed

    def deliver(self, prepare):
        self.progress("Checking approvals and previous landings")
        pulls = self.live(promote=True)
        self.reconcile(pulls)
        self.check_ci(pulls)
        with cli_environment(self.gh.grants, self.run["config"]["identity"]) as access:
            plan = self.plan(pulls, prepare, access)
            # Validate the entire set before the first publication. Each write
            # rechecks all approvals, the destination and operator controls.
            tips = {}
            for d in plan:
                if d.repo not in tips:
                    self.verify_base(d.git, d.branch, d.base)
                    tips[d.repo] = d.base
                if d.generators:
                    self.generated_target(d, pulls[d.url], tips[d.repo])
            for d in plan:
                tips[d.repo] = self.publish(d, tips[d.repo])
        self.progress("Verifying all approved deliveries")
        if not all(p["merged"] for p in self.live().values()):
            raise Unavailable("A delivery is pending on GitHub.")


def execute(manager, run, check, log, prepare):
    job = Integration(manager, run, check, log)
    try:
        job.deliver(prepare)
    except InvalidAgreement:
        raise
    except (Error, OSError) as exc:
        outcome = "blocked"
        if isinstance(exc, MissingGenerators):
            job.metrics["missing_generators"] = exc.names
        elif isinstance(exc, Rework):
            outcome = "decline"
        elif isinstance(exc, PendingCI):
            outcome = "ci_pending"
        elif isinstance(exc, Paused):
            outcome = "paused"
        elif (
            isinstance(exc, Unavailable)
            or isinstance(exc, GitHubResponseError)
            and (exc.status in {408, 409, 429} or exc.status >= 500)
        ):
            outcome = "retry"
        message = str(exc) if isinstance(exc, Error) else "Cannot prepare the integration directory."
        message = message.encode(errors="replace").decode()
        detail = logs.redact(message, manager.gh.grants.values())[:2000]
        if preceding := job.metrics.get("preceding_heads"):
            # Keep all pinned inputs even if the diagnostic itself was truncated.
            detail += (
                "\nStart at the target above. Before testing the returned PR, merge these PR heads in order.\n"
                + "\n".join(preceding)
            )
        log.write("error", detail)
        return dict(job.metrics, merge_result=outcome, detail=detail)
    return dict(job.metrics, merge_result="ready")
