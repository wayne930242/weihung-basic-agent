"""The selected browser reaches pi's actual skill list, instructions and install marker."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from support.pi import run_script

SHUTTLE = {"url": "http://127.0.0.1:9222/mcp"}


class BrowserTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="browser home ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.agent = self.home / ".pi/agent"
        self.marker = self.agent / ".weihung-agent-root.json"
        self.settings = self.agent / "settings.json"
        self.mcp = self.agent / "mcp-adapter.json"
        self.env = {"HOME": str(self.home), "PATH": os.environ["PATH"]}

    def install(self, *args: str) -> None:
        run_script("install.sh", self.home, "--no-overlay", "--skip-external", *args)

    def discovered(self) -> set[str]:
        result = subprocess.run(["pi", "--offline", "--mode", "rpc", "--no-session", "--no-approve", "--no-extensions"],
                                cwd=self.home, env=self.env, input='{"type":"get_commands"}\n',
                                capture_output=True, text=True, timeout=30, check=True)
        reply = json.loads(result.stdout)
        self.assertTrue(reply["success"], reply)
        return {row["name"].removeprefix("skill:") for row in reply["data"]["commands"] if row["source"] == "skill"}

    def guidance(self) -> str:
        return (self.agent / "AGENTS.md").read_text() + (self.agent / "rules/browser.md").read_text()

    def server(self) -> dict | None:
        return json.loads(self.mcp.read_text()).get("mcpServers", {}).get("shuttle") if self.mcp.exists() else None

    def entries(self) -> dict:
        return json.loads(self.mcp.read_text())["mcpServers"]

    def check(self, *args: str) -> subprocess.CompletedProcess:
        return run_script("install.sh", self.home, "--no-overlay", "--skip-external", *args, check=False)

    def test_shuttle_registers_its_server_until_another_browser_or_uninstall(self) -> None:
        self.install("--browser", "shuttle")
        for flags in ((), ("--profile", "unattended")):
            self.install(*flags)
            self.assertEqual(json.loads(self.marker.read_text())["browser"], "shuttle")
            self.assertEqual(self.server(), SHUTTLE)
            actual = self.guidance()
            for expected in ("Shuttle", "`shuttle`", "`mcp` gateway", "create-agent", "open-session", "close-session",
                             "agent-browser --session <name> close", "CAPTCHAs"):
                self.assertIn(expected, actual)
            self.assertNotRegex(actual.lower(), "playwriter|ego[- ](lite|browser)")
        self.install("--browser", "ego-lite")
        self.assertIsNone(self.server())
        self.assertIn("codebase-memory-mcp", json.loads(self.mcp.read_text())["mcpServers"])
        self.install("--browser", "shuttle")
        self.assertEqual(self.server(), SHUTTLE)
        run_script("uninstall.sh", self.home, "--skip-external")
        self.assertIsNone(self.server())

    def test_shuttle_never_replaces_the_users_own_server_entry(self) -> None:
        self.agent.mkdir(parents=True)
        for entry in ({"url": "http://127.0.0.1:9333/mcp"}, SHUTTLE, None):
            with self.subTest(entry=entry):
                self.mcp.write_text(json.dumps({"mcpServers": {"shuttle": entry}}))
                for flags in (("--check",), (), ("--force",)):
                    self.assertEqual(self.check("--browser", "shuttle", *flags).returncode, 0, flags)
                    self.assertEqual(self.entries()["shuttle"], entry)
                self.install("--browser", "ego-lite")
                self.assertEqual(self.entries()["shuttle"], entry)
                self.install("--browser", "shuttle")
                run_script("uninstall.sh", self.home, "--skip-external")
                self.assertEqual(self.entries()["shuttle"], entry)
        # An edit to the installer's own entry makes it the user's.
        self.mcp.unlink()
        self.install("--browser", "shuttle")
        config = json.loads(self.mcp.read_text())
        config["mcpServers"]["shuttle"] = {"url": "http://[::1]:9222/mcp"}
        self.mcp.write_text(json.dumps(config))
        self.install("--force")
        self.install("--browser", "ego-lite")
        self.assertEqual(self.server(), {"url": "http://[::1]:9222/mcp"})

    def test_shuttle_leaves_a_server_another_mcp_file_defines(self) -> None:
        own = '{"url": "http://127.0.0.1:9333/mcp"}'
        jsonc = '{\n  // the host\'s own, {"like": "this"}\n  "mcpServers": {"shuttle": %s, /* more */ },\n}\n' % own
        aliased = '{"mcpServers": null, "mcp-servers": {"shuttle": %s}}' % own
        for name, text in ((".config/mcp/mcp.json", jsonc), (".config/mcp/mcp.json", "\ufeff" + jsonc),
                           (".agents/mcp.json", aliased), (".agents/mcp/mcp.json", jsonc), (".pi/agent/mcp.json", jsonc)):
            with self.subTest(name=name, text=text):
                shared = self.home / name
                shared.parent.mkdir(parents=True, exist_ok=True)
                self.install("--browser", "shuttle")
                self.assertEqual(self.server(), SHUTTLE)
                shared.write_text(text)
                self.install()
                self.assertIsNone(self.server(), "an entry here would override the host's")
                self.assertEqual(shared.read_text(), text)
                shared.unlink()
        # Files that give the adapter no `shuttle` server: a null entry, and pi's own file under the other key.
        for name, text in ((".config/mcp/mcp.json", '{"mcpServers": {"shuttle": null}}'),
                           (".pi/agent/mcp.json", '{"mcp-servers": {"shuttle": %s}}' % own)):
            with self.subTest(name=name, text=text):
                (self.home / name).write_text(text)
                self.install()
                self.assertEqual(self.server(), SHUTTLE)
                (self.home / name).unlink()

    def test_shuttle_stops_at_an_adapter_file_it_would_shadow_or_break(self) -> None:
        self.agent.mkdir(parents=True)
        for config, message in (({"mcp-servers": {"shuttle": {"url": "http://127.0.0.1:9333/mcp"}}}, "mcp-servers"),
                                ({"mcpServers": None}, "must be an object")):
            for flags in (("--check",), (), ("--force",)):
                with self.subTest(config=config, flags=flags):
                    self.mcp.write_text(json.dumps(config))
                    result = self.check("--browser", "shuttle", *flags)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(message, result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(json.loads(self.mcp.read_text()), config)
                    self.assertFalse(self.marker.exists())

    def test_default_and_unmarked_upgrade_use_the_installed_guide(self) -> None:
        for upgrade in (False, True):
            with self.subTest(upgrade=upgrade):
                if upgrade:
                    state = json.loads(self.marker.read_text())
                    state.pop("browser", None)
                    self.marker.write_text(json.dumps({**state, "playwriter_preinstalled": False}))
                self.install()
                actual = self.guidance()
                self.assertIn("ego-browser skill", actual)
                self.assertIn("[ego-browser:skill] end of guide", actual)
                self.assertIn("taskSpace", actual)
                self.assertIn("finish", actual)
                self.assertIn("CAPTCHAs", actual)
                self.assertIn("grants access", actual)
                self.assertNotRegex(actual.lower(), "playwriter|agent-browser")
                state = json.loads(self.marker.read_text())
                self.assertEqual(state["browser"], "ego-lite")
                if upgrade:
                    self.assertIs(state["playwriter_preinstalled"], False, "defer CLI changes on --skip-external")

    def test_discovery_switches_without_moving_shared_skills_or_owning_user_filters(self) -> None:
        original = {}
        for directory, name in ((".agents/skills", "agent-browser"), (".agents/skills", "ego-browser"),
                                (".pi/agent/skills", "playwriter"), (".agents/skills", "agent-browser-extra"),
                                ("clone", "browser-tools"), ("clone", "brave-search")):
            path = self.home / directory / name / "SKILL.md"
            path.parent.mkdir(parents=True)
            original[path] = f"---\nname: {name}\ndescription: Use {name}\n---\n"
            path.write_text(original[path])
        (self.agent / "skills/pi-skills").symlink_to(self.home / "clone")
        user = ["-~/.agents/skills/playwriter/SKILL.md", "!mine"]
        self.settings.write_text(json.dumps({"skills": user}))
        legacy = {"agent-browser", "playwriter", "browser-tools"}
        ego = {"ego-browser"}
        shuttle = {"agent-browser"}
        self.assertTrue(legacy | ego <= self.discovered())
        for flags, expected in [((), ego), (("--browser", "playwriter"), legacy), ((), legacy),
                                (("--browser", "ego-lite", "--keep-playwriter-cli", "--with-orca"), ego), ((), ego),
                                (("--browser", "playwriter"), legacy), (("--browser", "shuttle"), shuttle), ((), shuttle),
                                (("--browser", "ego-lite"), ego)]:
            with self.subTest(flags=flags, expected=expected):
                self.install(*flags)
                actual = self.discovered()
                self.assertEqual(actual & (legacy | ego), expected)
                self.assertTrue({"agent-browser-extra", "brave-search"} <= actual)
                self.assertEqual({path: path.read_text() for path in original}, original)
                guidance = self.guidance()
                if expected == legacy:
                    self.assertNotIn("ego-browser", guidance)
                    for command in ("playwriter skill", "agent-browser --session <name> close", "playwriter session delete"):
                        self.assertIn(command, guidance)
                    self.assertIn("CAPTCHAs", guidance)
                elif expected == shuttle:
                    self.assertNotRegex(guidance.lower(), "playwriter|ego[- ](lite|browser)")
                else:
                    self.assertNotRegex(guidance.lower(), "playwriter|agent-browser")
        run_script("uninstall.sh", self.home, "--skip-external")
        self.assertEqual(json.loads(self.settings.read_text())["skills"], user)
        self.assertTrue(legacy | ego <= self.discovered())
        self.assertEqual({path: path.read_text() for path in original}, original)

    def test_profile_switch_keeps_browser_and_never_requests_a_desktop_relay_on_the_box(self) -> None:
        self.install("--profile", "unattended")
        text = (self.agent / "AGENTS.md").read_text()
        self.assertIn("ego-browser skill", text)
        self.assertNotRegex(text.lower(), "playwriter|agent-browser")
        self.install("--browser", "playwriter")
        self.install()
        text = (self.agent / "AGENTS.md").read_text()
        self.assertIn("agent-browser --session <name> close", text)
        self.assertNotIn("playwriter session", text)
        self.assertIn("ws01 staging", text)
        self.install("--profile", "default")
        self.assertIn("playwriter session new", self.guidance())

    def test_cli_retention_conflicts_fail_before_installing_links(self) -> None:
        for args in [("--keep-playwriter-cli", "--release-playwriter-cli"),
                     ("--browser", "playwriter", "--keep-playwriter-cli"),
                     ("--browser", "playwriter", "--release-playwriter-cli"),
                     ("--browser", "shuttle", "--keep-playwriter-cli"),
                     ("--browser", "shuttle", "--release-playwriter-cli")]:
            with self.subTest(args=args):
                result = run_script("install.sh", self.home, "--skip-external", *args, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("playwriter-cli", result.stderr)
                self.assertFalse((self.home / ".agents").exists())
        self.install("--browser", "playwriter")
        before = self.marker.read_bytes()
        result = run_script("install.sh", self.home, "--skip-external", "--keep-playwriter-cli", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ego-lite", result.stderr)
        self.assertEqual(self.marker.read_bytes(), before)
        self.install("--browser", "ego-lite", "--keep-playwriter-cli")
        self.install("--browser", "shuttle")
        self.assertIs(json.loads(self.marker.read_text())["keep_playwriter_cli"], True, "a switch never drops the hold")

    def test_invalid_selection_fails_before_installing_links(self) -> None:
        for args in [("--browser",), ("--browser", "anything"), ("--browser", "ego-lite", "--browser", "playwriter")]:
            result = run_script("install.sh", self.home, "--skip-external", *args, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("--browser", result.stderr)
            self.assertFalse(self.agent.exists())
        self.agent.mkdir(parents=True)
        self.marker.write_text('{"browser":"invalid"}')
        result = run_script("install.sh", self.home, "--skip-external", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.home / ".agents").exists())
        self.install("--browser", "ego-lite")
        self.assertEqual(json.loads(self.marker.read_text())["browser"], "ego-lite")


if __name__ == "__main__":
    unittest.main()
