"""Build and check candidate trees in disposable Git repositories."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from . import logs, mergeability
from .steps import NAME
from .store import Error


class Rework(Error):
    """The approved change needs a new revision."""

    def __init__(self, message, **facts):
        super().__init__(message)
        self.facts = facts

    def details(self, secrets):
        # Paths and tool output are untrusted bytes. Never pass the diagnostic as instructions.
        return {
            key: logs.redact(value.encode(errors="replace").decode(), secrets)
            if isinstance(value, str)
            else value
            for key, value in self.facts.items()
        }


class MergeConflict(Rework):
    """Git needs a manual resolution before the candidate can be tested."""


class MissingGenerators(Error):
    """Keep the exact destination attributes for resumption after a settings change."""

    def __init__(self, names):
        self.names = names
        super().__init__(
            f"No configured generator for {', '.join(names)} in project.yaml. "
            "The scheduler alerts the Technician in Forum and retries once the commands are saved."
        )


def _paths(data):
    return [os.fsdecode(p) for p in data.split(b"\0") if p]


def _files(names):
    return b"".join(os.fsencode(n) + b"\0" for n in names)


class Candidate:
    """Only Git transport gets the temporary installation login."""

    def __init__(self, path, env, policy=None, check=lambda: None, log=None, *, analyze=False):
        self.path = Path(path)
        self.env = env
        self.policy = policy or {}
        self.check = check
        self.log = log
        self.analyze = analyze

    def git(self, *args, data=None, allow=(), extra=None):
        self.check()
        try:
            proc = subprocess.run(
                ["git", "-c", "core.hooksPath=/dev/null", "--literal-pathspecs", *args],
                cwd=self.path,
                env={**self.env, **(extra or {})},
                input=data or b"",
                capture_output=True,
                timeout=180,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Error("Could not run Git during integration.") from exc
        if proc.returncode and proc.returncode not in allow:
            if self.log:
                self.log.write("error", proc.stderr.decode(errors="replace")[-2000:])
            raise Error("Git " + args[0] + " failed. Check the queue log and repository access.")
        return proc.stdout

    def rev(self, ref):
        return self.git("rev-parse", "--verify", ref).decode().strip()

    def ancestor(self, before, after):
        return self.git("merge-base", before, after, allow=(1,)).strip() == before.encode()

    def require_head(self, number, head):
        if not re.fullmatch("[a-f0-9]{40}", head):
            raise Error("Expected a complete approved commit ID.")
        # Fork PRs and deleted remote-tracking branches may require the forge ref.
        if not self.git("rev-parse", "--verify", "--quiet", head + "^{commit}", allow=(1,)):
            self.git("fetch", "--no-tags", "origin", f"refs/pull/{number}/head")
            if self.rev("FETCH_HEAD") != head:
                raise Error("The pull request ref no longer matches the approved revision.")

    def _attributes(self, paths, index):
        raw = self.git(
            "check-attr",
            "--cached",
            "-z",
            "--stdin",
            "linguist-generated",
            "galere-generator",
            data=_files(paths),
            extra={"GIT_INDEX_FILE": str(index)},
        )
        fields = raw.split(b"\0")[:-1]
        attrs = {}
        for i in range(0, len(fields), 6):
            if fields[i + 2] in {b"set", b"true"}:
                attrs[os.fsdecode(fields[i])] = os.fsdecode(fields[i + 5])
        return attrs

    def _command(self, label, command, folder):
        # The project document supplies the command arguments. Nothing from a
        # branch name, filename or attribute is interpolated into a command.
        env = {
            k: self.env[k]
            for k in ("PATH", "LANG", "LC_ALL", "TZ", "SSL_CERT_FILE", "SSL_CERT_DIR")
            if k in self.env
        }
        env.update(
            HOME=str(folder.parent),
            TMPDIR=str(folder.parent),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CEILING_DIRECTORIES=str(folder.parent),
        )
        if self.log:
            self.log.write("progress", label + " · " + command[0])
        with tempfile.TemporaryFile(dir=folder.parent) as output:
            try:
                proc = subprocess.Popen(
                    command,
                    cwd=folder,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            except OSError as exc:
                raise Error(f"{label} could not start. Check the configured command.") from exc
            try:
                while proc.poll() is None:
                    self.check()
                    time.sleep(0.2)
            finally:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
            output.seek(max(0, output.tell() - 12000))
            tail = output.read().decode(errors="replace").strip()
            if self.log:
                self.log.write("progress", tail)
            if proc.returncode in (126, 127) or proc.returncode < 0:
                raise Error(f"{label} could not finish. Check the environment and queue log.")
            if proc.returncode:
                raise Rework(
                    f"{label} failed (exit {proc.returncode}). Output from the check\n{tail[-800:]}",
                    check=label,
                    exit_code=proc.returncode,
                    output=tail[-800:],
                )

    def _changed(self, folder):
        return _paths(self.git("diff", "--name-only", "-z", extra={"GIT_WORK_TREE": str(folder)}))

    def _generate(self, folder, index, attrs):
        conflicts = list(attrs)
        groups = sorted(set(attrs.values()))
        commands = self.policy.get("generators", {})
        if any(group in {"set", "unset", "unspecified"} or not NAME.fullmatch(group) for group in groups):
            raise Error("Generated conflicts need a named galere-generator on the destination branch.")
        if missing := sorted(set(groups) - commands.keys()):
            raise MissingGenerators(missing)
        for path in conflicts:
            file = folder / path
            if file.is_symlink() or not file.is_file():
                raise Rework(
                    "Resolve the generated file type or deletion at " + path,
                    generator_error="type_or_deletion",
                    file=path[:1200],
                )
            file.unlink()
        for group in groups:
            self._command("Generator " + group, commands[group], folder)
        changed = self._changed(folder)
        # A generator can split outputs or drop obsolete bindings. Only
        # destination-declared paths in the selected groups may enter Git.
        new = _paths(
            self.git("ls-files", "--others", "--exclude-standard", "-z", extra={"GIT_WORK_TREE": str(folder)})
        )
        declared = self._attributes(changed + new, index) if changed or new else {}
        changed.extend(path for path in new if declared.get(path) in groups)
        for path in sorted(set(conflicts + changed)):
            file = folder / path
            if declared.get(path, attrs.get(path)) not in groups:
                raise Rework(
                    "Generator changed an undeclared file at " + path,
                    generator_error="undeclared",
                    file=path[:1200],
                )
            if file.is_symlink() or file.resolve() != file:
                raise Rework(
                    "Generator produced a symbolic link at " + path,
                    generator_error="symlink",
                    file=path[:1200],
                )
            if not file.is_file() and (path in conflicts or file.exists()):
                raise Rework("Generator did not rebuild " + path, generator_error="missing", file=path[:1200])
        if changed:
            self.git(
                "add",
                "--pathspec-from-file=-",
                "--pathspec-file-nul",
                data=_files(changed),
                extra={"GIT_WORK_TREE": str(folder)},
            )
        return groups

    def inspect(self, base, head):
        """Stage a trial merge and classify conflicts without running project commands."""
        self.git("checkout", "--quiet", "--detach", base)
        if self.ancestor(head, base):
            raise Error("The approved head is already reachable. Reconcile the PR before retrying.")
        # Resolve attributes against the original destination index. The PR
        # being merged cannot declare a conflicting source file generated.
        index = self.path / ".git" / "destination-index"
        if not index.exists():
            self.git("read-tree", base, extra={"GIT_INDEX_FILE": str(index)})
        self.git("merge", "--no-commit", "--no-ff", "--no-stat", head, allow=(1,))
        if self.rev("MERGE_HEAD") != head:
            raise Error("Git did not prepare the approved revision.")
        conflicts = _paths(self.git("diff", "--name-only", "--diff-filter=U", "-z"))
        attrs = {}
        if conflicts:
            # Refuse delete/modify, rename and non-regular conflicts.
            stages = self.git("ls-files", "-u", "-z").split(b"\0")[:-1]
            if len(stages) != 3 * len(conflicts) or any(not s.startswith(b"100644 ") for s in stages):
                paths = ", ".join(conflicts)[:1200]
                raise MergeConflict("Resolve structural conflicts in " + paths, structural_conflicts=paths)
            attrs = self._attributes(conflicts, index)
            sources = [name for name in conflicts if name not in attrs]
            if sources:
                paths = ", ".join(sources)[:1200]
                conflict = MergeConflict("Source conflicts in " + paths, source_conflicts=paths)
                if self.analyze:
                    conflict.facts["analysis"] = mergeability.inspect(self, sources)
                raise conflict
        return index, attrs

    def prepare(self, base, head, number, progress):
        """Return a two-parent commit. No remote writes occur during preparation."""
        index, attrs = self.inspect(base, head)
        conflicts = list(attrs)
        if conflicts:
            # Temporary placeholders are removed from the exported tree.
            self.git("checkout", "--ours", "--", *conflicts)
            self.git("add", "--pathspec-from-file=-", "--pathspec-file-nul", data=_files(conflicts))
        groups = []
        checks = self.policy.get("checks", [])
        if conflicts or checks:
            with tempfile.TemporaryDirectory(dir=self.path.parent, prefix="candidate-") as root:
                folder = Path(root) / "tree"
                folder.mkdir()
                self.git("checkout-index", "--all", "--prefix=" + str(folder) + "/")
                if conflicts:
                    progress("Regenerating " + str(len(conflicts)) + " conflicted outputs")
                    groups = self._generate(folder, index, attrs)
                for i, command in enumerate(checks, 1):
                    label = f"Check {i} of {len(checks)}"
                    progress(label)
                    self._command(label, command, folder)
                    if changes := self._changed(folder):
                        paths = ", ".join(changes)[:1000]
                        raise Rework(
                            label + " changed tracked files: " + paths, check=label, changed_files=paths
                        )
        tree = self.rev(self.git("write-tree").decode().strip() + "^{tree}")
        sha = (
            self.git(
                "commit-tree", tree, "-p", base, "-p", head, "-m", f"Merge pull request #{number} via Galère"
            )
            .decode()
            .strip()
        )
        self.git("reset", "--hard", "--quiet", sha)
        return sha, groups
