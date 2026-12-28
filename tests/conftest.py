"""Keep pytest homes and child-process scratch private to one run beside this checkout."""

import errno
import fcntl
import os
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path

import pytest

from galere import workspace

CHECKOUT = Path(__file__).resolve().parents[1]
WORK = ".galere-pytest-work"


@contextmanager
def locked(directory):
    fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def clean(directory):
    # The work directory doubles as the ownership marker. Keep it until last,
    # even if interrupted during cleanup. Never recurse into sibling files.
    # Use the same directory-only permission repair as card cleanup.
    workspace._remove(directory / WORK)
    try:
        directory.rmdir()
    except OSError as exc:
        # A diagnostic beside the marker belongs to the caller.
        if exc.errno not in (errno.ENOTEMPTY, errno.EEXIST):
            raise


@contextmanager
def scratch(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = root.lstat()
    if root.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise pytest.UsageError("Expected a private Galère test directory")
    for previous in root.glob("run-*"):
        if previous.is_symlink() or not (previous / WORK).is_dir() or (previous / WORK).is_symlink():
            continue
        try:
            with locked(previous):
                clean(previous)
        except (BlockingIOError, FileNotFoundError):
            # Another pytest still owns it or finished while we were scanning.
            continue

    directory = Path(tempfile.mkdtemp(prefix="run-", dir=root))
    with locked(directory):
        work = directory / WORK
        work.mkdir(mode=0o700)
        try:
            yield work
        finally:
            clean(directory)


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    # Choose the base before pytest constructs its tmp_path factory. Never
    # hand pytest a caller's entire directory to erase, even with --basetemp.
    # Stay inside the Worker directory but outside Git discovery. Otherwise
    # Codex trusts the enclosing checkout and rewrites the fixture profile.
    base = Path(config.option.basetemp).resolve() if config.option.basetemp else CHECKOUT.parent
    stack = ExitStack()
    config.add_cleanup(stack.close)
    work = stack.enter_context(scratch(base / ".galere-tests"))
    patch = stack.enter_context(pytest.MonkeyPatch.context())
    patch.setattr(config.option, "basetemp", str(work / "fixtures"))
    patch.setattr(tempfile, "tempdir", str(work))
    for name in ("TMPDIR", "TMP", "TEMP"):
        patch.setenv(name, str(work))
