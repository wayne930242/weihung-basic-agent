"""An install keeps the packages, filters and skills the user removed, switched off or narrowed since the last one."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from pi_root import external, packages, resources, steps
from pi_root.context import Context
from pi_root.pins import ANCHORLOOP_PACKAGE, CLAUDE_RULES_PACKAGE, MONITOR_PACKAGE, PACKAGES, UPSTREAM_MONITOR
from support.pi import path_without_agy

# The steps run as on a machine without Antigravity CLI; tests/pi_agy.py covers it.
os.environ["PATH"] = path_without_agy()

HAND = "npm:pi-robot-hand"
INTERCOM = "npm:pi-intercom"
ANCHORLOOP = "npm:pi-anchorloop"
CLAUDE_RULES = "npm:pi-code"
THEME = "npm:@sherif-fanous/pi-catppuccin"
SAFETY_NET = "npm:cc-safety-net"
MONITOR = "npm:pi-todo-monitor"


class Home(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name).resolve()
        self.agent = self.home / ".pi/agent"
        self.settings = self.agent / "settings.json"
        self.marker = self.agent / ".weihung-agent-root.json"
        clean = {key: value for key, value in os.environ.items() if key not in ("PI_ANCHORLOOP_ROOT", "WEIHUNG_OVERLAY")}
        environment = mock.patch.dict(os.environ, clean, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.commands: list[list[str]] = []

    def install(self, **options) -> None:
        steps.install(self.home, skip_external=True, force=False, **options)

    def read(self) -> dict:
        return json.loads(self.settings.read_text())

    def write(self, **values) -> None:
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(json.dumps({**(self.read() if self.settings.exists() else {}), **values}))

    def entries(self) -> dict[str, packages.Package]:
        return {packages.package_id(value, self.agent): value for value in self.read().get("packages", [])}

    def remove(self, *identities: str) -> None:
        """What `pi remove` leaves in settings."""
        self.write(packages=[value for identity, value in self.entries().items() if identity not in identities])

    def add(self, entry: packages.Package) -> None:
        self.write(packages=[*self.read()["packages"], entry])

    def narrow(self, identity: str, **filters) -> None:
        """What `pi config` writes: the object form with the filters it changed."""
        entry = self.entries()[identity]
        old = entry if isinstance(entry, dict) else {"source": entry}
        self.write(packages=[{**old, **filters} if key == identity else value for key, value in self.entries().items()])

    def forget_new_state(self) -> None:
        """The marker as the version before this record existed left it."""
        state = json.loads(self.marker.read_text())
        state.pop("installed_packages", None)
        state.pop("removed_packages", None)
        self.marker.write_text(json.dumps(state))

    @staticmethod
    def pins(identity: str, entry: packages.Package | None = None):
        """The package list of another version of this repository: one entry replaced, or left out."""
        rest = [entry if packages.package_id(value, Path()) == identity else value for value in PACKAGES]
        return mock.patch.object(packages, "PACKAGES", [value for value in rest if value is not None])

    def external(self, stop: list[str] | None = None, **state) -> None:
        """The package step with commands: `pi` edits settings as the real one does, and `stop` fails after its edit."""
        saved = json.loads(self.marker.read_text()) if self.marker.exists() else {}
        saved.update({"playwriter_preinstalled": True, "agent_desktop_preinstalled": True, "herdr_enabled": False, **state})
        ctx = Context(self.home, saved, first_install=not self.marker.exists(), profile=saved.get("profile", "default"))
        self.write()

        def run(args: list[str], _home: Path) -> None:
            self.commands.append(args)
            if args[0] == "pi":
                identity = packages.package_id(args[2], self.agent)
                current = self.entries()
                if args[1] == "remove":
                    current.pop(identity, None)
                else:
                    old = current.get(identity)
                    current[identity] = {**old, "source": args[2]} if isinstance(old, dict) else args[2]
                self.write(packages=list(current.values()))
            if args == stop:
                raise OSError("interrupted")

        with mock.patch.object(external, "run", run), mock.patch.object(external, "require"), \
                mock.patch.object(external, "capture", return_value=""), \
                mock.patch.object(resources, "install_ported_resources"), mock.patch.object(resources, "install_ttt"):
            packages.plan(ctx)
            # An earlier step saves the marker before the package step starts.
            ctx.save()
            packages.apply(ctx)
            ctx.save()


class RemovedPackageTests(Home):
    def test_a_removed_package_stays_out_until_the_user_adds_it_again(self) -> None:
        self.install()
        pinned = self.entries()[HAND]
        self.remove(HAND, ANCHORLOOP)
        for _ in range(2):
            self.install()
            self.assertFalse({HAND, ANCHORLOOP} & self.entries().keys())
            self.assertIn(INTERCOM, self.entries())
        self.add(f"{HAND}@0.0.1")
        self.install()
        self.assertEqual(self.entries()[HAND], pinned, "managed as before: back on the pin")
        self.assertNotIn(ANCHORLOOP, self.entries())
        self.remove(HAND)
        self.install()
        self.assertNotIn(HAND, self.entries(), "a second removal counts too")

    def test_an_install_with_commands_does_not_fetch_a_removed_package(self) -> None:
        self.external()
        self.remove(HAND, ANCHORLOOP)
        self.commands.clear()
        self.external()
        self.assertFalse({HAND, ANCHORLOOP} & self.entries().keys())
        fetched = {packages.package_id(args[2], self.agent) for args in self.commands if args[:2] == ["pi", "install"]}
        self.assertFalse({HAND, ANCHORLOOP} & fetched)
        self.assertIn(INTERCOM, fetched)

    def test_a_removal_survives_an_install_that_fails(self) -> None:
        self.external()
        self.remove(HAND)
        with self.assertRaisesRegex(OSError, "interrupted"):
            self.external(stop=["pi", "install", self.entries()[INTERCOM]])
        self.external()
        self.assertNotIn(HAND, self.entries())

    def test_a_package_a_failed_install_added_can_be_removed(self) -> None:
        with self.pins(HAND):
            self.external()
        with self.assertRaisesRegex(OSError, "interrupted"):
            self.external(stop=["pi", "install", ANCHORLOOP_PACKAGE])
        self.assertIn(HAND, self.entries())
        self.remove(HAND)
        self.external()
        self.assertNotIn(HAND, self.entries())

    def test_a_package_new_in_this_version_is_installed(self) -> None:
        with self.pins(HAND):
            self.install()
            self.assertNotIn(HAND, self.entries())
        self.install()
        self.assertIn(HAND, self.entries())

    def test_the_first_run_after_the_upgrade_drops_nothing(self) -> None:
        self.install()
        self.forget_new_state()
        self.remove(HAND)
        self.narrow(INTERCOM, skills=[])
        before = self.entries()
        self.install()
        after = self.entries()
        self.assertEqual({key: after[key] for key in before}, before)
        self.assertIn(HAND, after, "today's state cannot tell a removed package from a new one")

    def test_settings_without_a_package_list_are_a_reset_not_a_removal(self) -> None:
        self.install()
        full = self.entries().keys()
        self.settings.write_text("{}")
        self.install()
        self.assertEqual(self.entries().keys(), full)

    def test_a_profile_switch_that_fails_halfway_is_not_a_removal(self) -> None:
        self.external()
        dropped = self.entries()[SAFETY_NET]
        with self.assertRaisesRegex(OSError, "interrupted"):
            self.external(stop=["pi", "remove", dropped], profile="unattended")
        self.assertNotIn(SAFETY_NET, self.entries())
        self.external(profile="default")
        self.assertEqual(self.entries()[SAFETY_NET], dropped)

    def test_a_removal_outlasts_a_profile_that_leaves_the_package_out(self) -> None:
        self.install()
        self.remove(HAND)
        self.install(profile="unattended")
        self.install(profile="default")
        self.assertNotIn(HAND, self.entries())
        self.assertIn(SAFETY_NET, self.entries())

    def test_the_claude_rules_flag_brings_back_a_removed_package(self) -> None:
        self.install()
        self.remove(CLAUDE_RULES)
        self.install()
        self.assertNotIn(CLAUDE_RULES, self.entries())
        self.install(claude_rules=True)
        self.assertEqual(self.entries()[CLAUDE_RULES], CLAUDE_RULES_PACKAGE)

    def test_a_failed_anchorloop_source_switch_is_not_a_removal(self) -> None:
        self.external()
        checkout = self.home / "anchorloop"
        checkout.mkdir()
        (checkout / "package.json").write_text("{}")
        with mock.patch.dict(os.environ, {"PI_ANCHORLOOP_ROOT": str(checkout)}), self.assertRaisesRegex(OSError, "interrupted"):
            self.external(stop=["pi", "remove", ANCHORLOOP_PACKAGE])
        self.assertNotIn(ANCHORLOOP, self.entries())
        self.external()
        self.assertIn(ANCHORLOOP, self.entries())

    def test_a_failed_monitor_switch_is_not_a_removal(self) -> None:
        self.external()
        self.add(f"{UPSTREAM_MONITOR}@0.2.8")
        with self.assertRaisesRegex(OSError, "interrupted"):
            self.external(stop=["pi", "install", MONITOR_PACKAGE])
        self.assertNotIn(MONITOR, self.entries(), "the failed switch rolled back")
        self.external()
        self.assertEqual(self.entries()[MONITOR], MONITOR_PACKAGE)

    def test_an_install_after_an_uninstall_that_failed_brings_everything_back(self) -> None:
        self.install()
        full, skills = self.entries().keys(), self.read()["skills"]
        broken = tuple(step._replace(restore=mock.Mock(side_effect=OSError("disk"))) if step.name == "instructions" else step
                       for step in steps.STEPS)
        with mock.patch.object(steps, "STEPS", broken), self.assertRaisesRegex(OSError, "disk"):
            steps.uninstall(self.home, skip_external=True)
        self.assertEqual(self.entries(), {})
        # Another tool's package list and skill filters: neither key reads as reset.
        self.write(packages=[], skills=[])
        self.install()
        self.assertEqual(self.entries().keys(), full)
        self.assertEqual(self.read()["skills"], skills)


class PackageFilterTests(Home):
    def test_the_users_filters_survive_installs_and_a_pin_bump(self) -> None:
        self.install()
        off = {"extensions": [], "skills": [], "prompts": [], "themes": []}
        self.narrow(HAND, **off)
        self.narrow(INTERCOM, skills=["-skills/pi-intercom/SKILL.md"])
        self.narrow(THEME, themes=["themes/catppuccin-latte.json"])
        self.install()
        self.assertEqual(self.entries()[HAND], {"source": next(p for p in PACKAGES if str(p).startswith(HAND)), **off})
        with self.pins(HAND, f"{HAND}@99.0.0"):
            self.install()
        self.assertEqual(self.entries()[HAND], {"source": f"{HAND}@99.0.0", **off})
        self.assertEqual(self.entries()[INTERCOM]["skills"], ["-skills/pi-intercom/SKILL.md"])
        self.assertEqual(self.entries()[THEME]["themes"], ["themes/catppuccin-latte.json"])

    def test_an_anchorloop_bump_with_commands_keeps_the_users_filters(self) -> None:
        self.external()
        extensions = ["-pi/ttsr.ts", "-pi/close-guard.ts"]
        self.narrow(ANCHORLOOP, extensions=extensions)
        bumped = f"{ANCHORLOOP}@99.0.0"
        with mock.patch.object(packages, "ANCHORLOOP_PACKAGE", bumped):
            self.external()
        self.assertEqual(self.entries()[ANCHORLOOP], {"source": bumped, "extensions": extensions})

    def test_the_installers_own_filters_apply_and_change_where_the_user_changed_nothing(self) -> None:
        self.write(packages=["npm:pi-code@0.0.1", ANCHORLOOP_PACKAGE])
        self.install()
        self.assertEqual(self.entries()[CLAUDE_RULES], CLAUDE_RULES_PACKAGE)
        self.assertEqual(self.entries()[ANCHORLOOP], {"source": ANCHORLOOP_PACKAGE, "extensions": ["-pi/ttsr.ts"]})
        self.narrow(CLAUDE_RULES, skills=[])
        changed = {**CLAUDE_RULES_PACKAGE, "extensions": ["extensions/rules.ts"]}
        with self.pins(CLAUDE_RULES, changed):
            self.install()
            self.assertEqual(self.entries()[CLAUDE_RULES], {**changed, "skills": []})
        with self.pins(CLAUDE_RULES, CLAUDE_RULES_PACKAGE["source"]):
            self.install()
            self.assertEqual(self.entries()[CLAUDE_RULES], {"source": CLAUDE_RULES_PACKAGE["source"], "skills": []})

    def test_a_package_added_again_without_filters_gets_the_installers(self) -> None:
        self.install()
        self.remove(CLAUDE_RULES)
        self.add(CLAUDE_RULES)
        self.install()
        self.assertEqual(self.entries()[CLAUDE_RULES], CLAUDE_RULES_PACKAGE)

    def test_anchorloops_ttsr_stays_off_unless_the_user_turned_it_on(self) -> None:
        self.install()
        self.narrow(ANCHORLOOP, extensions=["-pi/close-guard.ts"])
        self.install()
        self.assertEqual(self.entries()[ANCHORLOOP]["extensions"], ["-pi/close-guard.ts", "-pi/ttsr.ts"])
        self.narrow(ANCHORLOOP, extensions=["+pi/ttsr.ts"])
        self.install()
        self.assertEqual(self.entries()[ANCHORLOOP]["extensions"], ["+pi/ttsr.ts"])

    def test_uninstall_removes_a_filtered_package_and_restores_the_users_first_entry(self) -> None:
        first = {"source": "npm:pi-intercom@0.1.0", "skills": []}
        self.write(packages=[first, "npm:mine"])
        self.install()
        self.narrow(INTERCOM, skills=["-skills/pi-intercom/SKILL.md"])
        self.narrow(MONITOR, extensions=[])
        self.remove(HAND)
        self.install()
        steps.uninstall(self.home, skip_external=True)
        self.assertEqual(self.read()["packages"], [first, "npm:mine"])


class SkillFilterTests(Home):
    HIDDEN = "-~/.agents/skills/orca-cli/SKILL.md"
    BROWSER = "-skills/agent-browser/SKILL.md"

    def test_a_skill_the_user_unhid_stays_visible(self) -> None:
        self.install()
        installed = self.read()["skills"]
        kept = [pattern for pattern in installed if pattern not in (self.HIDDEN, self.BROWSER)]
        self.write(skills=kept)
        for _ in range(2):
            self.install()
            self.assertEqual(self.read()["skills"], kept)

    def test_a_browser_switch_and_a_settings_reset_hide_the_skills_again(self) -> None:
        self.install()
        installed = self.read()["skills"]
        self.install(browser_choice="playwriter")
        self.assertNotIn(self.BROWSER, self.read()["skills"])
        self.install(browser_choice="ego-lite")
        self.assertCountEqual(self.read()["skills"], installed)
        self.settings.write_text("{}")
        self.install()
        self.assertCountEqual(self.read()["skills"], installed)


if __name__ == "__main__":
    unittest.main()
