"""The opt-in install and its standalone retry, with an isolated account and Orca CLI."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support.pi import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
from pi_root.paths import MARKER
from pi_root.pins import PACKAGES

PIN, = [p for p in PACKAGES if isinstance(p, str) and p.startswith("npm:pi-straw-boss@")]
VERSION = PIN.split("@")[1]
FINGERPRINT = "ap1-" + "a" * 32
HASH = "b" * 64
KEY = "local.sb-net"
HELPER = ROOT / "scripts/install-orca.py"

# The shell still runs the real preflight and installer. Keep the package step offline.
PYTHON = '''#!/usr/bin/env bash
set -euo pipefail
if [[ "${1:-}" == */pi-target.py && "${2:-}" == install ]]; then
  printf '%s\\n' '["pi", "install"]' >> "$CALLS"
  if [[ -n "${FAIL_PI:-}" ]]; then exit 19; fi
  set -- "$@" --skip-external
fi
exec "$TEST_PYTHON" "$@"
'''

ORCA = '''import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with open(os.environ["CALLS"], "a") as log:
    print(json.dumps(args), file=log)
assert not os.getenv("ORCA_PAIRING_CODE") and not os.getenv("ORCA_ENVIRONMENT")
source = os.environ["SOURCE"]
plugin = {"pluginKey": "local.sb-net", "version": "0.1.0"}
content = "b" * 64
fingerprint = "ap1-" + "a" * 32
origin = {"kind": "local-path", "path": source, "publisher": "local"}
mode = os.getenv("MODE")
if args == ["plugin", "inspect", source, "--json"]:
    result = {"valid": True, "path": source, "plugin": plugin, "contentHash": content}
else:
    assert args[-3:] == ["--environment", "local", "--json"]
    if args[:-3] == ["plugin", "list"]:
        if mode in ("runtime_unavailable", "plugin_system_disabled"):
            print(json.dumps({"ok": False, "error": {"code": mode, "message": "unavailable"}}))
            sys.exit(1)
        result = {"plugins": json.loads(os.environ.get("PLUGINS", "[]"))}
    else:
        assert args[:3] == ["plugin", "install", source]
        if args[3:-3] != ["--approve", fingerprint] and mode != "kept":
            data = {**plugin, "source": origin, "approvalFingerprint": fingerprint,
                    "action": "install", "contentIdentity": content, "command": "do not execute this"}
            error = {"code": "approval_stale" if "--approve" in args else "approval_required",
                     "message": "Trusted worker: read agents and focus terminals.", "data": data}
            print(json.dumps({"ok": False, "error": error}))
            sys.exit(3)
        result = {**plugin, "contentHash": content, "source": origin, "approval": mode or "approve-flag"}
print(json.dumps({"ok": True, "result": result}))
'''


class OrcaTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="orca test ")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.home = base / "home"
        self.package = self.home / ".pi/agent/npm/node_modules/pi-straw-boss"
        self.source = self.package / "orca-plugin"
        self.source.mkdir(parents=True)
        self.package_json = self.package / "package.json"
        self.package_json.write_text(json.dumps({"name": "pi-straw-boss", "version": VERSION}))
        self.manifest = self.source / "orca-plugin.json"
        self.manifest.write_text(json.dumps({"id": "sb-net", "version": "0.1.0"}))
        self.marker = self.home / MARKER
        self.marker.write_text('{"profile":"default"}')
        self.log = base / "calls"
        self.log.touch()
        tools = base / "bin"
        tools.mkdir()
        (tools / "python").write_text(PYTHON)
        (tools / "python").chmod(0o755)
        self.cli = tools / "orca"
        self.cli.write_text(f"#!{sys.executable}\n{ORCA}")
        self.cli.chmod(0o755)
        # No real account, profile, runtime, or package manager, even if HOME changes.
        (tools / "sitecustomize.py").write_text('''import os, pwd
from types import SimpleNamespace
pwd.getpwuid = lambda uid: SimpleNamespace(pw_dir=os.environ["ACCOUNT_HOME"])
''')
        self.env = {"HOME": str(self.home), "ACCOUNT_HOME": str(self.home), "PATH": f"{tools}:/usr/bin:/bin",
                    "PYTHONPATH": str(tools), "WEIHUNG_PYTHON": str(tools / "python"), "TEST_PYTHON": sys.executable,
                    "CALLS": str(self.log), "SOURCE": str(self.source), "ORCA_CLI_COMMAND": str(self.cli),
                    "ORCA_ENVIRONMENT": "other", "ORCA_PAIRING_CODE": "remote"}
        self.inspect = ["plugin", "inspect", str(self.source), "--json"]
        self.local = ["--environment", "local", "--json"]
        self.listing = ["plugin", "list", *self.local]
        self.install = ["plugin", "install", str(self.source)]

    def calls(self) -> list[list[str]]:
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def shell(self, *args: str, target: Path | None = None) -> subprocess.CompletedProcess[str]:
        home = target or self.home
        mcp = home / ".local/bin/codebase-memory-mcp"
        mcp.parent.mkdir(parents=True, exist_ok=True)
        mcp.touch(mode=0o755)
        return subprocess.run(["bash", ROOT / "scripts/install.sh", "--home", home, *args],
                              env=self.env, capture_output=True, text=True)

    def test_opt_in_only_after_package_install(self) -> None:
        result = self.shell("--with-orca")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(self.calls(), [["pi", "install"], self.inspect, self.listing, [*self.install, *self.local]])
        self.assertIn("Trusted worker: read agents and focus terminals.", result.stderr)
        self.assertIn(f"--approve {FINGERPRINT}", result.stderr)
        self.assertIn("install-orca.py", result.stderr)
        self.assertNotIn("do not execute this", result.stderr)
        self.assertNotIn(FINGERPRINT, self.marker.read_text())
        self.log.write_text("")
        self.assertEqual(self.shell().returncode, 0)
        self.assertEqual(self.calls(), [["pi", "install"]])

    def test_never_contact_orca_outside_desktop_install(self) -> None:
        for flags, target in [(("--skip-external",), None), ((), self.home.parent / "other"),
                              (("--profile", "unattended"), None), ((), None)]:
            with self.subTest(flags=flags, target=target):
                self.log.write_text("")
                result = self.shell("--with-orca", *flags, target=target)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.calls(), [["pi", "install"]])

    def test_failed_pi_install_never_contacts_orca(self) -> None:
        self.env["FAIL_PI"] = "1"
        self.assertEqual(self.shell("--with-orca").returncode, 19)
        self.assertEqual(self.calls(), [["pi", "install"]])


if __name__ == "__main__":
    unittest.main()
