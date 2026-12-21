"""Test-only replacement for the external launcher. Real supervisor and Worker CLIs."""

import sys
from pathlib import Path

from galere import runtime, workspace
from galere.store import Store


class Local:
    def grants(self, cfg, worker):
        return {"demo/project": "fixture-grant"}


def checkout(store, run, grants):
    return workspace.prepare(store, run, grants, remote=lambda name: str(store.root.parent / "repo"))


if __name__ == "__main__":
    store = Store(Path(sys.argv[1]))
    if sys.argv[2] == "dispatch":
        runtime.engine(store).dispatch()
    elif sys.argv[-2] == "--run":
        runtime.supervise(store, sys.argv[-1], apps=Local(), prepare=checkout)
    else:
        raise RuntimeError("Unexpected external command")
