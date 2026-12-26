"""Run with the Hermes Python environment and its CLI on PATH. Only disposable profiles."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory


def exercise(home):
    # Bind before importing Hermes. The subprocess adapter also receives this isolated home.
    os.environ.update(HOME=str(home), HERMES_HOME=str(home / "agent"), HERMES_DISABLE_LAZY_INSTALLS="1")
    from hermes_cli.config_store import ConfigStore
    from hermes_constants import VALID_REASONING_EFFORTS

    from galere import host
    from galere.config import InvalidFields, settings
    from galere.service import Service
    from galere.staff_models import selection
    from galere.store import Store

    root = home / "agent"
    name = "galere-technician"
    profile = root / "profiles" / name
    (profile / "plugins").mkdir(parents=True)
    (profile / "plugins/galere").symlink_to(host.PACKAGE)
    (root / "config.yaml").write_text(
        "model: {provider: openai-codex, default: gpt-5.4}\n"
        "agent: {reasoning_effort: high, reasoning_overrides: {gpt-5.4: low}}\n"
    )
    path = profile / "config.yaml"
    path.write_text(
        "model: {provider: openai-codex, default: gpt-5.4}\n"
        "agent: {reasoning_effort: high, reasoning_overrides: {gpt-5.4: low, gpt-6.3-astra: high}}\n"
    )
    store = Store(root / "plugin-data" / "galere")
    with store.transaction() as tx:
        tx.execute("INSERT INTO profiles VALUES(?,?,?,1)", name, "Technician", "")
        tx.set_option("profile-" + name, {"agent.reasoning_effort": "high"})
    app = Service(store)

    def chat():
        result = app.read("staff_models", {})
        assert result["main"]["effort"] == "low"
        return result["profiles"][name]["effort"]

    def save(model, effort, provider=""):
        with store.transaction(read=True) as tx:
            cfg = settings(tx)
        cfg["staff"]["Technician"].update(model=model, effort=effort, provider=provider)
        app.operator("settings", {"settings": cfg})
        with store.transaction(read=True) as tx:
            assert settings(tx)["staff"]["Technician"]["effort"] == effort
        assert chat() == effort

    assert chat() == "low"
    assert selection({"agent": {"reasoning_effort": False}})["effort"] == "none"
    assert (
        selection({"agent": {"reasoning_effort": {"enabled": True, "effort": "medium"}}})["effort"]
        == "medium"
    )
    assert not app.read(
        "staff_reasoning", dict(role="Technician", provider="openrouter", model="gpt-6.3-astra")
    )
    save("gpt-5.4", "none")
    save("gpt-6.3-astra", "none")
    save("another-model", "none")
    host.hermes(store, "config", "set", "model.default", "gpt-5.4", profile=name)
    assert chat() == "none"

    def reject_persistent(model, provider=""):
        before = path.read_bytes()
        try:
            save(model, "persistent", provider)
        except InvalidFields:
            assert path.read_bytes() == before
        else:
            raise AssertionError("Ineligible route accepted persistent reasoning")

    reject_persistent("gpt-5.4")
    if "persistent" in VALID_REASONING_EFFORTS:
        save("gpt-6.3-astra", "persistent")

    path.write_text(
        "model: {provider: openai-codex, default: gpt-5.4}\n"
        "agent:\n"
        "  reasoning_effort: {enabled: true, effort: medium}\n"
        "  reasoning_overrides: {gpt-5.4: {enabled: true, effort: medium}, other: high}\n"
    )
    assert chat() == "medium"
    for model in ("global-default", "gpt-5.4"):
        for effort, expected in (("none", {"enabled": False}), ("low", {"enabled": True, "effort": "low"})):
            save(model, effort)
            agent = ConfigStore.for_home(profile).read("raw", on_error="raise", backup=False)["agent"]
            overrides = agent["reasoning_overrides"]
            assert overrides["other"] == "high"
            if model == "global-default":
                assert agent["reasoning_effort"] == expected
                assert overrides["gpt-5.4"] == {"enabled": True, "effort": "medium"}
            else:
                assert overrides["gpt-5.4"] == expected
                assert agent["reasoning_effort"] == {"enabled": True, "effort": "low"}

    if "persistent" in VALID_REASONING_EFFORTS:
        # The CLI keeps an unknown endpoint and a matching endpoint's API mode,
        # but clears the old mode if the profile has no endpoint.
        route = dict(role="Technician", provider="openai-codex", model="gpt-6.3-astra")
        for endpoint, effort in (
            ("base_url: 'http://localhost:11434/v1'", "high"),
            ("base_url: 'https://chatgpt.com/backend-api/codex'\n  api_mode: chat_completions", "low"),
            ("api_mode: chat_completions", "persistent"),
        ):
            path.write_text(
                f"model:\n  provider: custom\n  default: local-model\n  {endpoint}\n"
                "agent: {reasoning_effort: high}\n"
            )
            eligible = effort == "persistent"
            assert app.read("staff_reasoning", route) == eligible
            if not eligible:
                reject_persistent(route["model"], route["provider"])
            save(route["model"], effort, route["provider"])
            current = app.read("staff_models", {})["profiles"][name]
            assert (current["provider"], current["model"]) == (route["provider"], route["model"])
            assert app.read("staff_reasoning", {"role": "Technician"}) == eligible
            with store.transaction(read=True) as tx:
                cfg = settings(tx)
            cfg["staff"]["RepairService"]["prompt"] = f"Check after selecting {effort}."
            app.operator("settings", {"settings": cfg})
    print("PASS Hermes scalar and mapping settings, disabled reasoning, model switch and routing")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        exercise(Path(tmp))
