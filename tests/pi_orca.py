"""The opt-in install and its standalone retry, with an isolated account and Orca CLI."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support.pi import FAKE_NPM, ROOT
from support.statechart import make_pin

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
    if mode == "wrong-inspection":
        plugin["pluginKey"] = "other.sb-net"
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
            if mode == "wrong-approval":
                data["contentIdentity"] = "c" * 64
            error = {"code": "approval_stale" if "--approve" in args else "approval_required",
                     "message": "Trusted worker: read agents and focus terminals.", "data": data}
            print(json.dumps({"ok": False, "error": error}))
            sys.exit(3)
        result = {**plugin, "contentHash": content, "source": origin, "approval": mode or "approve-flag"}
        if mode == "wrong-result":
            result["version"] = "0.0.1"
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

    def retry(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, HELPER, *args], env=self.env, capture_output=True, text=True)

    def installed(self, **changes: object) -> dict:
        return {"pluginKey": KEY, "version": "0.1.0", "status": "idle", "isDev": False,
                "source": {"kind": "local-path", "reference": str(self.source), "contentHash": HASH}, **changes}

    def test_explicit_approval_only_for_this_request(self) -> None:
        before = self.marker.read_bytes()
        result = self.retry("--approve", FINGERPRINT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls()[-1], [*self.install, "--approve", FINGERPRINT, *self.local])
        self.assertEqual(self.marker.read_bytes(), before)
        self.log.write_text("")
        result = self.retry("--approve", "ap1-" + "c" * 32)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn(f"--approve {FINGERPRINT}", result.stderr)
        self.assertNotIn(FINGERPRINT, str(self.calls()))
        self.log.write_text("")
        self.assertNotEqual(self.retry("--approve", "yes").returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_only_the_exact_active_copy_is_current(self) -> None:
        self.env["PLUGINS"] = json.dumps([self.installed(pluginKey="other.sb-net"), self.installed()])
        result = self.retry()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [self.inspect, self.listing])
        self.env["MODE"] = "kept"
        for row in [self.installed(version="0.0.1"), self.installed(), self.installed(pluginKey="local.sb-net-extra")]:
            with self.subTest(row=row):
                row["source"]["contentHash"] = "c" * 64
                self.env["PLUGINS"] = json.dumps([row])
                self.log.write_text("")
                result = self.retry()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.calls(), [self.inspect, self.listing, [*self.install, *self.local]])

    def test_never_replace_another_source_or_enable_a_disabled_copy(self) -> None:
        for row in [self.installed(isDev=True), self.installed(status="disabled"), self.installed(source={}),
                    self.installed(source={"kind": "local-path", "reference": str(self.source) + "-other"}),
                    self.installed(source={"kind": "git", "reference": str(self.source)})]:
            with self.subTest(row=row):
                self.log.write_text("")
                self.env["PLUGINS"] = json.dumps([row])
                self.assertNotEqual(self.retry("--approve", FINGERPRINT).returncode, 0)
                self.assertEqual(self.calls(), [self.inspect, self.listing])

    def test_refuse_wrong_npm_package_or_plugin_and_symlink_redirects(self) -> None:
        for file, patch in [(self.package_json, {"name": "not-pi-straw-boss"}),
                            (self.package_json, {"version": "0.0.1"}), (self.manifest, {"id": "sb-net-other"}),
                            (self.manifest, {"publisher": "other"}), (self.manifest, {"version": ""})]:
            with self.subTest(patch=patch):
                original = file.read_text()
                file.write_text(json.dumps({**json.loads(original), **patch}))
                self.assertNotEqual(self.retry().returncode, 0)
                self.assertEqual(self.calls(), [])
                file.write_text(original)
        for path in (self.package, self.source, self.manifest):
            moved = path.rename(self.home / "elsewhere")
            path.symlink_to(moved)
            self.assertNotEqual(self.retry().returncode, 0)
            self.assertEqual(self.calls(), [])
            path.unlink()
            moved.rename(path)
        self.manifest.unlink()
        self.assertNotEqual(self.retry().returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_local_failures_are_actionable_and_do_not_start_orca(self) -> None:
        for mode in ("runtime_unavailable", "plugin_system_disabled"):
            self.env["MODE"] = mode
            self.log.write_text("")
            result = self.retry()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(mode, result.stderr)
            self.assertEqual(self.calls(), [self.inspect, self.listing])
        self.cli.unlink()
        result = self.retry()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Orca CLI", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_retry_stays_out_of_an_alternate_account_or_unattended_profile(self) -> None:
        self.env["ACCOUNT_HOME"] = str(self.home.parent)
        self.retry()
        self.env["ACCOUNT_HOME"] = str(self.home)
        self.marker.write_text('{"profile":"unattended"}')
        self.retry()
        self.assertEqual(self.calls(), [])

    def test_no_approval_guidance_if_the_source_changes_during_the_install(self) -> None:
        self.env["MODE"] = "wrong-approval"
        result = self.retry()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("--approve", result.stderr)
        self.assertEqual(self.calls(), [self.inspect, self.listing, [*self.install, *self.local]])

    def test_offline_validation_precedes_any_runtime_access(self) -> None:
        self.env["MODE"] = "wrong-inspection"
        self.assertNotEqual(self.retry().returncode, 0)
        self.assertEqual(self.calls(), [self.inspect])

    def test_wrong_install_result_is_not_success(self) -> None:
        self.env["MODE"] = "wrong-result"
        self.assertNotEqual(self.retry("--approve", FINGERPRINT).returncode, 0)

    def discovered_skills(self) -> set[str]:
        # Ask Pi itself: ~/.agents/skills and ~/.pi/agent/skills have different discovery roots.
        result = subprocess.run(["pi", "--offline", "--mode", "rpc", "--no-session", "--no-approve", "--no-extensions"],
                                cwd=self.home, env={"HOME": str(self.home), "PATH": os.environ["PATH"]},
                                input='{"type":"get_commands"}\n', capture_output=True, text=True, timeout=30, check=True)
        reply = json.loads(result.stdout)
        self.assertTrue(reply["success"], reply)
        return {row["name"].removeprefix("skill:") for row in reply["data"]["commands"] if row["source"] == "skill"}

    def test_prompt_opt_in_round_trip_on_existing_install(self) -> None:
        orca = {"orca-cli", "orca-computer-use", "orchestration"}
        originals = {}
        for name in orca | {"orca-cli-extra"}:
            path = self.home / ".agents/skills" / name / "SKILL.md"
            path.parent.mkdir(parents=True)
            originals[path] = f"---\nname: {name}\ndescription: Use {name}\n---\n"
            path.write_text(originals[path])
        agent = self.marker.parent
        settings = agent / "settings.json"
        user = ["!old", "+skills/orca-cli/SKILL.md"]
        settings.write_text(json.dumps({"skills": user, "defaultTools": ["read"]}))
        self.assertTrue(orca <= self.discovered_skills())
        for flags in [(), ("--with-orca",), ()]:
            result = self.shell("--skip-external", *flags)
            self.assertEqual(result.returncode, 0, result.stderr)
            actual = self.discovered_skills()
            self.assertTrue({"orchestrate", "orca-cli-extra"} <= actual)
            with self.subTest(flags=flags, surface="skills"):
                self.assertEqual(actual & orca, orca if flags else set())
            guidance = (agent / "AGENTS.md").read_text() + (agent / "rules/browser.md").read_text()
            with self.subTest(flags=flags, surface="browser"):
                self.assertEqual("Orca" in guidance, bool(flags))
                self.assertEqual("orca-cli" in guidance, bool(flags))
                self.assertIn("ego-browser skill", guidance)
                self.assertNotRegex(guidance.lower(), "playwriter|agent-browser")
            current = json.loads(settings.read_text())
            self.assertEqual(current["defaultTools"], ["read"])
            self.assertEqual(current["skills"][:len(user)], user)
            if flags:
                self.assertFalse(any("orca" in entry or "orchestration" in entry for entry in current["skills"][len(user):]))
            self.assertEqual({path: path.read_text() for path in originals}, originals)
        self.assertEqual(self.calls(), [["pi", "install"]] * 3)

    def test_reinstall_and_uninstall_own_only_added_skill_exclusions(self) -> None:
        self.marker.unlink()
        settings = self.marker.parent / "settings.json"
        user = ["-~/.agents/skills/orca-cli/SKILL.md", "!unrelated"]
        settings.write_text(json.dumps({"skills": user}))
        for _ in range(2):
            result = self.shell("--skip-external")
            self.assertEqual(result.returncode, 0, result.stderr)
            current = json.loads(settings.read_text())
            orca = [entry for entry in current["skills"] if "orca" in entry or "orchestration" in entry]
            self.assertCountEqual(orca, [f"-~/.agents/skills/{name}/SKILL.md" for name in ("orca-cli", "orca-computer-use", "orchestration")])
        current["skills"].append("+later")
        settings.write_text(json.dumps(current))
        subprocess.run(["bash", ROOT / "scripts/uninstall.sh", "--skip-external"], env=self.env, capture_output=True, check=True)
        self.assertEqual(json.loads(settings.read_text())["skills"], [*user, "+later"])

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

    def test_orca_without_herdr_runs_the_external_package_step(self) -> None:
        # Bypass the --skip-external wrapper and use local fixtures for both Git sources.
        tools = self.cli.parent
        self.assertIsNone(shutil.which("herdr", path=self.env["PATH"]))
        self.marker.unlink()
        self.env.update(make_pin(self.home))
        self.env.update(WEIHUNG_PYTHON=sys.executable, FAKE_NPM=str(FAKE_NPM), MODE="kept",
                        PI_SKILLS_GIT=json.loads(Path(self.env["PI_STATECHART_PIN"]).read_text())["git"])
        (tools / "npm").write_text('#!/bin/sh\nexec "$TEST_PYTHON" "$FAKE_NPM" "$@"\n')
        (tools / "npm").chmod(0o755)
        (tools / "pi").write_text('#!/bin/sh\necho "$@" >> "$HOME/pi-calls"\n')
        (tools / "pi").chmod(0o755)
        result = self.shell("--no-herdr", "--with-orca")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"install {PIN}", (self.home / "pi-calls").read_text().splitlines())
        self.assertEqual(self.calls(), [self.inspect, self.listing, [*self.install, *self.local]])
        self.log.write_text("")
        result = self.shell()
        self.assertEqual(result.returncode, 0, result.stderr)
        subprocess.run(["bash", ROOT / "scripts/uninstall.sh"], env=self.env, capture_output=True, check=True)
        self.assertEqual(self.calls(), [])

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
