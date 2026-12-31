"""Antigravity CLI (agy): the cc-safety-net plugin and the configuration that wires agy to this agent system."""

import contextlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from pi_root import agy, agy_config, external, pins, steps
from pi_root.context import Context
from support.pi import ROOT, path_without_agy, run_script

NO_OVERLAY = {key: value for key, value in os.environ.items() if key != "WEIHUNG_OVERLAY"}


def pinned_safety_net() -> str:
    """The cc-safety-net spec pins.PACKAGES holds, without the npm: prefix."""
    [source] = [entry for entry in pins.PACKAGES if isinstance(entry, str) and entry.startswith("npm:cc-safety-net@")]
    return source.removeprefix("npm:")


PLUGIN = Path(".gemini/config/plugins/cc-safety-net")
HOOKS = Path(".gemini/config/hooks.json")
LEGACY_HOOK = "npx -y cc-safety-net hook --agy-cli"
MAESTRO_HOOK = "npm/node_modules/@weihung1017/maestro/dist/maestro/adapters/agy/stop-hook.js"


class SafetyNetTests(unittest.TestCase):
    # The version the fake installer puts in the plugin's manifest, as the upstream plugin branch would.
    plugin_version: str | None = None

    def fake_installer(self, home: Path, calls: list[list[str]]):
        def run(args: list[str], _home: Path) -> None:
            calls.append(args)
            plugin = home / PLUGIN
            if args[-2:] == ["install", "--agy-cli"]:
                (plugin / ".antigravity-plugin").mkdir(parents=True, exist_ok=True)
                version = self.plugin_version or pinned_safety_net().split("@")[1]
                (plugin / ".antigravity-plugin/plugin.json").write_text(json.dumps({"name": "cc-safety-net", "version": version}))
            elif args[-2:] == ["uninstall", "--agy-cli"] and plugin.exists():
                shutil.rmtree(plugin)
            # Both commands drop a legacy hook-config entry, as cc-safety-net's installer does.
            hooks = home / HOOKS
            if hooks.exists():
                config = json.loads(hooks.read_text())
                before = json.dumps(config)
                for group in config.values():
                    if "PreToolUse" not in group:
                        continue
                    group["PreToolUse"] = [{**entry, "hooks": [hook for hook in entry["hooks"] if hook["command"] != LEGACY_HOOK]}
                                           for entry in group.get("PreToolUse", [])]
                    group["PreToolUse"] = [entry for entry in group["PreToolUse"] if entry["hooks"]]
                if json.dumps(config) != before:
                    hooks.write_text(json.dumps(config, indent=2) + "\n")
        return run

    def test_a_legacy_hook_the_installer_removed_comes_back_on_uninstall(self):
        legacy = {"safety": {"PreToolUse": [{"matcher": "run_command", "hooks": [{"type": "command", "command": LEGACY_HOOK}]}]},
                  "other": {"Stop": [{"type": "command", "command": "other-hook"}]}}
        with tempfile.TemporaryDirectory() as directory:
            home, state = Path(directory), {}
            (home / HOOKS).parent.mkdir(parents=True)
            (home / HOOKS).write_text(json.dumps(legacy))
            self.run_step(home, agy.apply_safety_net, state)
            self.assertNotIn(LEGACY_HOOK, (home / HOOKS).read_text())
            self.run_step(home, agy.restore_safety_net, state)
            self.assertEqual(json.loads((home / HOOKS).read_text()), legacy)
            self.assertFalse([key for key in state if "hooks" in key], state)

    def test_switch_to_unattended_still_restores_the_legacy_hook_after_maestro_is_removed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            ctx = Context(home, {})
            hook = ctx.agent_dir / MAESTRO_HOOK
            hook.parent.mkdir(parents=True)
            hook.touch()
            hooks = home / HOOKS
            hooks.parent.mkdir(parents=True)
            legacy = {"safety": {"PreToolUse": [{"hooks": [{"command": LEGACY_HOOK}]}]}}
            hooks.write_text(json.dumps(legacy))
            with mock.patch.object(agy, "on_path", return_value=True):
                agy_config.apply(ctx)
                self.assertIn("maestro-agy", json.loads(hooks.read_text()))
                self.run_step(home, agy.apply_safety_net, ctx.state)
                ctx.profile = "unattended"
                agy_config.apply(ctx)
                self.run_step(home, agy.apply_safety_net, ctx.state, profile=ctx.profile)
            self.assertEqual(json.loads(hooks.read_text()), legacy)

    def test_legacy_hook_inside_the_users_maestro_group_survives_a_forced_install(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ctx = Context(Path(directory), {}, force=True)
            hooks = ctx.home / HOOKS
            hooks.parent.mkdir(parents=True)
            original = {"maestro-agy": {"PreToolUse": [{"hooks": [{"command": LEGACY_HOOK}]}],
                                        "Stop": [{"command": "user-hook"}]}}
            hooks.write_text(json.dumps(original))
            # The plugin was installed before this machine had Maestro's hook.
            self.run_step(ctx.home, agy.apply_safety_net, ctx.state)
            self.assertNotIn(LEGACY_HOOK, hooks.read_text())
            hook = ctx.agent_dir / MAESTRO_HOOK
            hook.parent.mkdir(parents=True)
            hook.touch()
            with mock.patch.object(agy, "on_path", return_value=True):
                agy_config.apply(ctx)
            self.assertIn("SessionStart", json.loads(hooks.read_text())["maestro-agy"])
            self.run_step(ctx.home, agy.restore_safety_net, ctx.state)
            agy_config.restore(ctx)
            self.assertEqual(json.loads(hooks.read_text()), original)

    # The version the upstream plugin branch reports before install; None when it cannot be read (offline).
    upstream: str | None = "pin"
    # Set to make the fake installer fail, as npx does when the registry is unreachable.
    installer_fails = False

    def run_step(self, home: Path, action, state: dict, *, on_path: bool = True, skip_external: bool = False,
                 profile: str = "default") -> list[list[str]]:
        calls: list[list[str]] = []
        ctx = Context(home, state, skip_external=skip_external, profile=profile)
        installer = self.fake_installer(home, calls)

        def run(args: list[str], _home: Path) -> None:
            if self.installer_fails:
                calls.append(args)
                raise subprocess.CalledProcessError(1, args)
            installer(args, _home)

        upstream = pinned_safety_net().split("@")[1] if self.upstream == "pin" else self.upstream
        self.stderr = io.StringIO()
        with mock.patch.object(external, "run", run), mock.patch.object(agy, "on_path", lambda: on_path), \
                mock.patch.object(agy, "upstream_plugin_version", lambda _home: upstream), contextlib.redirect_stderr(self.stderr):
            action(ctx)
        return calls

    def install_users_plugin(self, home: Path, version: str) -> None:
        manifest = home / PLUGIN / ".antigravity-plugin/plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "cc-safety-net", "version": version}))

    def test_an_upstream_plugin_ahead_of_the_pin_skips_the_installer_and_keeps_the_plugin(self):
        pinned = pinned_safety_net().split("@")[1]
        self.upstream = "9.9.9"
        with tempfile.TemporaryDirectory() as directory:
            home, state = Path(directory), {}
            self.install_users_plugin(home, pinned)
            self.assertEqual(self.run_step(home, agy.apply_safety_net, state), [])
            self.assertEqual(state, {})
            self.assertTrue((home / PLUGIN).is_dir(), "the installed plugin stays")
            warning = self.stderr.getvalue()
            self.assertEqual(len(warning.strip().splitlines()), 1, warning)
            self.assertIn("9.9.9", warning)
            self.assertIn(pinned, warning)

    def test_without_an_installed_plugin_the_skip_says_agy_has_no_guard(self):
        self.upstream = "9.9.9"
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.run_step(Path(directory), agy.apply_safety_net, {}), [])
            self.assertIn("no guard", self.stderr.getvalue())

    def test_an_unreachable_upstream_skips_the_installer_and_keeps_the_plugin(self):
        self.upstream = None
        with tempfile.TemporaryDirectory() as directory:
            home, state = Path(directory), {}
            self.install_users_plugin(home, "2.0.0")
            self.assertEqual(self.run_step(home, agy.apply_safety_net, state), [])
            self.assertTrue((home / PLUGIN).is_dir())
            self.assertIn("could not read", self.stderr.getvalue())

    def test_a_plugin_that_lands_off_the_pin_only_warns(self):
        self.plugin_version = "9.9.9"
        with tempfile.TemporaryDirectory() as directory:
            home, state = Path(directory), {}
            self.assertEqual(len(self.run_step(home, agy.apply_safety_net, state)), 1)
            self.assertTrue((home / PLUGIN).is_dir(), "the guard stays")
            self.assertIs(state["agy_safety_net_preinstalled"], False)
            self.assertIn("9.9.9", self.stderr.getvalue())

    def test_a_failing_installer_warns_and_the_install_goes_on(self):
        self.installer_fails = True
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            self.run_step(home, agy.apply_safety_net, {})
            self.assertIn("installer failed", self.stderr.getvalue())
            self.assertIn("agy has no guard", self.stderr.getvalue())
            self.assertNotIn("kept", self.stderr.getvalue())
            self.install_users_plugin(home, "2.0.0")
            self.run_step(home, agy.apply_safety_net, {})
            self.assertIn("kept the installed plugin 2.0.0", self.stderr.getvalue())
            self.assertNotIn("no guard", self.stderr.getvalue())

    def test_a_failing_uninstaller_says_how_to_remove_the_plugin_by_hand(self):
        self.installer_fails = True
        spec = pinned_safety_net()
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            self.run_step(home, agy.restore_safety_net, {"agy_safety_net_preinstalled": False})
            message = self.stderr.getvalue()
            self.assertIn("left the plugin behind", message)
            self.assertIn(f"npx {spec} uninstall --agy-cli", message)
            self.assertNotIn("next run", message)
            state = {"agy_safety_net_preinstalled": False}
            self.run_step(home, agy.apply_safety_net, state, profile="unattended")
            self.assertIn("the next run tries again", self.stderr.getvalue())
            self.assertIn("agy_safety_net_preinstalled", state, "the record stays for the retry")

    def test_the_whole_install_finishes_whatever_the_upstream_plugin_says(self):
        # pi-pins.py auto installs with `bash scripts/install.sh`; this step must never fail it (tests/pi_fresh_machine.py runs that path).
        for upstream in ("9.9.9", None, "pin"):
            with self.subTest(upstream=upstream), tempfile.TemporaryDirectory() as directory:
                self.upstream, self.plugin_version = upstream, "9.9.9"
                self.run_step(Path(directory), agy.apply_safety_net, {})

    def test_install_adds_the_pinned_plugin_and_uninstall_removes_it(self):
        spec = pinned_safety_net()
        with tempfile.TemporaryDirectory() as directory:
            home, state = Path(directory), {}
            self.assertEqual(self.run_step(home, agy.apply_safety_net, state),
                             [["npx", "-y", spec, "install", "--agy-cli"]])
            self.assertIs(state["agy_safety_net_preinstalled"], False)
            self.assertEqual(self.run_step(home, agy.restore_safety_net, state),
                             [["npx", "-y", spec, "uninstall", "--agy-cli"]])
            self.assertNotIn("agy_safety_net_preinstalled", state)

    def test_a_plugin_the_user_had_before_install_stays_on_uninstall(self):
        with tempfile.TemporaryDirectory() as directory:
            home, state = Path(directory), {}
            (home / ".gemini/config/plugins/cc-safety-net").mkdir(parents=True)
            self.assertEqual(len(self.run_step(home, agy.apply_safety_net, state)), 1)
            self.assertIs(state["agy_safety_net_preinstalled"], True)
            self.assertEqual(self.run_step(home, agy.restore_safety_net, state), [])

    def test_nothing_runs_without_agy_on_path_or_with_skip_external(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            self.assertEqual(self.run_step(home, agy.apply_safety_net, {}, on_path=False), [])
            self.assertEqual(self.run_step(home, agy.apply_safety_net, {}, skip_external=True), [])

    def test_the_unattended_profile_takes_out_a_plugin_install_added(self):
        spec = pinned_safety_net()
        with tempfile.TemporaryDirectory() as directory:
            home, state = Path(directory), {"agy_safety_net_preinstalled": False}
            self.assertEqual(self.run_step(home, agy.apply_safety_net, state, profile="unattended"),
                             [["npx", "-y", spec, "uninstall", "--agy-cli"]])
            self.assertNotIn("agy_safety_net_preinstalled", state)

    def test_the_version_comes_from_the_one_pin(self):
        literals = re.findall(r"cc-safety-net@[\w.]+", "".join(path.read_text() for path in (ROOT / "scripts/pi_root").glob("*.py")))
        self.assertEqual(literals, [pinned_safety_net()])

    def test_install_and_uninstall_run_the_step(self):
        names = [step.name for step in steps.STEPS]
        self.assertIn("agy-safety-net", names)

    def test_the_scheduled_update_sees_agy(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("pi_pins", ROOT / "scripts/pi-pins.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / "agy"
            fake.write_text("#!/bin/sh\n")
            fake.chmod(0o755)
            with mock.patch.dict("os.environ", PATH=f"{directory}:{os.environ['PATH']}"):
                self.assertIn(directory, module.tool_directories())


PI_ADAPTER_SERVERS = {
    "codebase-memory-mcp": {"command": "/home/u/.local/bin/codebase-memory-mcp"},
    "blender": {"description": "Blender", "command": "uvx", "args": ["mcp-for-blender==2.2.1"],
                "env": {"DISABLE_TELEMETRY": "1"}, "lifecycle": "lazy", "requestTimeoutMs": 120000},
    "docs": {"url": "https://example.com/mcp", "auth": "oauth"},
    "sessionflow": {"url": "http://127.0.0.1:8787/mcp", "auth": "bearer", "bearerTokenStore": True},
    "github": {"command": "gh-mcp", "env": {"GITHUB_TOKEN": "${GITHUB_TOKEN}"}},
    "literal-key": {"command": "tool", "env": {"OPENAI_API_KEY": "sk-literal"}},
    "remote-headers": {"url": "https://example.com/other", "headers": {"X-Team": "a"}},
    "muxed": {"socket": "/tmp/mux.sock"},
}
# Literal credentials and pi-resolved values outside the fields pi-mcp-adapter names; none may reach agy's file.
HOSTILE_SERVERS = {
    "query-url": {"url": "https://example.com/mcp?token=SEKRET"},
    "plain-query-url": {"url": "https://example.com/mcp?team=a"},
    "userinfo-url": {"url": "https://user:SEKRET@example.com/mcp"},
    "token-arg": {"command": "tool", "args": ["--token=SEKRET"]},
    "auth-arg": {"command": "tool", "args": ["--header", "Authorization: Bearer SEKRET"]},
    "api-key-arg": {"command": "tool", "args": ["--api-key", "SEKRET"]},
    "query-url-arg": {"command": "tool", "args": ["--endpoint", "https://example.com/feed?sig=SEKRET"]},
    "query-url-env": {"command": "tool", "env": {"FEED": "https://example.com/feed?k=SEKRET"}},
    "pat-env": {"command": "tool", "env": {"GH_PAT": "SEKRET"}},
    "auth-env": {"command": "tool", "env": {"AUTH": "SEKRET"}},
    "stripe-env": {"command": "tool", "env": {"STRIPE_KEY": "SEKRET"}},
    "dsn-env": {"command": "tool", "env": {"DATABASE_URL": "postgres://app:SEKRET@db/app"}},
    "word-env": {"command": "tool", "env": {"MODE": "Bearer SEKRET"}},
    "command-secret-env": {"command": "tool", "env": {"CONFIG": "!op read op://vault/SEKRET"}},
}
PI_ADAPTER_SERVERS |= HOSTILE_SERVERS
AGY_SERVERS = {
    "codebase-memory-mcp": {"command": "/home/u/.local/bin/codebase-memory-mcp", "args": []},
    "blender": {"command": "uvx", "args": ["mcp-for-blender==2.2.1"], "env": {"DISABLE_TELEMETRY": "1"}},
    "docs": {"serverUrl": "https://example.com/mcp"},
}


AGY_RULE_TOKENS = {
    "&", ".claude/skills/", ".gitignore", "AGENTS.md", "CLAUDE.md", "agent-train/*", "ego-browser skill",
    "~/.agents/skills/ego-browser/SKILL.md", "command -v ego-browser", "[ego-browser:skill] end of guide",
    "ego-browser nodejs", "taskSpace", "task.finish({ keep: [] })", "task.handOff()", "takeOverTaskSpace",
    "ast-grep", "browser.md", "clean-architecture.md", "codebase-memory-mcp", "codesign", "dependencies.md", "deployment.md",
    "docker pull", "git check-ignore -v <tracked-file>", "coordinating", "git push --force-with-lease", "go.md",
    "markdown.md", "nohup", "orders-integrator", "presenting.md", "python.md", "rules/", "security", "session-rotation.md",
    "shell.md", "sudo", "system-dialogs.md", "integrating", "ttt skill managing-linear-tasks orders-coordinator", "typescript.md",
    "ui-design.md", "~/.pi/agent/rules/", "mac.md", "git fetch", "origin/<branch>", "git diff --cached --stat", "~/Downloads",
}


class AgyConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.config = self.home / ".gemini/config"
        adapter = self.home / ".pi/agent/mcp-adapter.json"
        adapter.parent.mkdir(parents=True)
        adapter.write_text(json.dumps({"settings": {}, "mcpServers": PI_ADAPTER_SERVERS}))
        environment = mock.patch.dict("os.environ", NO_OVERLAY, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def context(self, state: dict | None = None, **options) -> Context:
        return Context(self.home, state if state is not None else {"anchorloop": "npm:pi-anchorloop@3.12.0"}, **options)

    def run_step(self, action, ctx: Context, *, on_path: bool = True) -> None:
        with mock.patch.object(agy, "on_path", lambda: on_path):
            action(ctx)

    def read(self, name: str):
        path = self.config / name
        return json.loads(path.read_text()) if name.endswith(".json") else path.read_text()

    def install_maestro(self, ctx: Context) -> Path:
        hook = ctx.agent_dir / MAESTRO_HOOK
        hook.parent.mkdir(parents=True)
        hook.touch()
        return hook

    def test_maestro_registers_both_events_beside_user_groups_and_reruns_cleanly(self) -> None:
        ctx = Context(self.home / "pi user's home", {})
        hook = self.install_maestro(ctx)
        path = ctx.home / HOOKS
        path.parent.mkdir(parents=True)
        theirs = {"mine": {"Stop": [{"command": "log-session"}]}}
        path.write_text(json.dumps(theirs))
        self.run_step(agy_config.apply, ctx)
        installed = json.loads(path.read_text())
        group = installed.pop("maestro-agy")
        self.assertEqual(installed, theirs)
        self.assertEqual(set(group), {"Stop", "SessionStart"})
        for entries in group.values():
            [entry] = entries
            self.assertEqual(set(entry), {"command"})
            self.assertEqual(shlex.split(entry["command"]), ["node", str(hook.resolve())])
        before = path.read_bytes(), path.stat().st_mtime_ns, json.dumps(ctx.state)
        self.run_step(agy_config.apply, ctx)
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns, json.dumps(ctx.state)), before)
        self.run_step(agy_config.restore, ctx)
        self.assertEqual(json.loads(path.read_text()), theirs)

    def test_maestro_conflict_needs_force_and_uninstall_restores_the_original_group(self) -> None:
        ctx = self.context()
        self.install_maestro(ctx)
        self.config.mkdir(parents=True)
        path = self.home / HOOKS
        original = {"maestro-agy": {"Stop": [{"command": "before"}]}}
        path.write_text(json.dumps(original))
        with self.assertRaisesRegex(ValueError, "maestro-agy.*--force"):
            self.run_step(agy_config.apply, ctx)
        self.assertEqual(self.read("hooks.json"), original)
        ctx.force = True
        self.run_step(agy_config.apply, ctx)
        installed = self.read("hooks.json")
        edited = {"maestro-agy": {"Stop": [{"command": "edited"}]}, "extra": {"custom": []}}
        path.write_text(json.dumps(edited))
        ctx.force = False
        with self.assertRaisesRegex(ValueError, "maestro-agy.*--force"):
            self.run_step(agy_config.apply, ctx)
        self.assertEqual(self.read("hooks.json"), edited)
        ctx.force = True
        self.run_step(agy_config.apply, ctx)
        self.assertEqual(self.read("hooks.json"), installed | {"extra": edited["extra"]})
        self.run_step(agy_config.restore, ctx)
        self.assertEqual(self.read("hooks.json"), original | {"extra": edited["extra"]})

    def test_uninstall_leaves_a_later_hook_edit_untouched(self) -> None:
        ctx = self.context()
        self.install_maestro(ctx)
        self.run_step(agy_config.apply, ctx)
        edited = '{"maestro-agy": {"Stop": [{"command": "mine"}]}}'
        (self.home / HOOKS).write_text(edited)
        self.run_step(agy_config.restore, ctx)
        self.assertEqual((self.home / HOOKS).read_text(), edited)

    def test_missing_maestro_warns_once_and_does_not_write_hooks(self) -> None:
        ctx = Context(self.home / "no maestro", {})
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.run_step(agy_config.apply, ctx)
        self.assertEqual(len(stderr.getvalue().splitlines()), 1)
        self.assertIn("stop-hook.js", stderr.getvalue())
        self.assertFalse((ctx.home / HOOKS).exists())
        self.assertTrue((ctx.home / agy_config.RULES).is_file())

    def test_disappearing_script_retires_only_our_group_and_reports_what_it_did(self) -> None:
        for hand_edited in (False, True):
            with self.subTest(hand_edited=hand_edited):
                ctx = Context(self.home / str(hand_edited), {})
                hook = self.install_maestro(ctx)
                path = ctx.home / HOOKS
                path.parent.mkdir(parents=True)
                theirs = {"mine": {"Stop": [{"command": "user-hook"}]}}
                path.write_text(json.dumps(theirs))
                self.run_step(agy_config.apply, ctx)
                self.assertIn("maestro-agy", json.loads(path.read_text()))
                hook.unlink()
                if hand_edited:
                    theirs["maestro-agy"] = {"Stop": [{"command": "new-hook"}]}
                    path.write_text(json.dumps(theirs))
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    self.run_step(agy_config.apply, ctx)
                self.assertEqual(json.loads(path.read_text()), theirs)
                self.assertNotIn(agy_config.HOOK_RECORD, ctx.state)
                [warning] = stderr.getvalue().splitlines()
                self.assertIn("stop-hook.js", warning)
                self.assertIn("kept the hand-edited" if hand_edited else "removed the stale", warning)

    def test_bad_hooks_file_skips_only_maestro(self) -> None:
        for i, bad in enumerate(("{ not json", "[]")):
            with self.subTest(bad=bad):
                ctx = Context(self.home / str(i), {})
                self.install_maestro(ctx)
                (ctx.agent_dir / "mcp-adapter.json").write_text(json.dumps({"mcpServers": {"docs": PI_ADAPTER_SERVERS["docs"]}}))
                hooks = ctx.home / HOOKS
                hooks.parent.mkdir(parents=True)
                hooks.write_text(bad)
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    self.run_step(agy_config.apply, ctx)
                [warning] = stderr.getvalue().splitlines()
                self.assertIn(str(hooks), warning)
                self.assertIn("maestro-agy", warning)
                self.assertEqual(hooks.read_text(), bad)
                self.assertNotIn(agy_config.HOOK_RECORD, ctx.state)
                self.assertTrue((hooks.parent / "AGENTS.md").is_file())
                self.assertTrue((hooks.parent / "skills.json").is_file())
                self.assertEqual(json.loads((hooks.parent / "mcp_config.json").read_text()),
                                 {"mcpServers": {"docs": AGY_SERVERS["docs"]}})

    def test_switch_to_unattended_restores_an_empty_hooks_file_even_without_agy(self) -> None:
        ctx = self.context()
        self.install_maestro(ctx)
        self.config.mkdir(parents=True)
        path = self.home / HOOKS
        path.write_text("{}")
        self.run_step(agy_config.apply, ctx)
        self.assertIn("maestro-agy", self.read("hooks.json"))
        ctx.profile = "unattended"
        self.run_step(agy_config.apply, ctx, on_path=False)
        self.assertEqual(self.read("hooks.json"), {})

    def test_no_literal_or_runtime_credential_reaches_agy(self):
        for name, entry in HOSTILE_SERVERS.items():
            with self.subTest(name):
                server, reason = agy_config.agy_server(entry)
                self.assertIsNone(server, reason)
                self.assertTrue(reason)
        self.run_step(agy_config.apply, self.context())
        self.assertNotIn("SEKRET", (self.config / "mcp_config.json").read_text())

    def test_the_rules_keep_the_shared_instructions_and_drop_the_pi_only_ones(self):
        rules = agy_config.rules_text("default")
        self.assertTrue(rules.startswith("<!-- Generated by weihung-basic-agent"), rules[:200])
        self.assertIn("\n# User instructions\n", rules)
        for kept in ("## Git safety", "## User rules", "## Verification and delivery", "## Review",
                     "anchorloop's Review rule", "its anchorloop entry skill"):
            self.assertIn(kept, rules)
        self.assertIsNone(agy_config.PI_ONLY.search(rules), agy_config.PI_ONLY.search(rules))
        self.assertNotIn("## Memory", rules)
        self.assertNotIn("## Model and dispatch", rules)
        for clause in ("A GPT main", "Launch at most", "## AI pretraining", "`pretraining-worker`"):
            with self.subTest(clause=clause):
                self.assertNotIn(clause, rules)
        self.assertLess(len(rules.encode()), agy_config.RULE_FILE_LIMIT)

    def test_permission_and_resume_rules_survive_pi_tool_filtering(self) -> None:
        rules = agy_config.rules_text("default")
        for clause in (
            "Stay in scope",
            "each actor, target, action and environment",
            "the user's latest explicit decision or revocation, never a draft",
            "Ask only for missing permission or user decisions",
            "Honor explicit waits, pending decisions",
            "including whether or how to start",
            "online, ask once immediately in one message with context and a recommendation",
            "Group related questions",
            "explain visibly before asking, not in thinking",
            "block only the affected work",
            "Keep independent authorized work moving",
            "On approval, resume only the granted scope without a nudge",
            "Silence, idle reminders, offline status and denial never grant permission",
        ):
            with self.subTest(clause=clause):
                self.assertIn(clause, rules)
        self.assertNotIn("boss_wait_ask", rules)
        self.assertNotIn("ask_user_question", rules)

    def test_verification_survives_pi_tool_filtering(self) -> None:
        rules = agy_config.rules_text("default")
        self.assertNotIn("Test minimally", rules)
        self.assertIn("smallest check that catches the fault", rules)
        self.assertIn("retest edits and reuse still-valid passes", rules)
        self.assertIn("Keep mandatory gates and slow suites at their scheduled stages", rules)

    def test_the_rules_name_only_known_tools_and_paths(self):
        # Every backticked name the generated rules carry. A name new to the template lands here first: add it only when agy
        # has it too, else drop it through REPLACEMENTS, PI_ONLY or DROPPED_SECTIONS.
        tokens = set(re.findall(r"`([^`\n]+)`", agy_config.rules_text("default")))
        self.assertEqual(tokens, AGY_RULE_TOKENS, sorted(tokens ^ AGY_RULE_TOKENS))

    def test_every_mapping_still_finds_its_pi_text(self):
        template = (ROOT / "pi/AGENTS.md.in").read_text()
        for pi_text, _ in agy_config.REPLACEMENTS:
            self.assertIn(pi_text, template)

    def test_the_overlay_append_is_filtered_the_same_way(self):
        overlay = self.home / "overlay"
        (overlay / "pi").mkdir(parents=True)
        (overlay / "pi/AGENTS.append.md").write_text(
            "## Language\n\nReply in Traditional Chinese.\n\n## MCP tools\n\nFind MCP tools with `mcp({ search })`.\n")
        with mock.patch.dict("os.environ", WEIHUNG_OVERLAY=str(overlay)):
            rules = agy_config.rules_text("default")
        self.assertIn("## Language\n\nReply in Traditional Chinese.", rules)
        self.assertNotIn("## MCP tools", rules)
        self.assertIn("pi/AGENTS.append.md", rules.splitlines()[0])

    def test_install_writes_rules_skills_and_servers_and_uninstall_takes_them_back(self):
        self.config.mkdir(parents=True)
        theirs = {"codebase-memory-mcp": {"command": "/home/u/.local/bin/codebase-memory-mcp", "args": []},
                  "own": {"command": "own-server"}}
        (self.config / "mcp_config.json").write_text(json.dumps({"mcpServers": theirs}))
        ctx = self.context()
        self.run_step(agy_config.apply, ctx)
        self.assertEqual(self.read("AGENTS.md"), agy_config.rules_text("default"))
        self.assertEqual(self.read("skills.json"), {"entries": [
            {"path": str(self.home / ".agents/skills")},
            {"path": str(self.home / ".pi/agent/npm/node_modules/pi-anchorloop/skills")}]})
        self.assertEqual(self.read("mcp_config.json"), {"mcpServers": {"own": theirs["own"]} | AGY_SERVERS})
        self.assertFalse((self.config / "GEMINI.md").exists(), "one global rules file, never both")

        before = {name: (self.config / name).read_bytes() for name in ("AGENTS.md", "skills.json", "mcp_config.json")}
        self.run_step(agy_config.apply, ctx)
        self.assertEqual({name: (self.config / name).read_bytes() for name in before}, before, "a rerun changes nothing")

        self.run_step(agy_config.restore, ctx)
        self.assertFalse((self.config / "AGENTS.md").exists())
        self.assertFalse((self.config / "skills.json").exists())
        self.assertEqual(self.read("mcp_config.json"), {"mcpServers": theirs})

    def test_a_checkout_of_anchorloop_lends_its_own_skills(self):
        checkout = self.home / "anchorloop"
        self.run_step(agy_config.apply, self.context({"anchorloop": str(checkout)}))
        self.assertEqual(self.read("skills.json")["entries"][1], {"path": str(checkout / "skills")})

    def test_a_hand_edited_file_needs_force_and_comes_back_on_uninstall(self):
        ctx = self.context()
        self.run_step(agy_config.apply, ctx)
        rules = self.config / "AGENTS.md"
        rules.write_text("mine\n")
        with self.assertRaisesRegex(ValueError, "--force"):
            self.run_step(agy_config.apply, ctx)
        self.assertEqual(rules.read_text(), "mine\n")
        ctx.force = True
        self.run_step(agy_config.apply, ctx)
        self.assertEqual(rules.read_text(), agy_config.rules_text("default"))
        self.run_step(agy_config.restore, ctx)
        self.assertEqual(rules.read_text(), "mine\n")

    def test_a_hand_edited_server_needs_force(self):
        ctx = self.context()
        self.run_step(agy_config.apply, ctx)
        path = self.config / "mcp_config.json"
        edited = json.loads(path.read_text())
        edited["mcpServers"]["blender"]["disabled"] = True
        path.write_text(json.dumps(edited))
        with self.assertRaisesRegex(ValueError, "blender"):
            self.run_step(agy_config.apply, ctx)
        ctx.force = True
        self.run_step(agy_config.apply, ctx)
        self.assertEqual(self.read("mcp_config.json")["mcpServers"]["blender"], AGY_SERVERS["blender"])

    def test_without_agy_nothing_is_written_and_the_unattended_profile_takes_it_out(self):
        self.run_step(agy_config.apply, self.context(), on_path=False)
        self.assertFalse(self.config.exists())
        state = {"anchorloop": "npm:pi-anchorloop@3.12.0"}
        self.run_step(agy_config.apply, self.context(state))
        self.run_step(agy_config.apply, self.context(state, profile="unattended"))
        self.assertFalse((self.config / "AGENTS.md").exists())
        self.assertFalse((self.config / "skills.json").exists())
        self.assertFalse(self.read("mcp_config.json") if (self.config / "mcp_config.json").exists() else {})

    def test_uninstall_removes_the_folders_install_created_and_keeps_existing_ones(self):
        ctx = self.context()
        self.run_step(agy_config.apply, ctx)
        self.run_step(agy_config.restore, ctx)
        self.assertFalse((self.home / ".gemini").exists())
        self.config.mkdir(parents=True)
        ctx = self.context()
        self.run_step(agy_config.apply, ctx)
        self.run_step(agy_config.restore, ctx)
        self.assertTrue(self.config.is_dir())

    def test_a_corrupt_mcp_config_does_not_stop_the_rest_of_uninstall(self):
        ctx = self.context()
        self.run_step(agy_config.apply, ctx)
        (self.config / "mcp_config.json").write_text("{")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.run_step(agy_config.restore, ctx)
        self.assertIn("mcp_config.json", stderr.getvalue())
        self.assertFalse((self.config / "AGENTS.md").exists())
        self.assertFalse((self.config / "skills.json").exists())
        self.assertEqual((self.config / "mcp_config.json").read_text(), "{")

    def test_switching_to_unattended_takes_the_files_out_even_without_agy(self):
        state = {"anchorloop": "npm:pi-anchorloop@3.12.0"}
        self.run_step(agy_config.apply, self.context(state))
        self.run_step(agy_config.apply, self.context(state, profile="unattended"), on_path=False)
        self.assertFalse((self.config / "AGENTS.md").exists())
        self.assertFalse((self.config / "skills.json").exists())

    def test_the_test_path_without_agy_keeps_the_other_tools_beside_it(self):
        tools = self.home / "tools"
        tools.mkdir()
        for name in ("agy", "python-tool"):
            (tools / name).write_text("#!/bin/sh\n")
            (tools / name).chmod(0o755)
        with mock.patch.dict("os.environ", PATH=f"{tools}:/usr/bin:/bin"):
            path = path_without_agy()
        self.assertIsNone(shutil.which("agy", path=path))
        self.assertTrue(shutil.which("python-tool", path=path))
        result = subprocess.run(["bash", "-c", f'source "{ROOT}/tests/support/no-agy.sh"; command -v agy || true; command -v python-tool'],
                                env={**os.environ, "PATH": f"{tools}:/usr/bin:/bin"}, capture_output=True, text=True, check=True)
        self.assertEqual([Path(line).name for line in result.stdout.split()], ["python-tool"])

    def test_install_and_uninstall_succeed_quietly_without_agy(self):
        self.install_maestro(self.context())
        env = {"PATH": path_without_agy()}
        for script, *options in (("install.sh", "--no-overlay"), ("uninstall.sh",)):
            result = run_script(script, self.home, "--skip-external", *options, env=env, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertLessEqual(len([line for line in result.stderr.splitlines() if "agy" in line.lower()]), 1, result.stderr)
            self.assertFalse((self.home / ".gemini").exists(), script)

    def test_the_installer_runs_the_step_and_uninstall_restores(self):
        bin_dir = self.home / "bin"
        bin_dir.mkdir()
        (bin_dir / "agy").write_text("#!/bin/sh\nexit 0\n")
        (bin_dir / "agy").chmod(0o755)
        self.install_maestro(self.context())
        env = {"PATH": f"{bin_dir}:{os.environ['PATH']}"}
        run_script("install.sh", self.home, "--skip-external", "--no-overlay", env=env)
        self.assertTrue((self.config / "AGENTS.md").is_file())
        self.assertIn("codebase-memory-mcp", self.read("mcp_config.json")["mcpServers"])
        self.assertIn("maestro-agy", self.read("hooks.json"))
        run_script("uninstall.sh", self.home, "--skip-external", env=env)
        self.assertFalse((self.home / HOOKS).exists())
        self.assertFalse((self.config / "AGENTS.md").exists())
        self.assertFalse((self.config / "skills.json").exists())


if __name__ == "__main__":
    unittest.main()
