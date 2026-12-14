"""Pi package identity, pin rotation, optional plugins, and the package step."""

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
from support.pi import ROOT, fake_npm_install, path_without_agy, run_script
from support.statechart import make_pin

# The steps run as on a machine without Antigravity CLI; tests/pi_agy.py covers it.
os.environ["PATH"] = path_without_agy()


ANCHORLOOP_SOURCE = "npm:pi-anchorloop@3.15.1"
ANCHORLOOP_ENTRY = {"source": ANCHORLOOP_SOURCE, "extensions": ["-pi/ttsr.ts"]}


def anchorloop_entries(installed: list[packages.Package]) -> list[packages.Package]:
    return [item for item in installed if packages.package_source(item).rsplit("/", 1)[-1].split("@", 1)[0]
            in {"aaaav", "anchorloop", "npm:pi-aaaav", "npm:pi-anchorloop"}]


class MonitorSwitchTests(unittest.TestCase):
    upstream = "npm:pi-loop-monitor@0.2.8"
    replacement = "npm:pi-todo-monitor@0.1.0"
    user_package = {"source": "npm:pi-loop-monitor-extra@1.0.0", "extensions": ["mine.ts"]}

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.agent = self.home / ".pi/agent"
        self.agent.mkdir(parents=True)
        self.settings = self.agent / "settings.json"
        self.marker = self.agent / ".weihung-agent-root.json"

    def monitors(self) -> list[packages.Package]:
        current = json.loads(self.settings.read_text()).get("packages", [])
        return [item for item in current if packages.package_id(item, self.agent) in
                {"npm:pi-loop-monitor", "npm:pi-todo-monitor"}]

    def test_fresh_install_and_reinstall_load_only_the_fork(self) -> None:
        run_script("install.sh", self.home, "--skip-external", "--no-overlay")
        self.assertEqual(self.monitors(), [self.replacement])
        first = self.settings.read_bytes()
        run_script("install.sh", self.home, "--skip-external", "--no-overlay")
        self.assertEqual(self.settings.read_bytes(), first)

    def test_upgrade_collapses_conflicting_specs_and_restores_only_the_user_spec(self) -> None:
        prior = {"source": "npm:pi-loop-monitor", "extensions": ["custom.ts"]}
        self.marker.write_text(json.dumps({"previous_packages": [self.user_package, prior], "retired_packages": []}))
        self.settings.write_text(json.dumps({"packages": [self.user_package, self.upstream, prior,
                                                         "npm:pi-todo-monitor", "npm:pi-todo-monitor@0.0.1"]}))
        run_script("install.sh", self.home, "--skip-external", "--no-overlay")
        self.assertEqual(self.monitors(), [self.replacement])
        self.assertIn(self.user_package, json.loads(self.settings.read_text())["packages"])
        run_script("uninstall.sh", self.home, "--skip-external")
        self.assertEqual(json.loads(self.settings.read_text())["packages"], [self.user_package, prior])

    def test_uninstall_after_failed_upgrade_removes_the_old_managed_pin(self) -> None:
        for skip_external in (False, True):
            for retired in ([], [self.upstream]):
                with self.subTest(skip_external=skip_external, retired=retired):
                    ctx = Context(self.home, {"previous_packages": [], "retired_packages": retired,
                                              "integration_installed": False})
                    self.settings.write_text(json.dumps({"packages": [self.upstream, self.user_package]}))
                    packages.plan(ctx)
                    ctx.save()
                    with mock.patch.object(external, "run", side_effect=OSError("fork unavailable")), \
                            self.assertRaisesRegex(OSError, "fork unavailable"):
                        packages.install_pins(ctx, [self.replacement])
                    self.assertEqual(self.monitors(), [self.upstream])
                    # Uninstall reads the saved marker, not the failed install's in-memory state.
                    with mock.patch.object(external, "run") as run:
                        packages.restore(Context(self.home, json.loads(self.marker.read_text()), skip_external))
                    self.assertEqual(json.loads(self.settings.read_text())["packages"], [self.user_package])
                    if skip_external:
                        run.assert_not_called()
                    else:
                        run.assert_called_once_with(["pi", "remove", self.upstream], self.home)

    def test_uninstall_after_a_fork_pin_bump_still_removes_the_earlier_managed_pin(self) -> None:
        prefix, patch = self.replacement.rsplit(".", 1)
        bumped = f"{prefix}.{int(patch) + 1}"
        pins = [bumped if p == self.replacement else p for p in packages.PACKAGES]
        with mock.patch.object(packages, "MONITOR_PACKAGE", bumped), mock.patch.object(packages, "PACKAGES", pins):
            for skip_external in (False, True):
                for previous in ([], [self.replacement]):
                    with self.subTest(skip_external=skip_external, previous=previous):
                        self.settings.write_text(json.dumps({"packages": [self.replacement]}))
                        ctx = Context(self.home, {"previous_packages": previous, "retired_packages": [],
                                                  "integration_installed": False}, skip_external)
                        with mock.patch.object(external, "run") as run:
                            packages.restore(ctx)
                        self.assertEqual(self.monitors(), previous)
                        if previous or skip_external:
                            run.assert_not_called()
                        else:
                            run.assert_called_once_with(["pi", "remove", bumped], self.home)

    def test_uninstall_preserves_the_users_upstream_spec_and_filters(self) -> None:
        custom = {"source": "npm:pi-loop-monitor@0.2.7", "extensions": ["mine.ts"]}
        for previous, active, expected in (([self.upstream], [self.upstream], self.upstream),
                                           ([custom], [self.upstream], custom), ([], [custom], custom),
                                           ([], [self.upstream, custom], custom)):
            with self.subTest(previous=previous, active=active):
                self.settings.write_text(json.dumps({"packages": active}))
                ctx = Context(self.home, {"previous_packages": previous, "integration_installed": False})
                with mock.patch.object(external, "run") as run:
                    packages.restore(ctx)
                self.assertEqual(self.monitors(), [expected])
                run.assert_not_called()

    def test_uninstall_restores_a_custom_retired_monitor_even_without_a_previous_entry(self) -> None:
        custom = {"source": self.upstream, "extensions": ["mine.ts"]}
        ctx = Context(self.home, {"previous_packages": [], "retired_packages": [custom]}, skip_external=True)
        self.settings.write_text(json.dumps({"packages": [self.replacement]}))
        packages.restore(ctx)
        self.assertEqual(self.monitors(), [custom])

    def test_failed_switch_from_both_names_keeps_only_the_users_monitor_or_the_old_pin(self) -> None:
        old = {"source": "npm:pi-loop-monitor", "extensions": ["old.ts"]}
        fork = {"source": "npm:pi-todo-monitor@0.0.1", "extensions": ["fork.ts"]}
        for previous, drop, keep in (([], [self.replacement], self.upstream),
                                     ([old], [self.upstream, self.replacement], old),
                                     ([fork], [self.upstream], fork), ([], [self.upstream], fork)):
            with self.subTest(previous=previous, keep=keep):
                ctx = Context(self.home, {"previous_packages": previous, "retired_packages": []})
                self.settings.write_text(json.dumps({"packages": [*drop, self.user_package, keep]}))
                packages.plan(ctx)

                def fail(args: list[str], home: Path) -> None:
                    self.assertEqual(args, ["pi", "install", self.replacement])
                    self.assertEqual(self.monitors(), [self.replacement])
                    raise OSError("fork unavailable")

                with mock.patch.object(external, "run", fail), self.assertRaisesRegex(OSError, "fork unavailable"):
                    packages.install_pins(ctx, [self.replacement])
                self.assertEqual(json.loads(self.settings.read_text())["packages"], [self.user_package, keep])
                ctx.skip_external = True
                packages.restore(ctx)
                self.assertEqual(self.monitors(), [] if keep == self.upstream else [keep])

    def test_conflicting_edits_after_install_require_a_choice(self) -> None:
        original = json.dumps({"packages": [{"source": self.upstream, "extensions": []},
                                            {"source": self.replacement, "extensions": ["mine.ts"]}]})
        self.settings.write_text(original)
        with self.assertRaisesRegex(ValueError, "pi-loop-monitor.*pi-todo-monitor"):
            packages.plan(Context(self.home, {"previous_packages": []}))
        self.assertEqual(self.settings.read_text(), original)

    def test_conflicting_user_monitors_stop_before_the_first_install(self) -> None:
        original = json.dumps({"packages": [{"source": self.upstream, "extensions": ["old.ts"]}, self.replacement]})
        self.settings.write_text(original)
        with self.assertRaisesRegex(ValueError, "pi-loop-monitor.*pi-todo-monitor"):
            packages.plan(Context(self.home, {}, first_install=True))
        self.assertEqual(self.settings.read_text(), original)
        self.assertFalse(self.marker.exists())

    def test_restore_rejects_a_marker_with_both_user_monitors_before_making_changes(self) -> None:
        ctx = Context(self.home, {"previous_packages": [self.upstream, {"source": self.replacement}]})
        installed = json.dumps({"packages": [self.replacement]})
        self.settings.write_text(installed)
        with mock.patch.object(external, "run") as run, self.assertRaisesRegex(ValueError, "pi-loop-monitor.*pi-todo-monitor"):
            packages.restore(ctx)
        self.assertEqual(self.settings.read_text(), installed)
        run.assert_not_called()

    def test_external_switch_is_exclusive_even_if_install_fails_and_is_retried(self) -> None:
        old = {"source": self.upstream, "extensions": ["user.ts"]}
        original = {"packages": [self.user_package, old], "enabledModels": ["user/model"]}
        self.settings.write_text(json.dumps(original))
        loops = self.home / ".pi/loops/loops-example.json"
        loops.parent.mkdir()
        loops.write_text('{"loops":[{"id":"1"}]}')
        (self.agent / "npm").mkdir()
        (self.agent / "npm/package.json").write_text(json.dumps({"dependencies": {"pi-loop-monitor": "0.2.8"}}))
        removed: list[str] = []
        fail = True

        def run(args: list[str], home: Path) -> None:
            self.assertEqual(home, self.home)
            if args[:2] == ["pi", "install"]:
                # pi persists a package as soon as it installs, replacing by npm name, not by tool name.
                current = json.loads(self.settings.read_text())
                identity = packages.package_id(args[2], self.agent)
                current["packages"] = [p for p in current["packages"] if packages.package_id(p, self.agent) != identity]
                current["packages"].append(args[2])
                self.settings.write_text(json.dumps(current))
                self.assertEqual(len(self.monitors()), 1, args)
                if args[2] == self.replacement and fail:
                    # A running pi session can save unrelated preferences while the download runs.
                    current["defaultModel"] = "other"
                    current["packages"].append("npm:user-added")
                    self.settings.write_text(json.dumps(current))
                    raise OSError("monitor install failed")
            if args[:2] == ["npm", "uninstall"]:
                self.assertEqual(self.monitors(), [self.replacement])
                removed.append(args[2])

        ctx = Context(self.home, {"previous_packages": [self.user_package], "retired_packages": [],
                                  "playwriter_preinstalled": True, "agent_desktop_preinstalled": True})
        with mock.patch.object(external, "run", run), mock.patch.object(external, "require"), \
                mock.patch.object(external, "capture", return_value=""), mock.patch.object(resources, "install_ported_resources"):
            packages.plan(ctx)
            with self.assertRaisesRegex(OSError, "monitor install failed"):
                packages.apply(ctx)
            self.assertEqual(self.monitors(), [old])
            self.assertEqual(json.loads(self.settings.read_text()), {
                **original, "packages": [self.user_package, old, "npm:user-added"], "defaultModel": "other",
            })
            self.assertEqual(removed, [])
            fail = False
            packages.plan(ctx)
            packages.apply(ctx)
        self.assertEqual(removed, ["pi-loop-monitor"])
        self.assertEqual(self.monitors(), [self.replacement])
        self.assertIn(self.user_package, json.loads(self.settings.read_text())["packages"])
        self.assertEqual(json.loads(self.settings.read_text())["enabledModels"], original["enabledModels"])
        self.assertEqual(loops.read_text(), '{"loops":[{"id":"1"}]}')
        ctx.skip_external = True
        packages.restore(ctx)
        self.assertEqual(self.monitors(), [], "an old managed pin does not become a user package")


class PackageTests(unittest.TestCase):
    def test_install_loads_basic_ttsr_without_loading_anchorloops_copy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            agent = home / ".pi/agent"
            agent.mkdir(parents=True)
            (agent / "settings.json").write_text(json.dumps({"packages": [ANCHORLOOP_SOURCE]}))
            unset = {key: value for key, value in os.environ.items() if key != "PI_ANCHORLOOP_ROOT"}
            with mock.patch.dict("os.environ", unset, clear=True):
                run_script("install.sh", home, "--skip-external")
            installed = json.loads((agent / "settings.json").read_text())["packages"]
            self.assertEqual(anchorloop_entries(installed), [ANCHORLOOP_ENTRY])
            self.assertIn(str(ROOT), installed)
            manifest = json.loads((ROOT / "package.json").read_text())
            self.assertIn("./pi/extensions/ttsr.ts", manifest["pi"]["extensions"])

    def test_package_identity_ignores_the_npm_version(self):
        agent = Path("/unused")
        self.assertEqual(packages.package_id("npm:pi-lens@4.4.7", agent), "npm:pi-lens")
        self.assertEqual(packages.package_id("npm:@scope/name@1.0.0", agent), "npm:@scope/name")
        self.assertEqual(packages.package_id("npm:@scope/name", agent), "npm:@scope/name")
        self.assertEqual(packages.package_id({"source": "npm:pi-lens", "skills": []}, agent), "npm:pi-lens")

    def test_an_aaaav_git_install_gives_way_to_the_npm_package(self):
        earlier = "git:github.com/wayne930242/aaaav"
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            agent = home / ".pi/agent"
            agent.mkdir(parents=True)
            (agent / "settings.json").write_text(json.dumps({"packages": [earlier]}))
            (agent / ".weihung-agent-root.json").write_text(json.dumps({"aaaav": earlier}))
            unset = {key: value for key, value in os.environ.items() if key != "PI_ANCHORLOOP_ROOT"}
            with mock.patch.dict("os.environ", unset, clear=True):
                run_script("install.sh", home, "--skip-external")
            installed = json.loads((agent / "settings.json").read_text())["packages"]
            self.assertEqual(anchorloop_entries(installed), [ANCHORLOOP_ENTRY])

    def test_the_pi_aaaav_package_gives_way_to_pi_anchorloop(self):
        earlier = "npm:pi-aaaav@1.3.4"
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            agent = home / ".pi/agent"
            agent.mkdir(parents=True)
            (agent / "settings.json").write_text(json.dumps({"packages": [earlier]}))
            (agent / ".weihung-agent-root.json").write_text(json.dumps({"aaaav": earlier}))
            unset = {key: value for key, value in os.environ.items() if key != "PI_ANCHORLOOP_ROOT"}
            with mock.patch.dict("os.environ", unset, clear=True):
                run_script("install.sh", home, "--skip-external")
            installed = json.loads((agent / "settings.json").read_text())["packages"]
            self.assertEqual(anchorloop_entries(installed), [ANCHORLOOP_ENTRY])

    def test_an_aaaav_git_install_the_state_never_recorded_is_removed_too(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            agent = home / ".pi/agent"
            agent.mkdir(parents=True)
            (agent / "settings.json").write_text(json.dumps({"packages": ["git:github.com/wayne930242/aaaav"]}))
            (agent / ".weihung-agent-root.json").write_text(json.dumps({"retired_packages": []}))
            unset = {key: value for key, value in os.environ.items() if key != "PI_ANCHORLOOP_ROOT"}
            with mock.patch.dict("os.environ", unset, clear=True):
                run_script("install.sh", home, "--skip-external")
            installed = json.loads((agent / "settings.json").read_text())["packages"]
            self.assertEqual(anchorloop_entries(installed), [ANCHORLOOP_ENTRY])

    def test_session_hoarder_leaves_a_machine_that_already_installed_it(self):
        hoarder = "npm:@moyai/pi-session-hoarder@0.2.0"
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            agent = home / ".pi/agent"
            agent.mkdir(parents=True)
            (agent / "settings.json").write_text(json.dumps({"packages": [hoarder]}))
            # An earlier install recorded its retired packages before the hoarder was retired.
            (agent / ".weihung-agent-root.json").write_text(json.dumps({"retired_packages": []}))
            run_script("install.sh", home, "--skip-external")
            installed = json.loads((agent / "settings.json").read_text())["packages"]
            self.assertFalse([item for item in installed if "session-hoarder" in json.dumps(item)], installed)

    def test_straw_boss_git_installs_give_way_to_the_npm_package(self):
        for earlier in ("git:github.com/wayne930242/straw-boss", "git:github.com/wayne930242/straw-boss@old-commit"):
            with self.subTest(earlier=earlier), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                agent = home / ".pi/agent"
                agent.mkdir(parents=True)
                (agent / "settings.json").write_text(json.dumps({"packages": [earlier]}))
                run_script("install.sh", home, "--skip-external")
                installed = json.loads((agent / "settings.json").read_text())["packages"]
                straw = [item for item in installed if "straw-boss" in item]
                self.assertEqual(len(straw), 1, straw)
                self.assertTrue(straw[0].startswith("npm:pi-straw-boss@"), straw)

    def test_a_root_variable_swaps_the_latest_commit_for_a_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            checkout = Path(directory)
            with mock.patch.dict("os.environ", {"PI_ANCHORLOOP_ROOT": str(checkout)}):
                with self.assertRaisesRegex(ValueError, "has no package.json"):
                    packages.anchorloop_source()
                (checkout / "package.json").write_text("{}")
                self.assertEqual(packages.anchorloop_source(), str(checkout.resolve()))
        unset = {key: value for key, value in os.environ.items() if key != "PI_ANCHORLOOP_ROOT"}
        with mock.patch.dict("os.environ", unset, clear=True):
            self.assertEqual(packages.anchorloop_source(), ANCHORLOOP_SOURCE)

    def test_leaving_a_checkout_override_removes_the_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home"
            checkout = Path(directory) / "anchorloop"
            checkout.mkdir()
            (checkout / "package.json").write_text("{}")
            agent = home / ".pi/agent"
            agent.mkdir(parents=True)
            (agent / "settings.json").write_text("{}")
            run_script("install.sh", home, "--skip-external", env={"PI_ANCHORLOOP_ROOT": str(checkout)})
            first = json.loads((agent / "settings.json").read_text())["packages"]
            self.assertEqual(anchorloop_entries(first), [{"source": str(checkout.resolve()), "extensions": ["-pi/ttsr.ts"]}])
            unset = {key: value for key, value in os.environ.items() if key != "PI_ANCHORLOOP_ROOT"}
            with mock.patch.dict("os.environ", unset, clear=True):
                run_script("install.sh", home, "--skip-external")
            second = json.loads((agent / "settings.json").read_text())["packages"]
            self.assertEqual(anchorloop_entries(second), [ANCHORLOOP_ENTRY])

    def test_previous_git_bridge_revision_is_restored(self):
        old = "git:github.com/wayne930242/pi-claude-bridge@old-commit"
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            agent = home / ".pi/agent"
            agent.mkdir(parents=True)
            (agent / "settings.json").write_text(json.dumps({"packages": [old, "npm:user-package"]}))
            run_script("install.sh", home, "--skip-external")
            installed = json.loads((agent / "settings.json").read_text())["packages"]
            self.assertNotIn(old, installed)
            self.assertEqual(sum("pi-claude-bridge" in item for item in installed), 1)
            run_script("uninstall.sh", home, "--skip-external")
            self.assertEqual(json.loads((agent / "settings.json").read_text())["packages"], [old, "npm:user-package"])

    def test_optional_plugins_are_managed_when_present_and_skipped_when_absent(self):
        variables = {"alpha": "PI_ALPHA_ROOT", "beta": "PI_BETA_ROOT"}
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            roots = {name: home / "checkouts" / name for name in variables}
            for root in roots.values():
                root.mkdir(parents=True)
                (root / "package.json").write_text("{}")
            overlay = home / "overlay"
            overlay.mkdir()
            (overlay / "overlay.json").write_text(json.dumps({"plugins": {name: {"name": name, "variable": variable, "path": "../none"} for name, variable in variables.items()}}))
            env = {"WEIHUNG_OVERLAY": str(overlay), **{variable: str(roots[name]) for name, variable in variables.items()}}
            agent = home / ".pi/agent"
            agent.mkdir(parents=True)
            for _ in range(2):
                run_script("install.sh", home, "--skip-external", env=env)
            installed = json.loads((agent / "settings.json").read_text())["packages"]
            for root in roots.values():
                self.assertEqual(installed.count(str(root.resolve())), 1)
            # The checkout goes away: the next install drops the entry instead of leaving Pi a missing package.
            (roots["beta"] / "package.json").unlink()
            result = run_script("install.sh", home, "--skip-external", env=env)
            self.assertIn("beta not found", result.stderr)
            installed = json.loads((agent / "settings.json").read_text())["packages"]
            self.assertNotIn(str(roots["beta"].resolve()), installed)
            self.assertIn(str(roots["alpha"].resolve()), installed)
            run_script("uninstall.sh", home, "--skip-external", env=env)
            settings = agent / "settings.json"
            remaining = json.loads(settings.read_text()).get("packages", []) if settings.exists() else []
            self.assertFalse([item for item in remaining if "checkouts" in str(item)])
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            overlay = home / "overlay"
            overlay.mkdir()
            (overlay / "overlay.json").write_text(json.dumps({"plugins": {name: {"name": name, "variable": variable, "path": "../none"} for name, variable in variables.items()}}))
            env = {"WEIHUNG_OVERLAY": str(overlay), **{variable: str(home / "missing" / name) for name, variable in variables.items()}}
            result = run_script("install.sh", home, "--skip-external", env=env)
            self.assertIn("alpha not found", result.stderr)
            self.assertIn("beta not found", result.stderr)
            installed = json.loads((home / ".pi/agent/settings.json").read_text())["packages"]
            self.assertFalse([item for item in installed if "checkouts" in str(item) or "/missing/" in str(item)])

    def test_external_git_switch_keeps_the_new_checkout(self):
        old = "git:github.com/wayne930242/pi-claude-bridge@old-commit"
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            agent = home / ".pi/agent"
            agent.mkdir(parents=True)
            settings = agent / "settings.json"
            settings.write_text(json.dumps({"packages": [old]}))
            removals = []

            def fake_run(args, _home):
                if args[0] == "npm":
                    fake_npm_install(args)
                if args[:2] == ["pi", "install"]:
                    current = json.loads(settings.read_text())
                    current.setdefault("packages", []).append(args[2])
                    settings.write_text(json.dumps(current))
                if args[:2] == ["pi", "remove"]:
                    removals.append(args[2])

            with mock.patch.object(external, "run", fake_run), mock.patch.object(external, "require"), \
                    mock.patch.object(resources, "install_statechart"):
                steps.install(home, skip_external=False, force=False)
            self.assertNotIn(old, json.loads(settings.read_text())["packages"])
            self.assertNotIn(old, removals)

    def test_external_install_takes_retired_packages_off_disk(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            agent = home / ".pi/agent"
            (agent / "npm").mkdir(parents=True)
            (agent / "npm/package.json").write_text(json.dumps({"dependencies": {"pi-phoenix-otel": "^0.2.0", "pi-intercom": "^0.18.0"}}))
            quotas = agent / "git/github.com/wayne930242/pi-quotas"
            quotas.mkdir(parents=True)
            settings = agent / "settings.json"
            settings.write_text(json.dumps({"packages": []}))
            uninstalled = []

            def fake_run(args, _home):
                if args[:2] == ["npm", "uninstall"]:
                    uninstalled.append(args[2:])
                elif args[0] == "npm":
                    fake_npm_install(args)
                if args[:2] == ["pi", "install"]:
                    current = json.loads(settings.read_text())
                    current.setdefault("packages", []).append(args[2])
                    settings.write_text(json.dumps(current))

            with mock.patch.object(external, "run", fake_run), mock.patch.object(external, "require"), \
                    mock.patch.object(resources, "install_statechart"):
                steps.install(home, skip_external=False, force=False)
            self.assertEqual(uninstalled, [["pi-phoenix-otel", "--prefix", str(agent / "npm"), "--legacy-peer-deps", "--allow-git=all"]])
            self.assertFalse(quotas.exists())

    def test_the_unattended_profile_filters_owned_packages_by_name_not_version(self):
        from pi_root.pins import PACKAGES, UNATTENDED_DROPS
        default = packages.owned_packages({})
        headless = packages.owned_packages({"profile": "unattended"})
        self.assertEqual(default, PACKAGES)
        self.assertEqual([p for p in PACKAGES if p not in headless], packages.profile_dropped({"profile": "unattended"}))
        self.assertEqual(len(PACKAGES) - len(headless), len(UNATTENDED_DROPS), "every drop names a pinned package")
        self.assertEqual(packages.profile_dropped({}), [])

    def test_claude_rules_opt_out_filters_the_package_and_composes_with_the_profile(self):
        from pi_root.pins import CLAUDE_RULES_PACKAGE, PACKAGES
        self.assertIn(CLAUDE_RULES_PACKAGE, packages.owned_packages({}))
        self.assertIn(CLAUDE_RULES_PACKAGE, packages.owned_packages({"claude_rules": True}))
        off = packages.owned_packages({"claude_rules": False})
        self.assertNotIn(CLAUDE_RULES_PACKAGE, off)
        self.assertEqual([CLAUDE_RULES_PACKAGE], packages.profile_dropped({"claude_rules": False}))
        self.assertEqual(len(PACKAGES) - 1, len(off))
        both = packages.owned_packages({"claude_rules": False, "profile": "unattended"})
        self.assertNotIn(CLAUDE_RULES_PACKAGE, both)
        self.assertEqual(len(both), len(packages.owned_packages({"profile": "unattended"})) - 1)

    def test_claude_rules_installs_by_default_and_the_opt_out_removes_it_and_persists(self):
        from pi_root.pins import CLAUDE_RULES_PACKAGE
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            settings = home / ".pi/agent/settings.json"
            marker = home / ".pi/agent/.weihung-agent-root.json"

            def installed() -> list:
                return json.loads(settings.read_text())["packages"]

            run_script("install.sh", home, "--skip-external", "--no-overlay")
            self.assertIn(CLAUDE_RULES_PACKAGE, installed(), "the default install keeps the extension")

            run_script("install.sh", home, "--skip-external", "--no-overlay", "--no-claude-rules")
            self.assertNotIn(CLAUDE_RULES_PACKAGE, installed(), "the opt-out removes an entry an earlier install added")
            self.assertIs(json.loads(marker.read_text())["claude_rules"], False)

            run_script("install.sh", home, "--skip-external", "--no-overlay")
            self.assertNotIn(CLAUDE_RULES_PACKAGE, installed(), "a bare run (the daily auto-update) keeps the opt-out")

            run_script("install.sh", home, "--skip-external", "--no-overlay", "--claude-rules")
            self.assertIn(CLAUDE_RULES_PACKAGE, installed(), "--claude-rules installs it again")
            self.assertIs(json.loads(marker.read_text())["claude_rules"], True)

    def test_a_fresh_opt_out_install_never_adds_claude_rules_and_uninstall_restores_a_prior_entry(self):
        from pi_root.pins import CLAUDE_RULES_PACKAGE
        prior = "npm:pi-code@0.0.1"
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            agent = home / ".pi/agent"
            agent.mkdir(parents=True)
            settings = agent / "settings.json"
            run_script("install.sh", home, "--skip-external", "--no-overlay", "--no-claude-rules")
            self.assertNotIn(CLAUDE_RULES_PACKAGE, json.loads(settings.read_text())["packages"])
            run_script("uninstall.sh", home, "--skip-external")
            self.assertNotIn(CLAUDE_RULES_PACKAGE, json.loads(settings.read_text()).get("packages", []))

        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            agent = home / ".pi/agent"
            agent.mkdir(parents=True)
            settings = agent / "settings.json"
            settings.write_text(json.dumps({"packages": [prior]}))
            run_script("install.sh", home, "--skip-external", "--no-overlay", "--no-claude-rules")
            self.assertNotIn(prior, json.loads(settings.read_text())["packages"])
            run_script("uninstall.sh", home, "--skip-external")
            self.assertIn(prior, json.loads(settings.read_text())["packages"], "uninstall puts back what the user had")

        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            result = run_script("install.sh", home, "--skip-external", "--no-overlay", "--no-claude-rules", "--claude-rules", check=False)
            self.assertNotEqual(result.returncode, 0, "the two flags cannot be combined")

    def test_restore_installs_the_source_and_preserves_the_users_pi_code_filters(self) -> None:
        prior = {"source": "npm:pi-code@0.0.1", "extensions": ["claude-rules"]}
        with tempfile.TemporaryDirectory() as directory:
            ctx = Context(Path(directory), {
                "previous_packages": [prior], "claude_rules": False, "integration_installed": False,
            })
            ctx.agent_dir.mkdir(parents=True)
            ctx.settings_path.write_text('{}')
            with mock.patch.object(external, "run", side_effect=self.fake_install_run(ctx.settings_path, [])) as run:
                packages.restore(ctx)
            run.assert_called_once_with(["pi", "install", prior["source"]], ctx.home)
            self.assertEqual(json.loads(ctx.settings_path.read_text())["packages"], [prior])

    def fake_install_run(self, settings: Path, removed: list[str]):
        real_run = external.run

        def fake_run(args, home):
            if args[0] == "npm":
                fake_npm_install(args)
            if args[0] in ("git", "curl") and args[:2] != ["git", "clone"]:
                real_run(args, home)
            if args[:2] == ["git", "clone"]:
                Path(args[-1]).joinpath(".git").mkdir(parents=True)
            if args[:2] == ["pi", "install"]:
                current = json.loads(settings.read_text()) if settings.exists() else {}
                current.setdefault("packages", []).append(args[2])
                settings.parent.mkdir(parents=True, exist_ok=True)
                settings.write_text(json.dumps(current))
            if args[:2] == ["pi", "remove"]:
                removed.append(args[2])
                current = json.loads(settings.read_text())
                current["packages"] = [value for value in current["packages"] if value != args[2]]
                settings.write_text(json.dumps(current))
        return fake_run

    @staticmethod
    def fake_capture(args, home, real_capture=external.capture):
        """Herdr and pi report nothing; git reports for real, since the statechart source is checked out by revision."""
        return real_capture(args, home) if args[0] == "git" else ""

    def assert_ttt_without_pi_skills(self, home: Path):
        agent = home / ".pi/agent"
        marker = json.loads((agent / ".weihung-agent-root.json").read_text())
        self.assertTrue((home / ".local/bin/ttt").is_symlink(), "ttt stays for Linear on an unattended computer")
        self.assertTrue((agent / "skills/managing-linear-tasks/SKILL.md").is_file())
        self.assertFalse((agent / "skills/pi-skills").exists() or (agent / "skills/pi-skills").is_symlink())
        self.assertFalse((home / ".local/share/weihung-agent-root/pi-skills").exists())
        self.assertNotIn("pi_skills_clone", marker)
        self.assertIn("ttt_prefix", marker)
        self.assertNotIn(".pi/agent/skills/pi-skills", marker["ported_resources"])
        self.assertFalse((home / ".agents/skills/statechart").is_symlink())
        self.assertFalse((home / ".local/share/weihung-agent-root/statechart").exists())
        self.assertNotIn("statechart_root", marker)
        self.assertNotIn(".agents/skills/statechart", marker["ported_resources"])

    def test_switching_to_unattended_removes_the_dropped_packages_pi_skills_and_statechart_but_keeps_ttt(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            settings = home / ".pi/agent/settings.json"
            removed = []
            with mock.patch.dict(os.environ, make_pin(home)), \
                    mock.patch.object(external, "run", self.fake_install_run(settings, removed)), \
                    mock.patch.object(external, "require"), mock.patch.object(external, "capture", self.fake_capture):
                steps.install(home, skip_external=False, force=False)
                self.assertTrue((home / ".pi/agent/skills/pi-skills").is_symlink())
                self.assertTrue((home / ".agents/skills/statechart/SKILL.md").is_file())
                steps.install(home, skip_external=False, force=False, profile="unattended")
            self.assertIn("npm:cc-safety-net@2.9.6", removed)
            self.assertNotIn("npm:pi-robot-hand@0.8.1", json.loads(settings.read_text())["packages"])
            self.assert_ttt_without_pi_skills(home)

    def test_a_fresh_unattended_install_brings_ttt_and_no_pi_skills(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            settings = home / ".pi/agent/settings.json"
            with mock.patch.dict(os.environ, make_pin(home)), \
                    mock.patch.object(external, "run", self.fake_install_run(settings, [])), \
                    mock.patch.object(external, "require"), mock.patch.object(external, "capture", self.fake_capture):
                steps.install(home, skip_external=False, force=False, profile="unattended")
                steps.install(home, skip_external=False, force=False, profile="unattended")
            self.assert_ttt_without_pi_skills(home)

    def test_an_external_install_without_herdr_on_path_fails_before_installing_anything(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            calls = []
            with mock.patch.object(external, "run", lambda args, _home: calls.append(args)), \
                    mock.patch.dict(os.environ, {"PATH": str(home)}):
                with self.assertRaisesRegex(ValueError, "herdr is not on PATH"):
                    steps.install(home, skip_external=False, force=False)
            self.assertEqual(calls, [])

    def test_team_toon_tack_installs_its_pinned_version_and_the_pin_tool_tracks_it(self):
        import importlib.util
        from pi_root import resources
        from pi_root.pins import TEAM_TOON_TACK
        self.assertRegex(TEAM_TOON_TACK, r"^team-toon-tack@\d+\.\d+\.\d+$")
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            calls = []

            def fake_run(args, _home):
                calls.append(args)
                fake_npm_install(args)

            with mock.patch.object(external, "run", fake_run):
                resources.install_ttt(home, {}, force=False)
        self.assertEqual([args[-1] for args in calls if args[:2] == ["npm", "install"]], [TEAM_TOON_TACK])
        spec = importlib.util.spec_from_file_location("pi_pins", Path(__file__).resolve().parents[1] / "scripts/pi-pins.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertIn("team-toon-tack", [pin.name for pin in module.collect_pins()])

    def test_a_herdr_plugin_pin_moves_only_when_its_folder_changed(self):
        import importlib.util
        import subprocess
        spec = importlib.util.spec_from_file_location("pi_pins", Path(__file__).resolve().parents[1] / "scripts/pi-pins.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertIn(("herdr", "wayne930242/pi-straw-boss/herdr-reaper"),
                      [(pin.kind, pin.name) for pin in module.collect_pins()])
        with tempfile.TemporaryDirectory() as directory:
            origin = Path(directory) / "owner/repo"
            (origin / "plugin").mkdir(parents=True)

            def git(*args: str) -> None:
                subprocess.run(["git", "-C", str(origin), *args], check=True, capture_output=True)

            git("init", "-q")

            def release(path: str, text: str, tag: str) -> None:
                (origin / path).write_text(text)
                git("add", path)
                git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", tag)
                git("tag", "-a", tag, "-m", tag)

            release("plugin/run.sh", "one", "v0.9.0")
            release("other.txt", "elsewhere", "v0.10.0")
            pin = module.Pin("herdr", "owner/repo/plugin", "v0.9.0")
            with mock.patch.object(module, "plugin_remote", lambda repository: str(Path(directory) / repository)):
                self.assertEqual(module.latest(pin), "v0.9.0")
                release("plugin/run.sh", "two", "v0.11.0")
                release("other.txt", "again", "v0.12.0")
                module._clones.clear()
                self.assertEqual(module.latest(pin), "v0.12.0")
        self.assertEqual(pin.quoted("v0.12.0"), '"owner/repo/plugin", "v0.12.0"')

    def test_the_fork_report_names_drift_closed_prs_and_a_return_to_npm(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("pi_pins", Path(__file__).resolve().parents[1] / "scripts/pi-pins.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(set(module.FORK_BRANCHES), {name for name, fork in module.FORKS.items() if not fork.pinned_by})
        for name, fork in module.FORKS.items():
            if not fork.pinned_by:
                self.assertRegex(module.fork_pin(name, fork), r"^[0-9a-f]{40}$")
        pinned = "a" * 40

        def fake(head, behind, states):
            def gh_api(path, _jq):
                if path == "repos/up/stream":
                    return "main"
                if path.startswith("repos/me/fork/compare/"):
                    return f"3 {behind}"
                if path.startswith("repos/me/fork/branches/"):
                    return head
                if path.startswith("repos/up/stream/tags"):
                    return "v1.2.0\nv1.10.0\nnightly"
                if path.startswith("repos/up/stream/pulls/"):
                    return states[int(path.rsplit("/", 1)[1])]
                if path.startswith("repos/up/stream/compare/v1.10.0..."):
                    return "behind" if path.endswith("...released") else "ahead"
                raise AssertionError(path)
            return gh_api

        def report(fork, head, behind, states):
            with mock.patch.object(module, "gh_api", fake(head, behind, states)), \
                 mock.patch.object(module, "fork_pin", lambda _name, _fork: pinned):
                return module.fork_report("github.com/me/fork", fork)

        lines, actions = report(module.Fork("x/y", "up/stream", (1, 2)), pinned, "0",
                                {1: "open -", 2: "merged unreleased"})
        self.assertIn("newest tag v1.10.0", lines[0])
        self.assertIn("  #2: merged, unreleased", lines)
        self.assertEqual(actions, [])
        _, actions = report(module.Fork("x/y", "up/stream", (1, 2), kept=(2,)), "b" * 40, "4",
                            {1: "closed -", 2: "closed -"})
        self.assertEqual(len(actions), 3)
        self.assertIn("bump github.com/me/fork", actions[0])
        self.assertIn("4 upstream commits missing", actions[1])
        self.assertIn("#1;", actions[2])
        self.assertNotIn("#2", actions[2])
        _, actions = report(module.Fork("x/y", "up/stream", (1,)), pinned, "0", {1: "merged released"})
        self.assertEqual(actions, ["upstream released every carried PR: return to the npm release (see pins.py)"])

    def test_auto_holds_pi_straw_boss_while_a_train_runs(self):
        # Installing a new pi-straw-boss restarts the sb server, which drops a live train's records (2026-11-21 07:42Z).
        import importlib.util
        import subprocess
        spec = importlib.util.spec_from_file_location("pi_pins", Path(__file__).resolve().parents[1] / "scripts/pi-pins.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            cli = Path(directory) / "cli.mjs"
            with mock.patch.object(module, "SB_CLI", Path(directory) / "missing.mjs"):
                self.assertIsNone(module.train_hold(), "no sb installed: no server, nothing to hold")
            cli.write_text("")
            done = lambda out, code=0: subprocess.CompletedProcess([], code, out, "boom")
            with mock.patch.object(module, "SB_CLI", cli):
                with mock.patch.object(module.subprocess, "run", lambda *a, **k: done('{"trains":[]}')):
                    self.assertIsNone(module.train_hold())
                with mock.patch.object(module.subprocess, "run", lambda *a, **k: done('{"trains":[{"project":"mc","app":"fe2","code":"2026-11-21-x"}]}')):
                    self.assertRegex(module.train_hold(), r"train mc/fe2 2026-11-21-x is live")
                with mock.patch.object(module.subprocess, "run", lambda *a, **k: done("", 1)):
                    self.assertRegex(module.train_hold(), r"train status could not be read")
        pins = [module.Pin("npm", "npm:pi-straw-boss", "1.0.0"), module.Pin("npm", "npm:pi-code", "1.0.0")]
        tried = []
        with mock.patch.object(module, "skip_reason", lambda: None), \
             mock.patch.object(module, "collect_pins", lambda: pins), \
             mock.patch.object(module, "latest_all", lambda chosen: ["2.0.0" for _ in chosen]), \
             mock.patch.object(module, "load_state", lambda: {"rejected": {}}), \
             mock.patch.object(module, "save_state", lambda state: tried.append(("state", state))), \
             mock.patch.object(module, "failing_tests", lambda: set()), \
             mock.patch.object(module, "notify", lambda message: tried.append(("notify", message))), \
             mock.patch.object(module, "attempt", lambda names, _failing: tried.append(("attempt", names))), \
             mock.patch.object(module, "train_hold", lambda: "train mc/fe2 2026-11-21-x is live"):
            module.auto()
        self.assertIn(("attempt", ["pi-code"]), tried, "the other pins still move")
        self.assertEqual(next(state for kind, state in tried if kind == "state"), {"rejected": {}}, "a held pin is not rejected")
        self.assertTrue(any(kind == "notify" and "Held pi-straw-boss@2.0.0" in message for kind, message in tried))
        # A train that starts while the tests run: attempt holds sb at the install, and auto must not report it updated (EIR-F001).
        tried.clear()
        late = lambda names, _failing: (tried.append(("attempt", names)), "Held pi-straw-boss@2.0.0: train mc/fe2 x is live")[1] if "pi-straw-boss" in names else None
        with mock.patch.object(module, "skip_reason", lambda: None), \
             mock.patch.object(module, "collect_pins", lambda: pins), \
             mock.patch.object(module, "latest_all", lambda chosen: ["2.0.0" for _ in chosen]), \
             mock.patch.object(module, "load_state", lambda: {"rejected": {}}), \
             mock.patch.object(module, "save_state", lambda state: tried.append(("state", state))), \
             mock.patch.object(module, "failing_tests", lambda: set()), \
             mock.patch.object(module, "notify", lambda message: tried.append(("notify", message))), \
             mock.patch.object(module, "attempt", late), \
             mock.patch.object(module, "train_hold", lambda: None):
            module.auto()
        note = next(message for kind, message in tried if kind == "notify")
        self.assertIn("Updated 1: pi-code.", note)
        self.assertIn("Held pi-straw-boss@2.0.0", note)
        self.assertEqual(next(state for kind, state in tried if kind == "state"), {"rejected": {}})

    def test_the_update_schedule_refuses_outside_macos(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("pi_pins", Path(__file__).resolve().parents[1] / "scripts/pi-pins.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with mock.patch.object(module.sys, "platform", "linux"):
            with self.assertRaisesRegex(ValueError, "provisioning playbook"):
                module.schedule()


if __name__ == "__main__":
    unittest.main()
