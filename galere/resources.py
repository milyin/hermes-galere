"""Compatibility for saved projects and turns from before typed project resources."""

LEGACY_FIELDS = {"repositories": "resources", "workspace_root": "project_scratch_directory"}


def project_fields(project):
    """Normalize legacy inputs without mutating callers or accepting two sources of truth."""
    if LEGACY_FIELDS.keys().isdisjoint(project):
        return project
    result = dict(project)
    for old, new in LEGACY_FIELDS.items():
        if old in result and new not in result:
            value = result.pop(old)
            if old == "repositories" and isinstance(value, list):
                value = [
                    {"type": "github_repository", **repo} if isinstance(repo, dict) else repo
                    for repo in value
                ]
            result[new] = value
    return result
