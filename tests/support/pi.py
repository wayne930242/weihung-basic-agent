"""Paths, the installer scripts, and a fake npm install for the installer tests."""

from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PI_TARGET = ROOT / "scripts/pi-target.py"
PINS = ROOT / "scripts/pi_root/pins.py"
FAKE_NPM = Path(__file__).resolve().with_name("fake_npm.py")


def expected_host_models(source: dict) -> dict:
    """Only role arrays become comma-separated strings; task arrays stay intact."""
    agents = dict(source["agents"])
    for role, value in agents.items():
        if isinstance(value, list):
            agents[role] = ", ".join(value)
    return {**source, "agents": agents}


def fake_npm_install(args: list[str]) -> None:
    """Produce what a successful `npm install --prefix` of team-toon-tack leaves behind."""
    if "--prefix" not in args:
        return
    prefix = Path(args[args.index("--prefix") + 1])
    skill = prefix / "node_modules/team-toon-tack/skills/managing-linear-tasks"
    skill.mkdir(parents=True, exist_ok=True)
    (skill / "SKILL.md").write_text("---\nname: managing-linear-tasks\n---\n")
    cli = prefix / "node_modules/.bin/ttt"
    cli.parent.mkdir(parents=True, exist_ok=True)
    cli.write_text("#!/bin/sh\n")
    cli.chmod(0o755)


def path_without_agy() -> str:
    """PATH as on a machine without Antigravity CLI: a folder holding `agy` gives way to one linking everything else in it,
    so the tools beside agy stay reachable (tests/support/no-agy.sh does the same for the shell tests)."""
    root: Path | None = None
    directories = []
    for directory in os.environ["PATH"].split(os.pathsep):
        if os.access(os.path.join(directory, "agy"), os.X_OK):
            if root is None:
                root = Path(tempfile.mkdtemp(prefix="no-agy-"))
                atexit.register(shutil.rmtree, root, True)
            shadow = root / str(len(directories))
            shadow.mkdir()
            for entry in Path(directory).iterdir():
                if entry.name != "agy":
                    (shadow / entry.name).symlink_to(entry)
            directory = str(shadow)
        directories.append(directory)
    return os.pathsep.join(directories)


def run_script(script: str, home: Path, *args: str, env: dict | None = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(ROOT / "scripts" / script), "--home", str(home), *args],
        env={**os.environ, "HOME": str(home), **(env or {})},
        text=True, capture_output=True, check=check,
    )
