"""Profile-scoped Staff model settings for the WebApp. Never return Hermes config objects."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import host, profiles
from .config import MODEL_ID, STAFF, InvalidFields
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


def _resolve(config, model):
    from hermes_constants import resolve_reasoning_config

    return resolve_reasoning_config(config, model)


def _reasoning(config, model):
    resolved = _resolve(config, model) or {}
    return "none" if resolved.get("enabled") is False else identifier(resolved.get("effort"))


def selection(config):
    model = config.get("model", {})
    if isinstance(model, str):
        model = {"default": model}
    name = identifier(model.get("default"))
    return {
        "provider": identifier(model.get("provider")),
        "model": name,
        "effort": _reasoning(config, name),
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
    if "${" in str(raw.get("provider", "")) or any(
        "${" in str(raw.get("agent", {}).get(key, "")) for key in ("reasoning_effort", "reasoning_overrides")
    ):
        return raw
    return {
        **merged,
        "providers": raw.get("providers", {}),
        "custom_providers": raw.get("custom_providers", []),
    }


def effort_setting(config, model, effort):
    """Return the destination key, effective level and shape-preserving CLI literal."""
    agent = config.get("agent", {})
    overrides = agent.get("reasoning_overrides")
    key = "agent.reasoning_effort"
    stored = agent.get("reasoning_effort")
    if model and (
        effort == "persistent" or _resolve({"agent": {"reasoning_overrides": overrides}}, model) is not None
    ):
        # Keep unrelated models' levels intact. Dots in a model ID are literal.
        key = "agent.reasoning_overrides." + model.replace(".", r"\.")
        stored = overrides.get(model) if isinstance(overrides, dict) else None

    # Hermes refuses scalar writes over mappings and parses bare "none" as YAML null.
    if isinstance(stored, dict):
        literal = json.dumps({"enabled": False} if effort == "none" else {"enabled": True, "effort": effort})
    else:
        literal = "disabled" if effort == "none" else effort
    return key, _reasoning(config, model), literal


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


def _persistent(config, provider, model):
    """Use Hermes' local route check without fetching an account catalog."""
    from agent.reasoning_effort import route_supports_persistent_reasoning
    from hermes_cli.config import get_compatible_custom_providers
    from hermes_cli.models import normalize_provider
    from hermes_cli.providers import custom_provider_aliases
    from hermes_constants import VALID_REASONING_EFFORTS

    if "persistent" not in VALID_REASONING_EFFORTS:
        return False
    current = selection(config)
    provider = provider or current["provider"]
    model = model or current["model"]
    route = config.get("model")
    if not isinstance(route, dict):
        route = {}
    elif provider.lower() != current["provider"].lower():
        # Mirror Hermes' config set model.provider on a copy. The CLI can keep
        # an endpoint of unknown ownership, along with its API mode.
        from hermes_cli.route_identity import drop_stale_model_route

        route = route.copy()
        drop_stale_model_route(route, provider, config)
    for entry in get_compatible_custom_providers(config):
        if provider in custom_provider_aliases(entry.get("name"), entry.get("provider_key")):
            provider, route = "custom", entry
            break
    return route_supports_persistent_reasoning(
        normalize_provider(provider), model, route.get("api_mode"), route.get("base_url")
    )


def supports_persistent(store, project, role, agent):
    if role not in STAFF or bool(project) != (role in ("GitHubManager", "ProjectManager")):
        return False
    root = host.home(store)
    with store.transaction(read=True) as tx:
        row = tx.one("SELECT * FROM profiles WHERE project=? AND role=? AND managed=1", project, role)
        if row:
            directory = root / "profiles" / row["name"]
            if not profiles.is_managed(tx, directory, row):
                return False
    try:
        # New profiles inherit IDs only, never the main endpoint configuration.
        if row:
            config = profile_config(directory)
        else:
            main = selection(profile_config(root))
            config = {"model": {"provider": main["provider"], "default": main["model"]}}
        provider, model = agent.get("provider", ""), agent.get("model", "")
        if identifier(provider) != provider or identifier(model) != model:
            return False
        return _persistent(config, provider, model)
    except Exception:
        # Older Hermes versions and unreadable profiles cannot confirm support.
        return False


def validate_efforts(store, project, staff):
    for role, agent in staff.items():
        if agent["effort"] == "persistent" and not supports_persistent(store, project, role, agent):
            raise InvalidFields(
                {f"staff.{role}.effort": "Hermes does not offer persistent reasoning on this route."}
            )


def profile_config(directory):
    if directory.is_symlink() or (directory / "config.yaml").is_symlink():
        raise ValueError("Unexpected profile link")
    return _config(directory)


def read_selection(directory, *, custom=False):
    try:
        config = profile_config(directory)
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


def _codex_provider(provider):
    # Hermes aliases such as chatgpt use the subscription. A model name alone
    # cannot distinguish it from the separately billed OpenAI API.
    try:
        from hermes_cli.models import normalize_provider
    except ImportError:
        return provider.lower() == "openai-codex"
    return normalize_provider(provider) == "openai-codex"


def _auto_uses_local_endpoint(model):
    if not model.get("base_url"):
        return False
    try:
        from hermes_cli.runtime_provider import uses_local_endpoint
    except ImportError:
        # Hermes 1.0.7 implements this check inline in _local_endpoint_bypass.
        from hermes_cli.runtime_provider import _LOCAL_BYPASS_CLOUD_HOSTS, base_url_host_matches

        return str(model.get("provider") or "").strip().lower() in ("", "auto") and not any(
            base_url_host_matches(model["base_url"], host) for host in _LOCAL_BYPASS_CLOUD_HOSTS
        )
    return uses_local_endpoint(model)


def _profile_uses_codex(directory, requested):
    # Resolve in the same profile as Hermes chat. Keep expanded settings private:
    # the WebApp's read_selection deliberately hides environment substitutions.
    from agent.runtime_scope import bind_profile_scope
    from hermes_cli.auth import resolve_provider
    from hermes_cli.runtime_provider import load_config

    with bind_profile_scope(directory):
        # Hermes' general resolver also discovers a model from /v1/models.
        # Admission needs only the configured provider, never model discovery.
        model = load_config().get("model")
        model = model if isinstance(model, dict) else {}
        default = model.get("default") or model.get("model")
        nested = ""
        if isinstance(default, dict):
            from hermes_cli.config import split_model_config_default

            _, nested = split_model_config_default(default)
        # Hermes chat gives a structured default's provider precedence over
        # the profile's merged provider, but never over --provider.
        provider = (requested or nested or model.get("provider") or "").strip().lower()
        if not provider:
            from agent.secret_scope import get_secret_str

            provider = get_secret_str("HERMES_INFERENCE_PROVIDER", "").strip().lower() or "auto"
        if provider == "auto":
            if _auto_uses_local_endpoint(model):
                return False
            provider = resolve_provider(provider)
        return _codex_provider(provider)


@dataclass(frozen=True)
class QuotaRoute:
    provider: str
    directory: Path | None
    settings_revision: tuple = ()
    login_revision: tuple = ()


def _revision(path):
    # File identity and timestamps only. The profile can inherit the global
    # login, and Hermes CLI edits need not update a Galère project revision.
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns


def quota_route(tx, project, role, provider):
    """Capture the selection without loading a profile under a database transaction."""
    row = tx.one("SELECT * FROM profiles WHERE project=? AND role=? AND managed=1", project, role)
    if row:
        try:
            home = host.home(tx)
            directory = home / "profiles" / row["name"]
            if profiles.is_managed(tx, directory, row) and not (directory / "config.yaml").is_symlink():
                folders = (directory, home)
                return QuotaRoute(
                    provider,
                    directory,
                    settings_revision=tuple(
                        _revision(folder / name) for folder in folders for name in ("config.yaml", ".env")
                    ),
                    login_revision=tuple(_revision(folder / "auth.json") for folder in folders),
                )
        except OSError:
            # Keep the explicit selection and CLI fallback for this profile.
            pass
    return QuotaRoute(provider, None)


def uses_codex(route):
    """Resolve the quota decision outside the transaction. Never expose profile settings."""
    if route.provider and route.provider.lower() != "auto":
        return _codex_provider(route.provider)
    try:
        return route.directory is not None and _profile_uses_codex(route.directory, route.provider)
    except Exception:
        # An unavailable provider cannot confirm a shared quota. Do not expose
        # configuration errors or prevent other schedules from running.
        return False


def codex_quota(route):
    """Read the selected Staff account without requiring an installed or signed-in Codex CLI."""
    from .codex import Quota, quota_report

    if route.directory is None:
        return Quota({})
    try:
        from agent.account_usage import fetch_account_usage
        from agent.runtime_scope import bind_profile_scope

        with bind_profile_scope(route.directory):
            usage = fetch_account_usage("openai-codex", read_only=True)
            if usage and usage.raw:
                return quota_report(
                    usage.raw.get("rate_limit") or {}, usage.raw.get("account_id"), hermes=True
                )
    except Exception:
        # Never surface provider errors or account metadata. A missing reading
        # leaves the installation's usual quota check in force.
        pass
    return Quota({})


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
