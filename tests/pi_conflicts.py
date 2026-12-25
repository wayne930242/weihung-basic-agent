"""One run names every hand edit in its way, and changes nothing."""

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from support.pi import path_without_agy, run_script

os.environ["PATH"] = path_without_agy()

OPUS = "claude-bridge/claude-opus-5-6"


def snapshot(home: Path) -> dict[str, str]:
    """Every file and link below the home, by what it holds."""
    return {str(path.relative_to(home)): f"-> {path.readlink()}" if path.is_symlink() else hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(home.rglob("*")) if path.is_symlink() or path.is_file()}


def edit(path: Path, change) -> None:
    value = json.loads(path.read_text())
    change(value)
    path.write_text(json.dumps(value))


class ConflictTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name) / "home"
        self.overlay = Path(directory.name) / "overlay"
        (self.overlay / "pi").mkdir(parents=True)
        (self.overlay / "claude").mkdir()
        (self.overlay / "pi/models.json").write_text(json.dumps({"providers": {"acme": {"baseUrl": "http://acme"}}}))
        (self.overlay / "pi/mcp.json").write_text(json.dumps({"mcpServers": {"acme": {"command": "acme"}}}))
        (self.overlay / "claude/settings.json").write_text(json.dumps({"language": "English"}))
        self.agent = self.home / ".pi/agent"

    def install(self, *args: str, check: bool = True):
        return run_script("install.sh", self.home, "--skip-external", "--overlay", str(self.overlay), *args, check=check)

    def edit_by_hand(self) -> list[str]:
        """One edit in each managed place; what the message has to name."""
        edit(self.agent / "herdr-agents/config.json", lambda c: c["models"].update(default="acme/one"))
        edit(self.agent / "settings.json", lambda s: s["compaction"]["modelOverrides"][OPUS].update(reserveTokens=1))
        edit(self.agent / "models.json", lambda c: c["providers"].update(acme={"baseUrl": "http://elsewhere"}))
        edit(self.agent / "mcp-adapter.json", lambda c: c["mcpServers"].update(acme={"command": "other"}))
        edit(self.home / ".claude/settings.json", lambda s: s.update(language="French"))
        with (self.agent / "AGENTS.md").open("a") as file:
            file.write("mine\n")
        (self.agent / "rules").unlink()
        (self.agent / "rules").mkdir()
        return ["herdr-agents/config.json `models`", f"{OPUS} reserveTokens", "provider `acme`", "server `acme`", "`language`",
                ".pi/agent/AGENTS.md", ".pi/agent/rules"]

    def test_one_run_names_every_hand_edit_and_changes_nothing(self) -> None:
        self.install()
        named = self.edit_by_hand()
        before = snapshot(self.home)
        failed = self.install(check=False)
        self.assertEqual(failed.returncode, 1, failed.stdout)
        for text in named:
            with self.subTest(text=text):
                self.assertEqual(failed.stderr.count(text), 1, failed.stderr)
        self.assertIn(f"{len(named)} conflicts", failed.stderr)
        self.assertIn("--force", failed.stderr)
        self.assertIn("--models-file", failed.stderr)
        self.assertEqual(snapshot(self.home), before)

    def test_check_only_looks(self) -> None:
        self.install()
        before = snapshot(self.home)
        self.assertIn("No conflicts", self.install("--check").stdout)
        self.assertEqual(snapshot(self.home), before)
        self.edit_by_hand()
        before = snapshot(self.home)
        self.assertEqual(self.install("--check", check=False).returncode, 1)
        self.assertEqual(self.install("--check", "--force", check=False).returncode, 1, "with --force it says what that would replace")
        self.assertEqual(snapshot(self.home), before)

    def test_check_on_a_new_home_leaves_it_empty(self) -> None:
        self.home.mkdir()
        self.assertIn("No conflicts", self.install("--check").stdout)
        self.assertEqual(snapshot(self.home), {})
        self.assertEqual(list(self.home.iterdir()), [])

    def test_force_replaces_them_all_and_the_next_run_is_quiet(self) -> None:
        self.install()
        self.edit_by_hand()
        self.install("--force")
        self.assertIn("No conflicts", self.install("--check").stdout)

    def test_a_link_in_the_way_and_a_settings_edit_are_named_together(self) -> None:
        self.install()
        edit(self.agent / "herdr-agents/config.json", lambda c: c["models"].update(default="acme/one"))
        role = self.agent / "agents/pretraining-worker.md"
        role.unlink()
        role.write_text("mine")
        failed = self.install(check=False)
        self.assertIn("2 conflicts", failed.stderr)
        self.assertIn(str(role.relative_to(self.home)), failed.stderr)

    def test_a_source_changed_to_what_the_home_holds_is_no_conflict(self) -> None:
        """The way to change a model on one machine: its own models file, whoever wrote the home first."""
        self.install()
        config = self.agent / "herdr-agents/config.json"
        edit(config, lambda c: c["models"]["tasks"].update(coding=["acme/one"]))
        own = self.home / "models.json"
        source = json.loads((Path(__file__).resolve().parents[1] / "pi/herdr-agents-models.json").read_text())
        source["tasks"]["coding"] = ["acme/one"]
        own.write_text(json.dumps(source))
        self.install("--models-file", str(own))
        self.assertEqual(json.loads(config.read_text())["models"]["tasks"]["coding"], ["acme/one"])
        self.assertIn("No conflicts", self.install("--check").stdout)


if __name__ == "__main__":
    unittest.main()
