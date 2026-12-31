"""The small managed settings: mcp-adapter and pi's built-in MCP."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import hashlib

from pi_root import configs
from support.pi import ROOT, expected_host_models, run_script


class ConfigTests(unittest.TestCase):
    def test_mcp_config_is_the_adapter_file_and_leaves_pi_mcp_json_alone(self):
        with tempfile.TemporaryDirectory() as directory:
            agent = Path(directory) / ".pi/agent"
            agent.mkdir(parents=True)
            self.assertEqual(configs.mcp_config_path(agent), agent / "mcp-adapter.json")
            (agent / "mcp.json").write_text('{"mcpServers": {"user": {}}}')
            self.assertEqual(configs.mcp_config_path(agent), agent / "mcp-adapter.json")
            self.assertEqual((agent / "mcp.json").read_text(), '{"mcpServers": {"user": {}}}')
            self.assertFalse((agent / "mcp-adapter.json").exists())

    def test_builtin_mcp_is_disabled_for_the_adapter_and_restored(self):
        for before in (None, ["extra.ts"], ["-builtin:mcp"]):
            with self.subTest(before=before), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                agent = home / ".pi/agent"
                agent.mkdir(parents=True)
                settings = agent / "settings.json"
                settings.write_text(json.dumps({} if before is None else {"extensions": before}))
                run_script("install.sh", home, "--skip-external")
                installed = json.loads(settings.read_text())["extensions"]
                self.assertEqual(installed.count("-builtin:mcp"), 1, installed)
                self.assertEqual([item for item in installed if item != "-builtin:mcp"], [item for item in before or [] if item != "-builtin:mcp"])
                run_script("install.sh", home, "--skip-external")
                self.assertEqual(json.loads(settings.read_text())["extensions"], installed)
                run_script("uninstall.sh", home, "--skip-external")
                self.assertEqual(json.loads(settings.read_text()).get("extensions"), before)

    def test_retired_computer_use_config_gets_back_what_an_earlier_install_replaced(self):
        # (file before the earlier install, or None when it had none)
        for before in (None, {"browser_use": False}, {"headless": False, "cursor_overlay": True}):
            with self.subTest(before=before), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                agent = home / ".pi/agent"
                path = agent / "extensions/pi-computer-use.json"
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps({**(before or {}), "headless": True}))
                marker = agent / ".weihung-agent-root.json"
                marker.write_text(json.dumps({
                    "previous_computer_use": {"headless": (before or {}).get("headless")},
                    "previous_computer_use_present": ["headless"] if before and "headless" in before else [],
                    "installed_computer_use": {"headless": True},
                    "previous_computer_use_file_present": before is not None}))
                run_script("install.sh", home, "--skip-external", "--force")
                if before is None:
                    self.assertFalse(path.exists())
                else:
                    self.assertEqual(json.loads(path.read_text()), before)
                self.assertFalse([key for key in json.loads(marker.read_text()) if "computer_use" in key])
                run_script("install.sh", home, "--skip-external")
                self.assertEqual(path.exists(), before is not None, "a later install leaves the file alone")

    def test_retired_install_telemetry_setting_gets_back_what_an_earlier_install_replaced(self):
        # (settings before the earlier install, value now, expected after install)
        cases = (({}, False, None), ({"enableInstallTelemetry": True}, False, True), ({}, True, True))
        for before, current, expected in cases:
            with self.subTest(before=before, current=current), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                agent = home / ".pi/agent"
                agent.mkdir(parents=True)
                settings = agent / "settings.json"
                settings.write_text(json.dumps({"enableInstallTelemetry": current}))
                (agent / ".weihung-agent-root.json").write_text(json.dumps({
                    "previous_ui_settings": {"enableInstallTelemetry": before.get("enableInstallTelemetry")},
                    "previous_ui_settings_present": list(before),
                    "installed_ui_settings": {"enableInstallTelemetry": False}}))
                run_script("install.sh", home, "--skip-external", "--force")
                self.assertEqual(json.loads(settings.read_text()).get("enableInstallTelemetry"), expected)

    def test_a_fresh_install_writes_no_computer_use_config(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            run_script("install.sh", home, "--skip-external")
            self.assertFalse((home / ".pi/agent/extensions/pi-computer-use.json").exists())
            self.assertTrue((home / ".agents/skills/agent-desktop").is_symlink())

    def test_research_hub_is_not_registered_and_an_earlier_install_entry_is_retired(self):
        earlier = {"command": "npx", "args": ["-y", "thesis-toolkit@0.1.3", "mcp", "research-hub"]}
        user_entry = {"command": "my-research-hub"}
        edited = {"command": "edited-research-hub"}
        # (entry the earlier install replaced, entry in the file now, entry expected after install and after uninstall)
        cases = ((None, None, None), (None, earlier, None), (user_entry, earlier, user_entry), (None, edited, edited))
        for previous, current, expected in cases:
            with self.subTest(previous=previous, current=current), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                agent = home / ".pi/agent"
                agent.mkdir(parents=True)
                path = agent / "mcp-adapter.json"
                if current is not None:
                    path.write_text(json.dumps({"mcpServers": {configs.RESEARCH_HUB: current}}))
                    (agent / ".weihung-agent-root.json").write_text(json.dumps(
                        {"installed_research_hub_server": earlier, "previous_research_hub_server": previous}))
                run_script("install.sh", home, "--skip-external", "--force")
                self.assertEqual(json.loads(path.read_text())["mcpServers"].get(configs.RESEARCH_HUB), expected)
                marker = json.loads((agent / ".weihung-agent-root.json").read_text())
                self.assertFalse({"installed_research_hub_server", "previous_research_hub_server"} & set(marker), marker)
                run_script("uninstall.sh", home, "--skip-external")
                restored = json.loads(path.read_text()).get("mcpServers", {}) if path.exists() else {}
                self.assertEqual(restored.get(configs.RESEARCH_HUB), expected)

    def test_uninstall_after_an_install_that_registered_research_hub_restores_the_user_entry(self):
        earlier = {"command": "npx", "args": ["-y", "thesis-toolkit@0.1.3", "mcp", "research-hub"]}
        user_entry = {"command": "my-research-hub"}
        for previous in (None, user_entry):
            with self.subTest(previous=previous), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                agent = home / ".pi/agent"
                agent.mkdir(parents=True)
                path = agent / "mcp-adapter.json"
                path.write_text(json.dumps({"mcpServers": {configs.RESEARCH_HUB: earlier, "other": {"command": "x"}}}))
                (agent / ".weihung-agent-root.json").write_text(json.dumps(
                    {"installed_research_hub_server": earlier, "previous_research_hub_server": previous}))
                run_script("uninstall.sh", home, "--skip-external")
                self.assertEqual(json.loads(path.read_text())["mcpServers"].get(configs.RESEARCH_HUB), previous)



class DefaultModelTests(unittest.TestCase):
    def test_install_fills_or_moves_its_own_default_and_keeps_the_users_choice(self) -> None:
        old = {"defaultProvider": "claude-bridge", "defaultModel": "claude-opus-5-5"}
        mine = {"defaultProvider": "openai-codex", "defaultModel": "gpt-6.3-astra"}
        cases = (({}, {}, configs.DEFAULT_MODEL, {}),
                 (configs.DEFAULT_MODEL, {}, configs.DEFAULT_MODEL, configs.DEFAULT_MODEL),
                 (old, {"installed_default_model": old, "previous_default_model": {}}, configs.DEFAULT_MODEL, {}),
                 (old, {}, old, old),
                 (mine, {"installed_default_model": old, "previous_default_model": {}}, mine, mine))
        for before, state, installed, restored in cases:
            with self.subTest(before=before, state=state), tempfile.TemporaryDirectory() as directory:
                ctx = configs.Context(Path(directory), deepcopy(state))
                ctx.agent_dir.mkdir(parents=True)
                ctx.settings_path.write_text(json.dumps({**before, "other": 1}))
                for _ in range(2):
                    configs.apply_default_model(ctx)
                    self.assertEqual(json.loads(ctx.settings_path.read_text()), {**installed, "other": 1})
                configs.restore_default_model(ctx)
                self.assertEqual(json.loads(ctx.settings_path.read_text()), {**restored, "other": 1})


class EnabledModelsTests(unittest.TestCase):
    def test_install_adds_missing_routed_models_only_to_an_existing_list(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ctx = configs.Context(Path(directory), {})
            ctx.agent_dir.mkdir(parents=True)
            ctx.settings_path.write_text(json.dumps({"other": 1}))
            configs.apply_enabled_models(ctx)
            self.assertEqual(json.loads(ctx.settings_path.read_text()), {"other": 1})

            mine = ["user/model", "claude-bridge/claude-opus-5-6"]
            ctx.settings_path.write_text(json.dumps({"enabledModels": mine}))
            for _ in range(2):
                configs.apply_enabled_models(ctx)
            enabled = json.loads(ctx.settings_path.read_text())["enabledModels"]
            self.assertEqual(enabled[:2], mine)
            self.assertEqual(enabled[2:], [m for m in configs.installed_model_ids(ctx) if m not in mine])
            self.assertIn("openai-codex/gpt-6.3-astra", enabled)
            self.assertIn("claude-bridge/claude-sonnet-5-6", enabled)
            configs.restore_enabled_models(ctx)
            self.assertEqual(json.loads(ctx.settings_path.read_text())["enabledModels"], mine)


class CompactionTests(unittest.TestCase):
    astra = "openai-codex/gpt-6.3-astra"
    opus = "claude-bridge/claude-opus-5-6"
    expected = {
        opus: {"reserveTokens": 600_000},
        "claude-bridge/claude-opus-5-5": {"reserveTokens": 600_000},
        "claude-bridge/claude-sonnet-5-6": {"reserveTokens": 600_000},
        "claude-bridge/claude-sonnet-5-5": {"reserveTokens": 600_000},
        astra: {"reserveTokens": 27_200},
        "openai/gpt-6.3-astra": {"reserveTokens": 27_200},
        "openai-codex/gpt-6.2-sol": {"reserveTokens": 50_000},
        "claude-bridge/claude-haiku-5-5": {"reserveTokens": 600_000},
        "claude-bridge/claude-fable-5-2": {"reserveTokens": 600_000},
        "openai/gpt-6.2-sol": {"reserveTokens": 27_200},
    }
    rules = {"idleDefault": {"percent": 60, "maxTokens": 300_000, "minWindow": 100_000}, "nativeDefault": {"percent": 90, "maxTokens": 400_000}}

    def setUp(self) -> None:
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.ctx = configs.Context(Path(home.name), {})
        self.ctx.agent_dir.mkdir(parents=True)
        self.path = self.ctx.settings_path

    def test_codex_uses_the_lower_of_90_percent_and_the_explicit_limit(self) -> None:
        rule = {"contextWindow": 272_001, "idleTokens": 200_000, "nativeTokens": "codex"}
        for limit, reserve in ((230_000, 42_001), (250_000, 27_201)):
            policy = {**self.rules, "models": {self.astra: {**rule, "autoCompactTokenLimit": limit}}}
            self.assertEqual(configs.compaction_overrides(policy), {self.astra: {"reserveTokens": reserve}})

    def test_a_row_with_only_a_window_takes_both_thresholds_from_the_rules(self) -> None:
        for window, reserve in ((200_000, 20_000), (272_001, 27_201), (1_000_000, 600_000)):
            policy = {**self.rules, "models": {self.astra: {"contextWindow": window}}}
            self.assertEqual(configs.compaction_overrides(policy), {self.astra: {"reserveTokens": reserve}})
        policy = {**self.rules, "nativeDefault": {"percent": 50, "maxTokens": 900_000},
                  "idleDefault": {"percent": 40, "maxTokens": 300_000, "minWindow": 100_000}, "models": {self.astra: {"contextWindow": 200_000}}}
        self.assertEqual(configs.compaction_overrides(policy), {self.astra: {"reserveTokens": 100_000}})

    def test_a_missing_idle_threshold_follows_the_rule_and_null_disables_it(self) -> None:
        # The rule's 163,200 must stay below an explicit native threshold; null has nothing to compare.
        rule: dict[str, object] = {"contextWindow": 272_000, "nativeTokens": 150_000}
        policy = {**self.rules, "models": {self.astra: rule}}
        with self.assertRaises(ValueError):
            configs.compaction_overrides(policy)
        rule["idleTokens"] = None
        self.assertEqual(configs.compaction_overrides(policy), {self.astra: {"reserveTokens": 122_000}})

    def test_a_window_below_the_minimum_gets_no_idle_threshold_from_the_rule(self) -> None:
        # 60% of the window would exceed this native threshold, so the row is valid only without an idle rule.
        for window, valid in ((99_999, True), (100_000, False)):
            policy = {**self.rules, "models": {self.astra: {"contextWindow": window, "nativeTokens": 50_000}}}
            if valid:
                self.assertEqual(configs.compaction_overrides(policy), {self.astra: {"reserveTokens": window - 50_000}})
            else:
                with self.assertRaises(ValueError):
                    configs.compaction_overrides(policy)
        with self.assertRaises(ValueError):
            configs.compaction_overrides({**self.rules, "idleDefault": {"percent": 60, "maxTokens": 300_000},
                                          "models": {self.astra: {"contextWindow": 200_000}}})

    def test_invalid_policy_fails_before_writing_settings(self) -> None:
        rule = {"contextWindow": 272_000, "idleTokens": 200_000, "nativeTokens": "codex"}
        for key, change in (("astra", {}), ("openai/*", {}), (self.astra, {"idleTokens": False}),
                            (self.astra, {"idleTokens": 244_800}), (self.astra, {"nativeTokens": 272_000}),
                            (self.astra, {"nativeTokens": None}), (self.astra, {"contextWindow": 2 ** 53}),
                            (self.astra, {"idleTokens": 0}), (self.astra, {"autoCompactTokenLimit": 199_999}),
                            (self.astra, {"idleTokens": 100.5})):
            with self.subTest(key=key, change=change), self.assertRaises(ValueError):
                configs.compaction_overrides({**self.rules, "models": {key: {**rule, **change}}})
        for name in self.rules:
            for bad in (None, {}, {"percent": 0, "maxTokens": 1}, {"percent": 100, "maxTokens": 1},
                        {"percent": 60, "maxTokens": 0}):
                with self.subTest(name=name, bad=bad), self.assertRaises(ValueError):
                    configs.compaction_overrides({**self.rules, name: bad, "models": {self.astra: rule}})

    def test_exact_reserves_only_and_clean_uninstall(self) -> None:
        configs.apply_compaction(self.ctx)
        self.assertEqual(json.loads(self.path.read_text()), {"compaction": {"modelOverrides": self.expected}})
        configs.restore_compaction(self.ctx)
        self.assertEqual(json.loads(self.path.read_text()), {})

    def test_only_reserve_is_managed_even_after_user_edits(self) -> None:
        before = {"enabled": False, "reserveTokens": 123, "keepRecentTokens": 987,
                  "modelOverrides": {self.opus: {"keepRecentTokens": 4321}, self.astra: {"keepRecentTokens": 40},
                                     "other/model": {"reserveTokens": 99}}}
        self.path.write_text(json.dumps({"compaction": before}))
        configs.apply_compaction(self.ctx)
        installed = json.loads(self.path.read_text())["compaction"]
        expected = deepcopy(before)
        for key, override in self.expected.items():
            expected["modelOverrides"].setdefault(key, {}).update(override)
        self.assertEqual(installed, expected)
        configs.apply_compaction(self.ctx)
        self.assertEqual(json.loads(self.path.read_text())["compaction"], installed)
        installed["modelOverrides"][self.astra]["keepRecentTokens"] = 41
        installed["modelOverrides"][self.opus]["reserveTokens"] = 42
        self.path.write_text(json.dumps({"compaction": installed}))
        configs.restore_compaction(self.ctx)
        before["modelOverrides"][self.astra]["keepRecentTokens"] = 41
        before["modelOverrides"][self.opus]["reserveTokens"] = 42
        self.assertEqual(json.loads(self.path.read_text())["compaction"], before)

    def test_reinstall_releases_retired_models_without_losing_user_fields(self) -> None:
        self.path.write_text(json.dumps({"compaction": {"modelOverrides": {self.astra: {"keepRecentTokens": 42}}}}))
        configs.apply_compaction(self.ctx)
        with patch.object(configs, "COMPACTION_OVERRIDES", {self.opus: self.expected[self.opus]}):
            configs.apply_compaction(self.ctx)
        remaining = json.loads(self.path.read_text())["compaction"]["modelOverrides"]
        self.assertEqual(remaining, {self.opus: self.expected[self.opus], self.astra: {"keepRecentTokens": 42}})

    def test_upgrade_from_claude_only_marker_restores_newly_managed_user_values(self) -> None:
        opus = "claude-bridge/claude-opus-5-5"  # the model that marker version managed
        # Old markers recorded every model, including user-owned entries the installer never managed.
        previous = {opus: {"keepRecentTokens": 10}, self.astra: {"reserveTokens": 100}}
        legacy = {**previous, opus: self.expected[opus]}
        self.ctx.state.update(previous_compaction_present=True, previous_compaction_overrides=previous,
                              installed_compaction_overrides=legacy)
        current = {**legacy, self.astra: {"reserveTokens": 101, "keepRecentTokens": 42}}
        self.path.write_text(json.dumps({"compaction": {"modelOverrides": current}}))
        with self.assertRaisesRegex(ValueError, "reserveTokens"):
            configs.apply_compaction(self.ctx)
        self.ctx.force = True
        configs.apply_compaction(self.ctx)
        self.ctx.force = False
        configs.apply_compaction(self.ctx)
        installed = json.loads(self.path.read_text())["compaction"]["modelOverrides"]
        self.assertEqual(installed[opus], {"keepRecentTokens": 10, "reserveTokens": 600_000})
        self.assertEqual(installed[self.astra], {"keepRecentTokens": 42, "reserveTokens": 27_200})
        configs.restore_compaction(self.ctx)
        self.assertEqual(json.loads(self.path.read_text())["compaction"]["modelOverrides"],
                         {**previous, self.astra: current[self.astra]})


class HerdrModelsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repo_models = json.loads((ROOT / "pi/herdr-agents-models.json").read_text())
        self.unattended_models = json.loads((ROOT / "pi/herdr-agents-models.unattended.json").read_text())
        self.host_models = deepcopy(self.unattended_models)
        self.host_models["agents"]["reviewer"] = ["user/two", "user/one"]
        self.host_models["agents"]["worker"] = "openai-codex/gpt-6.2-astra"
        self.host_models["tasks"]["coding"] = ["openai-codex/gpt-6.2-astra"]

    def test_managed_sonnet_routes_upgrade_on_both_profiles(self) -> None:
        old = "claude-bridge/claude-sonnet-5-5"
        new = "claude-bridge/claude-sonnet-5-6"
        for profile, suffix in (("default", ""), ("unattended", ".unattended")):
            with self.subTest(profile=profile):
                root = self.copy_checkout()
                home = root.parent / "home"
                install = str(root / "scripts/install.sh")
                source = root / f"pi/herdr-agents-models{suffix}.json"
                current = source.read_text()
                models = json.loads(current)
                self.assertNotIn(old, current)
                sol = "openai-codex/gpt-6.2-sol"
                astra = "openai-codex/gpt-6.3-astra"
                opus = "claude-bridge/claude-opus-5-6"
                agents, tasks = models["agents"], models["tasks"]
                with self.subTest(route="implementation"):
                    self.assertEqual(agents["worker"], astra if profile == "default" else sol)
                    self.assertEqual(tasks["coding"], [new, astra] if profile == "default" else [sol])
                with self.subTest(route="documents"):
                    self.assertEqual(tasks["docs"], [new, sol])
                    for role in ("writer", "reader"):
                        self.assertEqual(agents[role], sol if profile == "default" else "claude-bridge/claude-haiku-5-5")
                for role in ("planner", "reviewer", "adversarial-reviewer"):
                    self.assertEqual(agents[role], opus)
                for task in ("architecture", "review", "complex-coding"):
                    self.assertEqual(tasks[task], [opus])
                for role in ("scout", "visual-tester"):
                    self.assertEqual(models["agents"][role], new)
                for task in ("recon", "qa"):
                    self.assertEqual(models["tasks"][task], [new])
                source.write_text(current.replace(new, old))
                run_script(install, home, "--skip-external", "--no-overlay", "--profile", profile)
                config = home / ".pi/agent/herdr-agents/config.json"
                self.assertIn(old, config.read_text())
                source.write_text(current)
                run_script(install, home, "--skip-external")
                self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(models))
                instructions = (home / ".pi/agent/AGENTS.md").read_text()
                self.assertIn("`pretraining-worker`", instructions)
                self.assertIn("It runs on Astra (`openai-codex/gpt-6.3-astra`) only", instructions)
                dispatch = instructions.split("## Model and dispatch\n", 1)[1].split("\n## ", 1)[0]
                self.assertIn("`task:docs` for technical documentation", dispatch)
                self.assertIn("document audits", dispatch)
                self.assertIn("directed edits", dispatch)
                self.assertIn("task:complex-coding", dispatch)
                if profile == "default":
                    self.assertIn("`task:coding` for spec-led implementation, UI fixes and their tests", dispatch)
                    self.assertIn("general coding, scripts, data and tests", dispatch)
                    self.assertIn("prose, translation and polish", dispatch)

    def test_models_follow_the_repository_file_and_uninstall_restores_the_previous_value(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".pi/agent/herdr-agents/config.json"
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({"models": {"default": "user/model"}, "other": True}))
            run_script("install.sh", home, "--skip-external", "--force")
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(self.repo_models))
            run_script("install.sh", home, "--skip-external")
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(self.repo_models))
            run_script("uninstall.sh", home, "--skip-external")
            self.assertEqual(json.loads(config.read_text()), {"models": {"default": "user/model"}, "other": True})

    def test_a_fresh_config_gets_the_status_section_the_subagent_host_requires(self):
        # weihung-agent-root#1: a config.json without `status` stopped pi-herdr-agents from loading; pi-straw-boss's host reads the same file.
        user_status = {"enabled": False}
        for before in (None, {"other": True}, {"status": user_status}):
            with self.subTest(before=before), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                config = home / ".pi/agent/herdr-agents/config.json"
                if before is not None:
                    config.parent.mkdir(parents=True)
                    config.write_text(json.dumps(before))
                run_script("install.sh", home, "--skip-external")
                installed = json.loads(config.read_text())
                self.assertEqual(installed["status"], user_status if before and "status" in before else configs.HERDR_STATUS)
                run_script("install.sh", home, "--skip-external")
                self.assertEqual(json.loads(config.read_text()), installed)
                run_script("uninstall.sh", home, "--skip-external")
                self.assertEqual(json.loads(config.read_text()) if config.exists() else None, before)

    def test_a_hand_edit_since_install_stops_the_next_install(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            run_script("install.sh", home, "--skip-external")
            config = home / ".pi/agent/herdr-agents/config.json"
            edited = json.loads(config.read_text())
            edited["models"]["agents"]["reviewer"] = "user/edited"
            config.write_text(json.dumps(edited))
            failed = run_script("install.sh", home, "--skip-external", check=False)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("herdr-agents-models.json", failed.stderr)
            self.assertEqual(json.loads(config.read_text())["models"]["agents"]["reviewer"], "user/edited")
            run_script("install.sh", home, "--skip-external", "--force")
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(self.repo_models))

    def test_models_file_is_remembered_and_does_not_allow_hand_edits(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".pi/agent/herdr-agents/config.json"
            source = home / "host models.json"
            source.write_text(json.dumps(self.host_models))
            run_script("install.sh", home, "--skip-external", "--profile", "unattended", "--models-file", str(source))
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(self.host_models))
            run_script("install.sh", home, "--skip-external")
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(self.host_models))

            updated = deepcopy(self.host_models)
            updated["agents"]["reviewer"] = "user/updated"
            source.write_text(json.dumps(updated))
            run_script("install.sh", home, "--skip-external")
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(updated), "a bare install re-reads the file")

            edited = json.loads(config.read_text())
            edited["models"]["agents"]["reviewer"] = "user/edited"
            config.write_text(json.dumps(edited))
            failed = run_script("install.sh", home, "--skip-external", check=False)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn(str(source), failed.stderr)
            self.assertIn("differs from", failed.stderr)
            self.assertEqual(json.loads(config.read_text()), edited)
            refused = run_script("install.sh", home, "--skip-external", "--no-models-file", check=False)
            self.assertNotEqual(refused.returncode, 0, "clearing the override does not bypass edit detection")
            run_script("install.sh", home, "--skip-external", "--force")
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(updated), "a refused clear keeps the remembered path")

    def test_a_role_fallback_array_is_written_as_the_hosts_ordered_list(self) -> None:
        # weihung-basic-agent#6: the subagent host reads models.agents.<role> as an ordered comma-separated fallback list.
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".pi/agent/herdr-agents/config.json"
            source = home / "host models.json"
            fallback = deepcopy(self.host_models)
            fallback["agents"]["scout"] = ["openai-codex/gpt-6.2-sol", "claude-bridge/claude-sonnet-5-6"]
            source.write_text(json.dumps(fallback))
            run_script("install.sh", home, "--skip-external", "--models-file", str(source))
            written = json.loads(config.read_text())["models"]
            self.assertEqual(written["agents"]["scout"], "openai-codex/gpt-6.2-sol, claude-bridge/claude-sonnet-5-6")
            self.assertEqual(written["agents"]["worker"], self.host_models["agents"]["worker"], "a single ID stays as it is")
            run_script("install.sh", home, "--skip-external")
            self.assertEqual(json.loads(config.read_text())["models"], written, "a rerun does not read the joined list as a hand edit")

    def test_models_file_switch_clear_and_restore(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".pi/agent/herdr-agents/config.json"
            config.parent.mkdir(parents=True)
            before = {"models": {"default": "user/model"}, "other": True}
            config.write_text(json.dumps(before))
            first = home / "first.json"
            first.write_text(json.dumps(self.host_models))
            second = home / "second.json"
            second_models = deepcopy(self.host_models)
            second_models["tasks"]["coding"].append("openrouter/vendor/model:free")
            second.write_text(json.dumps(second_models))

            run_script("install.sh", home, "--skip-external", "--profile", "unattended", "--force")
            run_script("install.sh", home, "--skip-external", "--models-file", str(first))
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(self.host_models))
            run_script("install.sh", home, "--skip-external", "--models-file", str(second))
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(second_models))
            second.unlink()
            failed = run_script("install.sh", home, "--skip-external", check=False)
            self.assertNotEqual(failed.returncode, 0, "missing remembered files must not fall back silently")
            self.assertIn(str(second), failed.stderr)
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(second_models))
            run_script("install.sh", home, "--skip-external", "--no-models-file")
            run_script("install.sh", home, "--skip-external")
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(self.unattended_models))

            run_script("install.sh", home, "--skip-external", "--models-file", str(first))
            first.unlink()
            run_script("uninstall.sh", home, "--skip-external")
            self.assertEqual(json.loads(config.read_text()), before)

    def copy_checkout(self) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return shutil.copytree(ROOT, Path(directory.name).resolve() / "basic", symlinks=True,
                               ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__"))

    def test_shared_role_fallbacks_follow_the_remembered_profile(self) -> None:
        root = self.copy_checkout()
        home = root.parent / "home"
        install = str(root / "scripts/install.sh")
        source = root / "pi/herdr-agents-models.unattended.json"
        models = self.unattended_models
        models["agents"]["worker"] = ["user/two", "user/one"]
        source.write_text(json.dumps(models))
        run_script(install, home, "--skip-external", "--no-overlay", "--profile", "unattended")
        config = home / ".pi/agent/herdr-agents/config.json"
        self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(models))
        models["agents"]["worker"] = []
        source.write_text(json.dumps(models))
        rules = home / ".pi/agent/rules"
        rules.unlink()
        failed = run_script(install, home, "--skip-external", "--no-overlay", check=False)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn(f"{source}: agents.worker", failed.stderr)
        self.assertFalse(rules.is_symlink(), "preflight must stop before restoring links")

    def test_shared_role_fallbacks_are_checked_before_install_writes(self) -> None:
        cases = (
            ("default", [], "must be a model ID or a nonempty array"),
            ("unattended", ["user/one", "user/one"], "contains duplicate model IDs"),
            ("default", ["user/one", "user/*"], "[1] must be an exact provider/model ID"),
            ("unattended", ["user/one", None], "[1] must be an exact provider/model ID"),
        )
        for profile, candidates, message in cases:
            with self.subTest(profile=profile, candidates=candidates):
                root = self.copy_checkout()
                home = root.parent / "home"
                name = "herdr-agents-models.unattended.json" if profile == "unattended" else "herdr-agents-models.json"
                source = root / "pi" / name
                models = json.loads(source.read_text())
                models["agents"]["worker"] = candidates
                source.write_text(json.dumps(models))
                args = ["--skip-external", "--no-overlay", "--profile", profile]
                shell = run_script(str(root / "scripts/install.sh"), home, *args, check=False)
                direct = subprocess.run([sys.executable, str(root / "scripts/pi-target.py"), "install", "--home", str(home), *args],
                                        capture_output=True, text=True)
                for failed in (shell, direct):
                    self.assertNotEqual(failed.returncode, 0)
                    self.assertIn(f"{source}: agents.worker", failed.stderr)
                    self.assertIn(message, failed.stderr)
                self.assertFalse(home.exists())

    def test_invalid_models_file_stops_before_install_writes(self) -> None:
        cases = (
            (None, "does not exist"),
            ("{", "not valid JSON"),
            ("[]", "default, agents, tasks"),
            (json.dumps({"default": "user/model", "agents": {}}), "default, agents, tasks"),
            (json.dumps({**self.host_models, "default": "task:coding"}), "default must be an exact provider/model ID"),
            (json.dumps({**self.host_models, "agents": []}), "agents must be an object"),
            (json.dumps({**self.host_models, "agents": {"workr": "user/model"}}), "agents.workr is not a supported role"),
            (json.dumps({**self.host_models, "agents": {"worker": "user/one,user/two"}}), "agents.worker must be an exact provider/model ID"),
            (json.dumps({**self.host_models, "agents": {"worker": []}}), "agents.worker must be a model ID or a nonempty array"),
            (json.dumps({**self.host_models, "agents": {"worker": ["user/one", "user/*"]}}), "agents.worker[1] must be an exact provider/model ID"),
            (json.dumps({**self.host_models, "agents": {"worker": ["user/one", "user/one"]}}), "agents.worker contains duplicate model IDs"),
            (json.dumps({**self.host_models, "tasks": {"coding": "user/model"}}), "tasks.coding must be a nonempty array"),
            (json.dumps({**self.host_models, "tasks": {"coding": []}}), "tasks.coding must be a nonempty array"),
            (json.dumps({**self.host_models, "tasks": {"coding": ["user/*"]}}), "tasks.coding[0] must be an exact provider/model ID"),
            (json.dumps({**self.host_models, "tasks": {"codign": ["user/model"]}}), "tasks.codign is not a supported task category"),
            (json.dumps({**self.host_models, "tasks": {"coding": ["user/model", "user/model"]}}), "tasks.coding contains duplicate model IDs"),
        )
        for text, message in cases:
            with self.subTest(message=message), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                source = home / "models.json"
                if text is not None:
                    source.write_text(text)
                failed = run_script("install.sh", home, "--skip-external", "--models-file", str(source), check=False)
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn(str(source), failed.stderr)
                self.assertIn(message, failed.stderr)
                self.assertFalse((home / ".agents").exists())
                self.assertFalse((home / ".pi").exists())

    def test_the_unattended_profile_writes_its_own_models_without_fable(self):
        unattended_models = self.unattended_models
        self.assertEqual(unattended_models.keys(), self.repo_models.keys())
        self.assertEqual(unattended_models["agents"].keys(), self.repo_models["agents"].keys())
        self.assertEqual(unattended_models["tasks"].keys(), self.repo_models["tasks"].keys())
        self.assertNotIn("fable", json.dumps(unattended_models))
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".pi/agent/herdr-agents/config.json"
            run_script("install.sh", home, "--skip-external", "--profile", "unattended")
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(unattended_models))
            run_script("install.sh", home, "--skip-external")
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(unattended_models), "a bare run keeps the profile")
            run_script("install.sh", home, "--skip-external", "--profile", "default")
            self.assertEqual(json.loads(config.read_text())["models"], expected_host_models(self.repo_models))


class PermissionRoutingTests(unittest.TestCase):
    def test_installed_permission_rule_is_interactive_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            rules = home / ".pi/agent/AGENTS.md"
            run_script("install.sh", home, "--skip-external", "--no-overlay", "--profile", "default")
            rendered = rules.read_text()
            work = rendered.split("## Work\n", 1)[1].split("\n## ", 1)[0]
            for clause in (
                "Stay in scope",
                "each actor, target, action and environment",
                "the user's latest explicit decision or revocation, never a draft",
                "Ask only for missing permission or user decisions",
                "Honor explicit waits, pending decisions and dedicated card routes",
                "For existing sb wait cards, use `boss_wait_ask`, not `ask_user_question`",
                "including whether or how to start",
                "Group related questions",
                "explain visibly before asking, not in thinking",
                "online, ask once immediately via `ask_user_question`",
                "Keep independent authorized work moving",
                "synchronous question blocks this session",
                "On approval, resume only the granted scope without a nudge",
                "Silence, idle reminders, offline status and denial never grant permission",
            ):
                with self.subTest(clause=clause):
                    self.assertIn(clause, work)
            verification = rendered.split("## Verification and delivery\n", 1)[1]
            for clause in (
                "smallest check that catches the fault",
                "retest edits and reuse still-valid passes",
                "Keep mandatory gates and slow suites at their scheduled stages",
            ):
                with self.subTest(clause=clause):
                    self.assertIn(clause, verification)
            self.assertNotIn("Test minimally", rendered)
            run_script("install.sh", home, "--skip-external", "--no-overlay", "--profile", "unattended")
            self.assertIn("Use the Approval and Escalation route", rules.read_text())
            self.assertNotIn("ask once immediately via `ask_user_question`", rules.read_text())
            self.assertNotIn("For existing sb wait cards", rules.read_text())


class RemovedModelProfileTests(unittest.TestCase):
    """The model strategy profile was removed on 2026-10-03; models live in pi/herdr-agents-models.json."""

    def test_the_profile_does_not_come_back(self):
        for relative in ("skills/managing-model-preferences", "pi/model-profiles.json", "scripts/pi_root/profile.py",
                         "pi/extensions/tier-roles.ts"):
            self.assertFalse((ROOT / relative).exists(), relative)
        self.assertNotIn("tier-roles", (ROOT / "package.json").read_text())
        self.assertNotIn("apply-profile", (ROOT / "scripts/pi_root/cli.py").read_text())
        template = (ROOT / "pi/AGENTS.md.in").read_text()
        for word in ("managing-model-preferences", "model strategy", "tier"):
            self.assertNotIn(word, template)
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            run_script("install.sh", home, "--skip-external")
            self.assertFalse((home / ".pi/agent/herdr-agents/roles").exists())
            self.assertFalse((home / ".agents/skills/managing-model-preferences").exists())

if __name__ == "__main__":
    unittest.main()
