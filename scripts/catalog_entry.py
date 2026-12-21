"""Write the community catalog entry for a reviewed commit to stdout."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import yaml


def entry(ref="HEAD"):
    root = Path(__file__).resolve().parents[1]
    repo = "https://github.com/milyin/hermes-galere"

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    rev = git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
    manifest = yaml.safe_load(git("show", rev + ":plugin.yaml"))
    homepage = manifest.get("homepage", "").rstrip("/")
    fields = ("provides_tools", "provides_hooks", "provides_middleware", "requires_env")
    capabilities = {name: manifest.get(name, []) for name in fields}
    data = {
        "name": manifest["name"],
        "title": "Galère",
        "repo": repo,
        "sha": rev,
        "description": manifest["description"],
        "maintainer": manifest["author"],
        "tier": "community",
        "category": "automation",
        "requires_hermes": manifest["requires_hermes"],
        "docs_url": f"{homepage}/docs/" if homepage else f"{repo}/blob/{rev}/docs/SETUP.md",
        "platforms": ["linux", "macos"],
        "known_issues": [
            "The background scheduler requires the default in_process plugin mode in Hermes 1.0.5.",
            "Requires Git, gh, an installed GitHub App and Codex CLI or GitHub Copilot CLI on the gateway host.",
        ],
        "capabilities": capabilities,
    }
    screenshots = [
        name
        for name in ("overview", "setup", "cards", "stats")
        if git("ls-tree", "--name-only", rev, "--", f"docs/images/{name}.png")
    ]
    if screenshots:
        data["screenshots"] = [
            f"https://raw.githubusercontent.com/milyin/hermes-galere/{rev}/docs/images/{name}.png"
            for name in screenshots
        ]
    return (
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
        + "version: "
        + json.dumps(str(manifest["version"]))
        + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ref", nargs="?", default="HEAD")
    print(entry(parser.parse_args().ref), end="")
