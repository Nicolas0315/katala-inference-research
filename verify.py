"""Verify pinned sources and optionally run their smoke tests in existing checkouts."""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

LOCK = Path(__file__).with_name("sources.lock.json")


def load_lock(path):
    entries = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(entries, dict) or not entries:
        raise ValueError("empty or invalid source manifest")
    for name, item in entries.items():
        if not isinstance(item, dict) or set(item) != {"url", "commit", "tree", "subdir", "smoke"}:
            raise ValueError(f"{name}: unexpected source fields")
        for key in ("commit", "tree"):
            if not re.fullmatch(r"[0-9a-f]{40}", item[key]):
                raise ValueError(f"{name}: invalid {key}")
        subdir = PurePosixPath(item["subdir"])
        if str(subdir) != item["subdir"] or subdir.is_absolute() or ".." in subdir.parts:
            raise ValueError(f"{name}: invalid project directory")
        if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+", item["url"]):
            raise ValueError(f"{name}: invalid repository URL")
        if not isinstance(item["smoke"], list) or not item["smoke"] or not all(
                isinstance(arg, str) and arg for arg in item["smoke"]):
            raise ValueError(f"{name}: invalid smoke command")
    return entries


def git(checkout, *args):
    return subprocess.check_output(["git", "-C", checkout, *args], text=True).strip()


def verify(name, entry, checkout):
    checkout = checkout.resolve(strict=True)
    if Path(git(checkout, "rev-parse", "--show-toplevel")).resolve() != checkout:
        raise ValueError(f"{name}: provide the repository root")
    if git(checkout, "rev-parse", "HEAD") != entry["commit"]:
        raise ValueError(f"{name}: checkout HEAD differs from locked commit")
    subdir = entry["subdir"]
    revision = "HEAD^{tree}" if subdir == "." else f"HEAD:{subdir}"
    if git(checkout, "rev-parse", revision) != entry["tree"] or git(checkout, "cat-file", "-t", revision) != "tree":
        raise ValueError(f"{name}: source tree differs from lock")
    if git(checkout, "status", "--porcelain", "--untracked-files=normal", "--", subdir):
        raise ValueError(f"{name}: source directory has local changes")
    return checkout / subdir


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", nargs=2, metavar=("PROJECT", "ROOT"), action="append")
    parser.add_argument("--run", action="store_true", help="execute the selected smoke commands after all checks")
    parser.add_argument("--list", action="store_true", help="list the locked project names")
    args = parser.parse_args()
    entries = load_lock(LOCK)
    if args.list:
        if args.checkout or args.run:
            parser.error("--list cannot be combined with --checkout or --run")
        print("\n".join(entries))
        return
    if not args.checkout:
        parser.error("select at least one --checkout PROJECT ROOT")
    selected = {}
    for name, path in args.checkout:
        if name not in entries or name in selected:
            parser.error(f"unknown or repeated project: {name}")
        selected[name] = verify(name, entries[name], Path(path))
        print(f"{name}: verified {entries[name]['commit']}", flush=True)
    if args.run:
        with tempfile.TemporaryDirectory(prefix="inference-smoke-") as build:
            env = dict(os.environ, CARGO_TARGET_DIR=build, CARGO_INCREMENTAL="0",
                       CARGO_PROFILE_TEST_DEBUG="0", CARGO_PROFILE_DEV_DEBUG="0",
                       PYTHONDONTWRITEBYTECODE="1", RUST_TEST_THREADS="2")
            for name, workdir in selected.items():
                print(f"{name}: running smoke test", flush=True)
                subprocess.run(entries[name]["smoke"], check=True, cwd=workdir, env=env)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
