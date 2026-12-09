"""Antigravity CLI (agy): the cc-safety-net plugin and the configuration that wires agy to this agent system."""

import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from pi_root import agy, external, pins, steps
from pi_root.context import Context
from support.pi import ROOT


def pinned_safety_net() -> str:
    """The cc-safety-net spec pins.PACKAGES holds, without the npm: prefix."""
    [source] = [entry for entry in pins.PACKAGES if isinstance(entry, str) and entry.startswith("npm:cc-safety-net@")]
    return source.removeprefix("npm:")


class SafetyNetTests(unittest.TestCase):
    def run_step(self, home: Path, action, state: dict, *, on_path: bool = True, skip_external: bool = False,
                 profile: str = "default") -> list[list[str]]:
        calls: list[list[str]] = []
        ctx = Context(home, state, skip_external=skip_external, profile=profile)
        with mock.patch.object(external, "run", lambda args, _home: calls.append(args)), \
                mock.patch.object(agy, "on_path", lambda: on_path):
            action(ctx)
        return calls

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


if __name__ == "__main__":
    unittest.main()
