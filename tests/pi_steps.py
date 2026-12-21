"""Install and uninstall end to end: settings round trips, retries, and the generated AGENTS.md."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from pi_root import configs, jsonfile, steps
from support.pi import FAKE_NPM, PI_TARGET, ROOT, path_without_agy, run_script
from support.statechart import make_pin

# The steps run as on a machine without Antigravity CLI; tests/pi_agy.py covers it.
os.environ["PATH"] = path_without_agy()


class StepTests(unittest.TestCase):
    def test_uninstall_checks_each_source_of_herdr_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, PATH=""):
            home = Path(directory)
            marker = home / ".pi/agent/.weihung-agent-root.json"
            marker.parent.mkdir(parents=True)
            steps.uninstall(home, skip_external=False)
            prior = {"herdr_enabled": False, "integration_installed": False, "herdr_web_ui_preinstalled": True,
                     "straw_boss_plugin_preinstalled": True, "reaper_plugin_preinstalled": True}
            for change in ({"integration_installed": True}, {"herdr_web_ui_preinstalled": False},
                           {"straw_boss_plugin_preinstalled": False}, {"reaper_plugin_preinstalled": False}, None):
                with self.subTest(change=change):
                    marker.write_text(json.dumps({**prior, **change} if change else {}))
                    with self.assertRaisesRegex(ValueError, "herdr is not on PATH"):
                        steps.uninstall(home, skip_external=False)
                    steps.uninstall(home, skip_external=True)
            marker.write_text(json.dumps(prior))
            steps.uninstall(home, skip_external=False)
            self.assertFalse(marker.exists())

    def test_uninstall_restores_the_steps_in_reverse_install_order(self):
        calls = []
        recording = tuple(steps.Step(step.name, lambda ctx, name=step.name: calls.append(("apply", name)),
                                     lambda ctx, name=step.name: calls.append(("restore", name))) for step in steps.STEPS)
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(steps, "STEPS", recording):
            home = Path(directory)
            steps.install(home, skip_external=True, force=False)
            self.assertTrue((home / ".pi/agent/.weihung-agent-root.json").exists(), "install saves the marker after each step")
            steps.uninstall(home, skip_external=True)
            self.assertFalse((home / ".pi/agent/.weihung-agent-root.json").exists())
        names = [step.name for step in steps.STEPS]
        self.assertEqual(calls, [("apply", name) for name in names] + [("restore", name) for name in reversed(names)])

    def test_install_links_skills_and_rules_then_uninstall_removes_them(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            run_script("install.sh", home, "--skip-external")
            self.assertEqual((home / ".pi/agent/rules").readlink(), ROOT / "rules")
            self.assertEqual((home / ".agents/skills/going-to-sleep").readlink(), ROOT / "skills/going-to-sleep")
            instructions = (home / ".pi/agent/AGENTS.md").read_text()
            for rule in (ROOT / "rules").glob("*.md"):
                text = rule.read_text()
                if text.startswith("---"):
                    # Basic's TTSR extension enforces stream rules directly from their files.
                    self.assertIn("\ncondition:", text.split("\n---", 1)[0], rule.name)
                    continue
                self.assertIn(f"`{rule.name}`", instructions)
            run_script("uninstall.sh", home, "--skip-external")
            self.assertFalse((home / ".pi/agent/rules").exists())
            self.assertFalse((home / ".agents").exists())
            self.assertFalse((home / ".pi/agent/.weihung-agent-root.json").exists())

    def test_uninstall_restores_present_null_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            agent = home / ".pi/agent"
            agent.mkdir(parents=True)
            settings_path = agent / "settings.json"
            settings_path.write_text(json.dumps({"defaultProvider": None, "theme": None}))
            run_script("install.sh", home, "--skip-external")
            run_script("install.sh", home, "--skip-external")
            run_script("uninstall.sh", home, "--skip-external")
            restored = json.loads(settings_path.read_text())
            self.assertIn("defaultProvider", restored)
            self.assertIsNone(restored["defaultProvider"])
            self.assertIn("theme", restored)
            self.assertIsNone(restored["theme"])
            self.assertNotIn("defaultModel", restored)

    def test_malformed_json_names_the_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text("{broken")
            with self.assertRaisesRegex(ValueError, f"{path} is not valid JSON"):
                jsonfile.read_json(path)

    def test_failed_external_install_can_retry_and_uninstall(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            bin_dir = home / "bin"
            bin_dir.mkdir()
            for name in ("npm", "herdr", "pi"):
                script = bin_dir / name
                script.write_text("#!/bin/sh\n[ -e \"$HOME/fail-once\" ] && { rm \"$HOME/fail-once\"; exit 4; }\n"
                                  + (f"exec {sys.executable} {FAKE_NPM} \"$@\"\n" if name == "npm" else "exit 0\n"))
                script.chmod(0o755)
            (home / "fail-once").write_text("")
            pi_skills = home / "pi-skills-fixture"
            (pi_skills / "brave-search").mkdir(parents=True)
            (pi_skills / "brave-search/SKILL.md").write_text("---\nname: brave-search\ndescription: Test skill\n---\n")
            subprocess.run(["git", "init", "-q", str(pi_skills)], check=True)
            subprocess.run(["git", "-C", str(pi_skills), "add", "."], check=True)
            subprocess.run(["git", "-C", str(pi_skills), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "fixture"], check=True)
            env = {"PATH": str(bin_dir) + os.pathsep + os.environ["PATH"], "PI_SKILLS_GIT": str(pi_skills), **make_pin(home)}
            command = [sys.executable, str(PI_TARGET), "install", "--home", str(home)]
            failed = subprocess.run(command, env={**os.environ, "HOME": str(home), **env},
                                    text=True, capture_output=True, check=False)
            self.assertNotEqual(failed.returncode, 0)
            marker = home / ".pi/agent/.weihung-agent-root.json"
            self.assertTrue(marker.exists())
            self.assertFalse(json.loads(marker.read_text())["integration_installed"])
            run_script("uninstall.sh", home, "--skip-external")
            self.assertFalse(marker.exists())
            (home / "fail-once").write_text("")
            failed = subprocess.run(command, env={**os.environ, "HOME": str(home), **env},
                                    text=True, capture_output=True, check=False)
            self.assertNotEqual(failed.returncode, 0)
            subprocess.run(command, env={**os.environ, "HOME": str(home), **env}, check=True)
            self.assertIn("disable-model-invocation: true", (home / ".agents/skills/statechart/SKILL.md").read_text())
            run_script("uninstall.sh", home, "--skip-external")
            self.assertFalse(marker.exists())
            self.assertFalse((home / ".agents/skills/statechart").is_symlink())
            self.assertFalse((home / ".local/share/weihung-agent-root/statechart").exists())

    def test_instructions_backup_survives_a_failed_install_and_uninstall(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            instructions = home / ".pi/agent/AGENTS.md"
            instructions.parent.mkdir(parents=True)
            instructions.write_text("user instructions\n")
            with mock.patch.object(configs, "update_mcp", side_effect=ValueError("broken mcp.json")), self.assertRaises(ValueError):
                    steps.install(home, skip_external=True, force=True)
            steps.install(home, skip_external=True, force=True)
            real_move = shutil.move

            def fail_on_instructions(source, destination):
                if Path(destination) == instructions:
                    raise OSError("move failed")
                return real_move(source, destination)

            with mock.patch.object(shutil, "move", side_effect=fail_on_instructions), self.assertRaises(OSError):
                    steps.uninstall(home, skip_external=True)
            steps.uninstall(home, skip_external=True)
            self.assertEqual(instructions.read_text(), "user instructions\n")

    def test_unattended_profile_drops_packages_keeps_rules_and_is_kept_by_a_bare_run(self):
        from pi_root.pins import PACKAGES, UNATTENDED_DROPS
        from pi_root import packages
        dropped = set(UNATTENDED_DROPS)

        def ids(home):
            settings = json.loads((home / ".pi/agent/settings.json").read_text())
            return {packages.package_id(value, home / ".pi/agent") for value in settings["packages"]}

        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            run_script("install.sh", home, "--skip-external", "--no-overlay", "--profile", "unattended")
            marker = home / ".pi/agent/.weihung-agent-root.json"
            self.assertEqual(json.loads(marker.read_text())["profile"], "unattended")
            self.assertFalse(dropped & ids(home), "the unattended profile installs none of the dropped packages")
            self.assertIn("npm:pi-anchorloop", ids(home))
            self.assertIn("npm:pi-straw-boss", ids(home))
            self.assertEqual((home / ".pi/agent/rules").readlink(), ROOT / "rules", "the rules link stays under the profile")
            self.assertFalse((home / ".agents/skills/going-to-sleep").exists())
            self.assertFalse((home / ".agents/skills/recording-with-obs").exists())
            self.assertTrue((home / ".agents/skills/orchestrate").is_symlink())
            text = (home / ".pi/agent/AGENTS.md").read_text()
            self.assertEqual(text, (ROOT / "pi/AGENTS.unattended.md.in").read_text().rstrip() + "\n\n" +
                             (ROOT / "pi/AGENTS.ego-lite.md.in").read_text().rstrip() + "\n")
            self.assertIn("tower_send", text)
            self.assertFalse((home / ".agents/skills/agent-desktop").exists(), "no desktop skill on an unattended computer")

            run_script("install.sh", home, "--skip-external", "--no-overlay")
            self.assertEqual(json.loads(marker.read_text())["profile"], "unattended", "a bare run keeps the profile")
            self.assertFalse(dropped & ids(home))

            run_script("install.sh", home, "--skip-external", "--no-overlay", "--profile", "default")
            self.assertEqual(json.loads(marker.read_text())["profile"], "default")
            self.assertTrue(dropped <= ids(home), "--profile default installs the dropped packages again")
            self.assertEqual((home / ".pi/agent/AGENTS.md").read_text(), (ROOT / "pi/AGENTS.md.in").read_text().rstrip() + "\n\n" +
                             (ROOT / "pi/AGENTS.ego-lite.md.in").read_text().rstrip() + "\n")
            self.assertTrue((home / ".agents/skills/going-to-sleep").is_symlink())

    def test_unattended_uninstall_restores_a_dropped_package_the_user_had(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            settings = home / ".pi/agent/settings.json"
            settings.parent.mkdir(parents=True)
            settings.write_text(json.dumps({"packages": ["npm:cc-safety-net@2.0.0"]}))
            run_script("install.sh", home, "--skip-external", "--no-overlay", "--profile", "unattended")
            self.assertNotIn("npm:cc-safety-net@2.0.0", json.loads(settings.read_text())["packages"])
            run_script("uninstall.sh", home, "--skip-external")
            self.assertEqual(json.loads(settings.read_text())["packages"], ["npm:cc-safety-net@2.0.0"])


if __name__ == "__main__":
    unittest.main()
