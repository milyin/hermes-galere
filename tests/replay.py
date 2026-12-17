"""Run a local incident replay with a fresh store and repeat for determinism."""

import argparse
import tempfile
from pathlib import Path

from .scenarios import DIRECTORY, Scenario, document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args()
    for path in args.files or sorted(DIRECTORY.glob("*.yaml")):
        data = document(path)
        for key, params in data.get("cases", {"default": {}}).items():
            with tempfile.TemporaryDirectory() as root:
                a, b = [Scenario(Path(root) / name, data, params).play() for name in ("a", "b")]
                if a != b:
                    raise AssertionError(f"Trace mismatch in {path.stem}/{key}")
                print(f"PASS {path.stem}/{key}  {len(a[0])} steps, 2 equal traces")


if __name__ == "__main__":
    main()
