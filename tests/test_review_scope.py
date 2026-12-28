"""Conservative checks for advances after independent umbrella review."""

import pytest

from galere import review_scope, roadmap
from galere.store import Error

from .fake import HEAD, Forge

REPO = "demo/project"
NEW = "2" * 40
PATHS = ["examples/c/", "docs/guide.md#L10-L20", "notes.txt"]
GUIDE = {
    "filename": "docs/guide.md",
    "status": "modified",
    "patch": "@@ -10 +10 @@\n-old\n+new\n@@ -19,2 +19,3 @@\n before\n+extra\n after",
    "additions": 2,
    "deletions": 1,
}


@pytest.mark.parametrize("path", ["/", ".", "../other", "src//", "src/*", "src/#L1-L5", "f#L3-L2", ""])
def test_invalid_scope(path):
    with pytest.raises(Error, match="Unrelated path"):
        review_scope.parse([REPO], {"body": f"Unrelated path: {REPO} {path}"})


@pytest.mark.parametrize(
    "change",
    [
        {"filename": "examples/cpp/api.cc", "status": "added"},
        {"filename": "notes.txt.bak", "status": "removed"},
        {"filename": "examples/c/api.c", "status": "renamed", "previous_filename": "shared/api.c"},
        {"filename": "examples/c/api.c", "status": "modified", "previous_filename": "shared/api.c"},
        {"filename": "notes.txt"},
        dict(GUIDE, status="removed"),
        dict(GUIDE, patch=None),
        dict(GUIDE, patch=GUIDE["patch"].replace("-19,2", "-20,2")),
        dict(GUIDE, patch=GUIDE["patch"].replace("-10 ", "-9 ")),
        dict(GUIDE, patch=GUIDE["patch"].removesuffix("\n after")),
        dict(GUIDE, additions=3),
        dict(GUIDE, patch="invalid"),
    ],
)
def test_uncertain_or_out_of_scope_change(change):
    assert not review_scope._unrelated_file(change, PATHS)


@pytest.mark.parametrize(
    "comparison",
    [
        {},
        {"status": "ahead"},
        {"status": "ahead", "files": []},
        {"status": "ahead", "files": [GUIDE] * 300},
        {"status": "diverged", "files": [GUIDE]},
        {"status": "behind", "files": [GUIDE]},
    ],
)
def test_require_complete_comparison_and_ancestry(comparison):
    gh = Forge([])
    gh.comparisons[REPO, HEAD, NEW] = comparison
    assert not review_scope.unrelated_advance(gh, REPO, HEAD, NEW, PATHS)


def test_every_changed_repository_needs_its_own_scope():
    from types import SimpleNamespace

    other = "demo/wiki"
    manager = SimpleNamespace(gh=Forge([]))
    targets = {REPO: HEAD, other: HEAD}
    heads = {REPO: NEW, other: NEW}
    plan = {"targets": targets, "unrelated": {REPO: PATHS}}
    for repo in heads:
        manager.gh.comparisons[repo, HEAD, NEW] = {"status": "ahead", "files": [GUIDE]}
    assert roadmap.obstacle(manager, plan, heads, scoped_review=True)
    assert review_scope.unrelated_advance(manager.gh, REPO, HEAD, NEW, PATHS)
