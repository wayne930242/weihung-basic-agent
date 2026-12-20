#!/usr/bin/env python3
"""Install or retry just the SB Net plugin from Basic's pinned pi package."""

import argparse
import json
import os
import pwd
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from pi_root import unattended
from pi_root.jsonfile import read_json
from pi_root.paths import saved_profile
from pi_root.pins import PACKAGES

KEY = "local.sb-net"
FINGERPRINT = re.compile(r"ap1-[0-9a-f]{32}")
RETRY = shlex.join([sys.executable, str(Path(__file__).resolve())])


def installed_source(home: Path) -> tuple[Path, str]:
    pin, = [p for p in PACKAGES if isinstance(p, str) and p.startswith("npm:pi-straw-boss@")]
    package = home / ".pi/agent/npm/node_modules/pi-straw-boss"
    source = package / "orca-plugin"
    for path in (package / "package.json", source / "orca-plugin.json"):
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Expected a file from {pin} at {path}, not a missing file or symlink. Reinstall Basic.")
    info = read_json(package / "package.json")
    if not isinstance(info, dict) or info.get("name") != "pi-straw-boss" or info.get("version") != pin.split("@")[1]:
        raise ValueError(f"Expected {pin} at {package}. Reinstall Basic.")
    manifest = read_json(source / "orca-plugin.json")
    if not isinstance(manifest, dict) or manifest.get("id") != "sb-net" or manifest.get("publisher", "local") != "local":
        raise ValueError(f"Expected {KEY} in {source}.")
    # SB Net versions its own manifest separately from pi-straw-boss.
    version = manifest.get("version")
    if not isinstance(version, str) or not version.strip():
        raise ValueError(f"Missing SB Net version in {source}.")
    return source, version


def orca_cli() -> str:
    if os.environ.get("ORCA_CLI_CWD"):
        raise ValueError("Run on the local Orca host, not through a forwarded shell.")
    if cli := os.environ.get("ORCA_CLI_COMMAND"):
        return cli
    if os.environ.get("ORCA_DEV_REPO_ROOT"):
        return "orca-dev"
    # Outside Orca on Linux, `orca` starts the GNOME screen reader.
    return "orca-ide" if sys.platform == "linux" and not os.environ.get("ORCA_TERMINAL_HANDLE") else "orca"


@dataclass(frozen=True)
class Bundle:
    source: Path
    version: str
    digest: str

    def matches(self, record: dict, hash_field: str) -> bool:
        origin = record.get("source")
        return (record.get("pluginKey") == KEY and record.get("version") == self.version
                and record.get(hash_field) == self.digest and isinstance(origin, dict)
                and origin.get("kind") == "local-path" and origin.get("path") == str(self.source))


def plugin(command: str, *args: str, bundle: Bundle | None = None) -> dict:
    # inspect reads files offline and rejects runtime selectors. All host calls explicitly select local.
    target = [] if command == "inspect" else ["--environment", "local"]
    env = {k: v for k, v in os.environ.items() if k not in ("ORCA_PAIRING_CODE", "ORCA_ENVIRONMENT")}
    cli = orca_cli()
    try:
        proc = subprocess.run([cli, "plugin", command, *args, *target, "--json"], env=env,
                              text=True, capture_output=True, timeout=60)
    except FileNotFoundError as error:
        raise ValueError(f"Orca CLI not found: {cli}. Install the CLI and start local Orca before retrying.") from error
    try:
        reply = json.loads(proc.stdout or proc.stderr)
    except json.JSONDecodeError as error:
        raise ValueError(f"Orca CLI returned no valid JSON for plugin {command}. Check the local runtime.") from error
    if isinstance(reply, dict) and proc.returncode == 0 and reply.get("ok") is True and isinstance(reply.get("result"), dict):
        return reply["result"]
    failure = reply.get("error") if isinstance(reply, dict) else None
    if not isinstance(failure, dict):
        raise ValueError(f"Unexpected Orca CLI response for plugin {command}.")
    code = failure.get("code")
    message = f"{code}: {failure.get('message', 'Orca command failed')}"
    if bundle and proc.returncode == 3 and code in ("approval_required", "approval_stale"):
        data = failure.get("data")
        if not isinstance(data, dict) or data.get("action") != "install" or not bundle.matches(data, "contentIdentity"):
            raise ValueError("Orca requested approval for a different bundle. Inspect the source before retrying.")
        fingerprint = data.get("approvalFingerprint")
        if isinstance(fingerprint, str) and FINGERPRINT.fullmatch(fingerprint):
            print(message, file=sys.stderr)
            print(f"Only if you approve these grants, run:\n{RETRY} --approve {fingerprint}", file=sys.stderr)
            raise SystemExit(3)
    if code == "plugin_system_disabled":
        message += " Check Settings > Plugins in Orca."
    elif code == "runtime_unavailable":
        message += " Check that local Orca is running."
    raise ValueError(message)


def current(bundle: Bundle) -> bool:
    rows = plugin("list").get("plugins")
    if not isinstance(rows, list) or not all(isinstance(row, dict) and row.get("pluginKey") for row in rows):
        raise ValueError("Invalid Orca plugin list.")
    matches = [row for row in rows if row["pluginKey"] == KEY]
    if not matches:
        return False
    row = matches[0]
    origin = row.get("source")
    if (len(matches) != 1 or row.get("isDev") is not False or not isinstance(origin, dict)
            or origin.get("kind") != "local-path" or origin.get("reference") != str(bundle.source)):
        raise ValueError(f"Another copy of {KEY} is present. Check its source in Orca; leaving it untouched.")
    if row.get("status") not in ("running", "idle"):
        raise ValueError(f"{KEY} is {row.get('status')}. Check Settings > Plugins in Orca; leaving it untouched.")
    return row.get("version") == bundle.version and origin.get("contentHash") == bundle.digest


def install(approve: str | None) -> None:
    home = Path.home().resolve()
    if home != Path(pwd.getpwuid(os.getuid()).pw_dir).resolve() or saved_profile(home) != unattended.DEFAULT:
        print("Skipping SB Net: use the default Basic profile in your own home.")
        return
    source, version = installed_source(home)
    report = plugin("inspect", str(source))
    identity, digest = report.get("plugin"), report.get("contentHash")
    if (report.get("valid") is not True or report.get("path") != str(source) or not isinstance(identity, dict)
            or identity.get("pluginKey") != KEY or identity.get("version") != version or not isinstance(digest, str) or not digest):
        raise ValueError(f"Orca could not verify {KEY} {version} at {source}.")
    bundle = Bundle(source, version, digest)
    if current(bundle):
        print(f"OK: {KEY} {version} is already installed.")
        return
    # Orca binds --approve to the exact files and grants. Never replay a fingerprint from a response.
    flags = ["--approve", approve] if approve else []
    result = plugin("install", str(source), *flags, bundle=bundle)
    if not bundle.matches(result, "contentHash"):
        raise ValueError(f"Unexpected result installing {KEY} {version}. Check Orca before retrying.")
    print(f"Installed {KEY} {version} in local Orca.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--approve", metavar="FINGERPRINT", help="approve the exact grants Orca showed for this install")
    args = parser.parse_args()
    if args.approve is not None and not FINGERPRINT.fullmatch(args.approve):
        parser.error("Use the exact --approve fingerprint from Orca.")
    try:
        install(args.approve)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"SB Net: {error}\nRetry the Orca step only: {RETRY}\n")
