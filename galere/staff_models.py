"""Profile-scoped Staff model settings for the WebApp. Never return Hermes config objects."""

from __future__ import annotations

import re

from . import host, profiles
from .config import MODEL_ID
from .logs import redact


def identifier(value):
    if (
        isinstance(value, str)
        and re.fullmatch(MODEL_ID, value)
        and "://" not in value
        and redact(value) == value
    ):
        return value
    return ""


def selection(config):
    model = config.get("model", {})
    if isinstance(model, str):
        model = {"default": model}
    return {
        "provider": identifier(model.get("provider")),
        "model": identifier(model.get("default")),
        "effort": identifier(config.get("agent", {}).get("reasoning_effort")),
    }


def _config(directory):
    from hermes_cli.config_store import ConfigStore

    store = ConfigStore.for_home(directory)
    raw = store.read("raw", on_error="raise", backup=False)
    merged = store.read(on_error="raise", backup=False)
    # Never publish an expanded environment variable as a suggested ID. Use
    # only literal declarations for custom endpoints, omitting all credentials.
    model = raw.get("model", {})
    fields = model if isinstance(model, dict) else {"default": model}
    for key in ("default", "model", "name", "provider"):
        if "${" in str(fields.get(key, "")):
            return raw
    if "${" in str(raw.get("provider", "")) or "${" in str(raw.get("agent", {}).get("reasoning_effort", "")):
        return raw
    return {
        **merged,
        "providers": raw.get("providers", {}),
        "custom_providers": raw.get("custom_providers", []),
    }


def _catalog():
    """Suggestions only. The interactive picker can also sign in and probe remote endpoints."""
    from hermes_cli.models import static_catalog
    from hermes_cli.models_catalog_static import listed_canonical_providers

    return {
        entry.slug: [name for name in static_catalog(entry.slug) if identifier(name)]
        for entry in listed_canonical_providers()
        if identifier(entry.slug)
    }


def _custom(config):
    from hermes_cli.config import get_compatible_custom_providers
    from hermes_cli.providers import custom_provider_slug

    result = {}
    for entry in get_compatible_custom_providers(config):
        slug = custom_provider_slug(entry.get("name"), entry.get("provider_key"))
        if identifier(slug):
            names = [entry.get("model"), *entry.get("models", {})]
            result[slug] = list(dict.fromkeys(name for name in names if identifier(name)))
    return result


def read_selection(directory, *, custom=False):
    try:
        if directory.is_symlink() or (directory / "config.yaml").is_symlink():
            return None
        config = _config(directory)
        current = selection(config)
    except Exception:
        # A broken or inaccessible profile must not hide the rest of the team.
        return None
    if custom:
        try:
            current["custom"] = _custom(config)
        except Exception:
            current["custom"] = {}
    return current


def inspect(store, project):
    """Read only the two registered roles in the selected scope, outside overview polling."""
    root = host.home(store)
    with store.transaction(read=True) as tx:
        if project:
            tx.project(project)
        directories = {}
        for row in tx.all("SELECT * FROM profiles WHERE project=? AND managed=1", project):
            directory = root / "profiles" / row["name"]
            if profiles.is_managed(tx, directory, row):
                directories[row["name"]] = directory
    try:
        catalog = _catalog()
    except Exception:
        # Older Hermes builds can still use explicit IDs.
        catalog = {}
    return {
        "main": read_selection(root),
        "profiles": {name: read_selection(path, custom=True) for name, path in directories.items()},
        "catalog": catalog,
    }
