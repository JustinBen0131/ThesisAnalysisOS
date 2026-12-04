"""Create a new, local TAOS workspace from one selected publication checkpoint."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--taos", type=Path, required=True, help="taos executable from the matching software download")
    parser.add_argument("--directory", type=Path, required=True, help="new, empty local project directory")
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    directory = args.directory.resolve()
    if directory.exists() and (not directory.is_dir() or any(directory.iterdir())):
        parser.error("Choose a new or empty directory for this project.")
    taos = args.taos.resolve(strict=True)
    checkpoint = json.loads((here / "checkpoint.json").read_text())
    base = [sys.executable, "-B", str(taos), "workspace"]
    def run(*words):
        result = subprocess.run([*base, *words], capture_output=True, text=True)
        if result.returncode:
            raise SystemExit(result.stderr or result.stdout)
        return result.stdout
    scope = ["--directory", str(directory), "--stage", "review", "--campaign", checkpoint["id"]]
    run("validate", str(here / "config.json"))
    run("init", str(here / "config.json"), "--directory", str(directory))
    run("claim", *scope, "--agent", "reader")
    run("record", str(here / "evidence" / checkpoint["packet"]), *scope,
        "--agent", "reader", "--judgment", checkpoint["judgment"])
    run("handoff", *scope, "--from", "reader", "--to", "reviewer", "--note", checkpoint["next"])
    run("snapshot", *scope, "--out", str(directory / "snapshot.json"))
    print(run("brief", *scope), end="")
    print("Open snapshot.json in the workroom to inspect the export.")


if __name__ == "__main__":
    main()
