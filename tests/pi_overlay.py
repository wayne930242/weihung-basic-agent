"""An overlay checkout layered over this one: its skills, instruction additions, and the stale links of an earlier layout."""

import json
import os
import shutil
from unittest import mock
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from support.pi import ROOT, run_script
from pi_root.paths import MARKER


def make_overlay(base: Path, skills: tuple[str, ...] = ("extra-skill",)) -> Path:
    overlay = base / "overlay"
    for name in skills:
        (overlay / "skills" / name).mkdir(parents=True)
        (overlay / "skills" / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Test skill\n---\n")
    (overlay / "pi").mkdir(parents=True, exist_ok=True)
    (overlay / "pi/AGENTS.append.md").write_text("## Overlay\n\nOverlay-only instruction.\n")
    return overlay


class OverlayTests(unittest.TestCase):
    def test_mcp_overlay_lifecycle(self):
        from pi_root import configs
        from pi_root.context import Context
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            overlay = make_overlay(base)
            ctx = Context(base / 'home', {})
            path = configs.mcp_config_path(ctx.agent_dir)
            configs.apply_mcp(ctx)
            initial = json.loads(path.read_text())
            initial['mcpServers']['mine'] = {'command': 'before'}
            path.write_text(json.dumps(initial))
            src = overlay / 'pi/mcp.json'
            wanted = {'mine': {'command': 'after'}, 'extra': {'command': 'extra'}}
            src.write_text(json.dumps({'mcpServers': wanted}))
            with mock.patch.dict(os.environ, WEIHUNG_OVERLAY=str(overlay)):
                with self.assertRaisesRegex(ValueError, '--force'):
                    configs.apply_overlay_servers(ctx)
                ctx.force = True
                configs.apply_overlay_servers(ctx)
                merged = json.loads(path.read_text())
                self.assertEqual(merged['mcpServers'], initial['mcpServers'] | wanted)
                merged['mcpServers']['extra'] = {'command': 'edited'}
                path.write_text(json.dumps(merged))
                ctx.force = False
                with self.assertRaisesRegex(ValueError, 'extra'):
                    configs.apply_overlay_servers(ctx)
                ctx.force = True
                src.write_text(json.dumps({'mcpServers': {'extra': wanted['extra']}}))
                configs.apply_overlay_servers(ctx)
                self.assertEqual(json.loads(path.read_text())['mcpServers'], initial['mcpServers'] | {'extra': wanted['extra']})
                configs.restore_overlay_servers(ctx)
                self.assertEqual(json.loads(path.read_text()), initial)
                src.write_text(json.dumps({'mcpServers': {configs.CODEBASE_MEMORY: {}}}))
                with self.assertRaisesRegex(ValueError, 'managed by basic'):
                    configs.apply_overlay_servers(ctx)

    def test_an_overlay_shuttle_server_takes_the_place_of_basics(self):
        basic, theirs, own = ({"url": f"http://127.0.0.1:{port}/mcp"} for port in (9222, 9444, 9333))
        cases = (
            # the user's entry, the overlay's, whether Basic is installed first, what dropping the overlay leaves
            (own, theirs, False, own),
            (None, basic, False, basic),
            (None, theirs, True, basic),
        )
        for user, overlaid, installed_first, left in cases:
            with self.subTest(user=user, overlay=overlaid), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                home = base / "home"
                path = home / ".pi/agent/mcp-adapter.json"
                server = lambda: json.loads(path.read_text()).get("mcpServers", {}).get("shuttle") if path.exists() else None
                overlay = make_overlay(base)
                (overlay / "pi/mcp.json").write_text(json.dumps({"mcpServers": {"shuttle": overlaid}}))
                install = lambda *args: run_script("install.sh", home, "--skip-external", "--browser", "shuttle", *args)
                if user:
                    path.parent.mkdir(parents=True)
                    path.write_text(json.dumps({"mcpServers": {"shuttle": user}}))
                if installed_first:
                    install("--no-overlay")
                # Replacing the user's own entry is the overlay's rule, which needs --force; Basic's gives way without it.
                install("--overlay", str(overlay), *(("--force",) if user else ()))
                self.assertEqual(server(), overlaid)
                install("--no-overlay")
                self.assertEqual(server(), left)
                run_script("uninstall.sh", home, "--skip-external")
                self.assertEqual(server(), user)

    def test_an_edit_to_basics_shuttle_entry_survives_an_overlay(self):
        basic, theirs, own = ({"url": f"http://127.0.0.1:{port}/mcp"} for port in (9222, 9444, 9333))
        for overlaid, force in ((own, ()), (theirs, ("--force",))):
            with self.subTest(overlay=overlaid), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                home = base / "home"
                path = home / ".pi/agent/mcp-adapter.json"
                server = lambda: json.loads(path.read_text())["mcpServers"]["shuttle"]
                overlay = make_overlay(base)
                (overlay / "pi/mcp.json").write_text(json.dumps({"mcpServers": {"shuttle": overlaid}}))
                install = lambda *args: run_script("install.sh", home, "--skip-external", "--browser", "shuttle", *args)
                install("--no-overlay")
                self.assertEqual(server(), basic)
                config = json.loads(path.read_text())
                config["mcpServers"]["shuttle"] = own
                path.write_text(json.dumps(config))
                install("--overlay", str(overlay), *force)
                self.assertEqual(server(), overlaid)
                install("--no-overlay")
                self.assertEqual(server(), own)
                run_script("uninstall.sh", home, "--skip-external")
                self.assertEqual(server(), own)

    def test_an_overlay_shuttle_server_does_not_hide_an_adapter_shape_it_would_break(self):
        own = {"url": "http://127.0.0.1:9333/mcp"}
        for config, message in (({"mcp-servers": {"shuttle": own}}, "mcp-servers"), ({"mcpServers": None}, "must be an object")):
            with self.subTest(config=config), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                path = base / "home/.pi/agent/mcp-adapter.json"
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps(config))
                overlay = make_overlay(base)
                (overlay / "pi/mcp.json").write_text(json.dumps({"mcpServers": {"shuttle": own}}))
                result = run_script("install.sh", base / "home", "--skip-external", "--browser", "shuttle",
                                    "--overlay", str(overlay), "--check", check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_an_edit_after_a_stopped_shuttle_write_survives_an_overlay(self):
        from pi_root import configs
        from pi_root.context import Context
        from pi_root.jsonfile import read_json, write_json
        own = {"mcpServers": {"shuttle": {"url": "http://127.0.0.1:9333/mcp"}}}
        for after_write, retried in ((False, False), (False, True), (True, False), (True, True)):
            with self.subTest(after_write=after_write, retried=retried), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                home = base / "home"
                overlay = make_overlay(base)
                write_json(overlay / "pi/mcp.json", own)
                path = configs.mcp_config_path(Context(home, {}).agent_dir)
                load = lambda: Context(home, read_json(home / MARKER) or {"browser": "shuttle"})

                def apply():
                    ctx = load()
                    configs.apply_overlay_servers(ctx)
                    ctx.save()

                real_write = configs.write_or_remove

                def stop(target, value):
                    if after_write:
                        real_write(target, value)
                    raise InterruptedError

                with mock.patch.object(configs, "write_or_remove", stop), self.assertRaises(InterruptedError):
                    configs.apply_overlay_servers(load())
                write_json(path, own)
                if retried:
                    apply()
                with mock.patch.dict(os.environ, WEIHUNG_OVERLAY=str(overlay)):
                    apply()
                self.assertEqual(read_json(path), own)
                configs.restore_overlay_servers(load())
                self.assertEqual(read_json(path), own)

    def test_a_run_stopped_around_the_shuttle_write_keeps_the_entry_owned(self):
        from pi_root import configs
        from pi_root.context import Context
        from pi_root.jsonfile import read_json
        basic = configs.SHUTTLE_SERVER
        theirs = {"url": "http://127.0.0.1:9444/mcp"}
        for handoff, after_write in ((False, True), (False, False), (True, True), (True, False)):
            with self.subTest(handoff=handoff, after_write=after_write), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                home = base / "home"
                overlay = make_overlay(base)
                (overlay / "pi/mcp.json").write_text(json.dumps({"mcpServers": {"shuttle": theirs}}))
                ctx = Context(home, {"browser": "shuttle"})
                path = configs.mcp_config_path(ctx.agent_dir)
                server = lambda: read_json(path).get("mcpServers", {}).get("shuttle")
                load = lambda: Context(home, read_json(ctx.home / MARKER) or {"browser": "shuttle"})
                if handoff:  # an overlay's entry is in place, and dropping the overlay passes the name to basic
                    with mock.patch.dict(os.environ, WEIHUNG_OVERLAY=str(overlay)):
                        configs.apply_overlay_servers(ctx)
                        ctx.save()
                before = server()
                real_write = configs.write_or_remove

                def stop(target, value):
                    if after_write:
                        real_write(target, value)
                    raise InterruptedError

                with mock.patch.object(configs, "write_or_remove", stop), self.assertRaises(InterruptedError):
                    configs.apply_overlay_servers(load())
                self.assertEqual(server(), basic if after_write else before)
                retry = load()
                configs.apply_overlay_servers(retry)
                retry.save()
                self.assertEqual(server(), basic)
                configs.restore_overlay_servers(load())
                self.assertIsNone(server())

                # Stopped, then uninstalled without a retry.
                path.unlink(missing_ok=True)
                (home / MARKER).unlink()
                with mock.patch.object(configs, "write_or_remove", stop), self.assertRaises(InterruptedError):
                    configs.apply_overlay_servers(Context(home, {"browser": "shuttle"}))
                configs.restore_overlay_servers(load())
                self.assertIsNone(server())

    def test_uv_overlay_lifecycle(self):
        from pi_root import overlay_tools
        from pi_root.context import Context
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            overlay = make_overlay(base)
            ctx = Context(base / 'home', {})
            ctx.home.mkdir()
            src = overlay / 'overlay.json'
            uv = base / 'uv'
            uv.write_text('#!/bin/sh\necho "$*" >> "$HOME/log"\nif [ "$2" = list ]; then /bin/cat "$HOME/list"; fi\n')
            uv.chmod(0o755)
            listing = ctx.home / 'list'
            listing.write_text('prior v1\n- prior\n')
            with mock.patch.dict(os.environ, PATH=str(base), WEIHUNG_OVERLAY=str(overlay)):
                for bad in ('x>=1', 'x==1.*', 'x==banana', 'x==1 --foo'):
                    src.write_text(json.dumps({'uvTools': [bad]}))
                    with self.assertRaisesRegex(ValueError, 'exact'):
                        overlay_tools.apply(ctx)
                src.write_text(json.dumps({'uvTools': ['prior==1', 'mine==1', 'extra==1']}))
                ctx.skip_external = True
                overlay_tools.apply(ctx)
                self.assertFalse((ctx.home / 'log').exists())
                ctx.skip_external = False
                with mock.patch.dict(os.environ, PATH=''):
                    with self.assertRaisesRegex(ValueError, 'uv is not on PATH'):
                        overlay_tools.apply(ctx)
                overlay_tools.apply(ctx)
                listing.write_text('prior v1\nmine v1\nextra v1\n')
                src.write_text(json.dumps({'uvTools': ['mine==2']}))
                overlay_tools.apply(ctx)
                listing.write_text('prior v1\nmine v2\n')
                overlay_tools.restore(ctx)
                self.assertEqual((ctx.home / 'log').read_text().splitlines(), [
                    'tool list', 'tool install mine==1', 'tool install extra==1', 'tool list',
                    'tool install --force mine==2', 'tool uninstall extra', 'tool list', 'tool uninstall mine'])

    def test_flow_links_from_both_checkouts(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            home = base / "home"
            basic = shutil.copytree(ROOT, base / "basic", symlinks=True,
                                    ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__"))
            overlay = make_overlay(base)
            shared = basic / "pi/flows/shared.yaml"
            extra = overlay / "pi/flows/extra.yaml"
            for source in (shared, extra):
                source.parent.mkdir(exist_ok=True)
                source.write_text("steps: []\n")
            links = home / ".pi/agent/flows"
            # Absolute script paths select the disposable checkout in run_script.
            install = str(basic / "scripts/install.sh")
            env = {"WEIHUNG_OVERLAY": ""}
            duplicate = extra.with_name(shared.name)
            duplicate.touch()
            result = run_script(install, home, "--skip-external", "--overlay", str(overlay), env=env, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(str(duplicate), result.stderr)
            self.assertIn(str(shared), result.stderr)
            duplicate.unlink()
            run_script(install, home, "--skip-external", "--overlay", str(overlay), env=env)
            for source in (shared, extra):
                self.assertEqual((links / source.name).readlink(), source)
            run_script(install, home, "--skip-external", "--no-overlay", env=env)
            self.assertFalse((links / extra.name).is_symlink())
            self.assertEqual((links / shared.name).readlink(), shared)
            run_script(str(basic / "scripts/uninstall.sh"), home, "--skip-external", env=env)
            self.assertFalse((links / shared.name).is_symlink())

    def test_overlay_subagent_roles_link_beside_the_users_own(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            home = base / "home"
            overlay = make_overlay(base)
            role = overlay / "pi/agents/extra-worker.md"
            role.parent.mkdir()
            role.write_text("---\nname: extra-worker\ndescription: Test role\n---\n")
            links = home / ".pi/agent/agents"
            links.mkdir(parents=True)
            (links / "mine.md").write_text("mine\n")
            env = {"WEIHUNG_OVERLAY": ""}
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            self.assertEqual((links / role.name).readlink(), role)
            basic_role = ROOT / "pi/agents/pretraining-worker.md"
            self.assertEqual((links / basic_role.name).readlink(), basic_role)
            self.assertIn("\nmodel: openai-codex/gpt-6.3-astra\n", basic_role.read_text())
            self.assertIn("`pretraining-worker`", (home / ".pi/agent/AGENTS.md").read_text())
            duplicate = role.with_name(basic_role.name)
            duplicate.touch()
            result = run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("duplicate subagent role", result.stderr)
            duplicate.unlink()
            run_script("install.sh", home, "--skip-external", "--no-overlay", env=env)
            self.assertFalse((links / role.name).is_symlink())
            self.assertTrue((links / basic_role.name).is_symlink())
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            run_script("uninstall.sh", home, "--skip-external", env=env)
            self.assertEqual([path.name for path in links.iterdir()], ["mine.md"])
            self.assertEqual((links / "mine.md").read_text(), "mine\n")

    def test_overlay_skills_and_instructions_install_and_uninstall(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            home = base / "home"
            overlay = make_overlay(base)
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env={"WEIHUNG_OVERLAY": ""})
            self.assertEqual((home / ".agents/skills/extra-skill").readlink(), overlay.resolve() / "skills/extra-skill")
            self.assertEqual((home / ".agents/skills/going-to-sleep").readlink(), ROOT / "skills/going-to-sleep")
            text = (home / ".pi/agent/AGENTS.md").read_text()
            self.assertIn("Overlay-only instruction.", text)
            self.assertIn("## Model and dispatch", text)
            # A rerun changes nothing, and dropping the overlay's skill prunes its link.
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env={"WEIHUNG_OVERLAY": ""})
            (overlay / "skills/extra-skill/SKILL.md").unlink()
            (overlay / "skills/extra-skill").rmdir()
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env={"WEIHUNG_OVERLAY": ""})
            self.assertFalse((home / ".agents/skills/extra-skill").is_symlink())
            run_script("uninstall.sh", home, "--skip-external", "--overlay", str(overlay), env={"WEIHUNG_OVERLAY": ""})
            self.assertFalse((home / ".pi/agent/AGENTS.md").exists())
            self.assertFalse((home / ".agents/skills/going-to-sleep").exists())

    def test_overlay_model_providers_merge_into_models_json_and_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            home = base / "home"
            overlay = make_overlay(base)
            mine = {"baseUrl": "https://example.test/v1", "api": "openai-completions", "models": [{"id": "m"}]}
            (overlay / "pi/models.json").write_text(json.dumps({"providers": {"mine": mine}}))
            models = home / ".pi/agent/models.json"
            models.parent.mkdir(parents=True)
            user = {"baseUrl": "http://localhost:11434/v1", "api": "openai-completions", "models": [{"id": "x"}]}
            models.write_text(json.dumps({"providers": {"ollama": user}}))
            env = {"WEIHUNG_OVERLAY": ""}
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            self.assertEqual(json.loads(models.read_text())["providers"], {"ollama": user, "mine": mine})
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            # A hand edit of a managed provider stops the next install.
            edited = json.loads(models.read_text())
            edited["providers"]["mine"]["baseUrl"] = "https://elsewhere.test/v1"
            models.write_text(json.dumps(edited))
            with self.assertRaises(Exception):
                run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            models.write_text(json.dumps({"providers": {"ollama": user, "mine": mine}}))
            # Dropping the provider from the overlay removes it; the user's provider stays.
            (overlay / "pi/models.json").write_text(json.dumps({"providers": {}}))
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            self.assertEqual(json.loads(models.read_text())["providers"], {"ollama": user})
            (overlay / "pi/models.json").write_text(json.dumps({"providers": {"mine": mine}}))
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            run_script("uninstall.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            self.assertEqual(json.loads(models.read_text())["providers"], {"ollama": user})

    def test_overlay_claude_settings_merge_into_claude_settings_json_and_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            home = base / "home"
            overlay = make_overlay(base)
            (overlay / "claude").mkdir()
            source = overlay / "claude/settings.json"
            source.write_text(json.dumps({"language": "繁體中文", "env": {"REMIND": "中文提醒"}}))
            settings = home / ".claude/settings.json"
            settings.parent.mkdir(parents=True)
            settings.write_text(json.dumps({"language": "English", "env": {"MINE": "1"}, "model": "opus"}))
            env = {"WEIHUNG_OVERLAY": ""}
            # A value the user set by hand stops the install until it moves into the overlay or --force is given.
            with self.assertRaises(Exception):
                run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            run_script("install.sh", home, "--skip-external", "--force", "--overlay", str(overlay), env=env)
            merged = {"language": "繁體中文", "env": {"MINE": "1", "REMIND": "中文提醒"}, "model": "opus"}
            self.assertEqual(json.loads(settings.read_text()), merged)
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            # Dropping an entry from the overlay puts back what it replaced.
            source.write_text(json.dumps({"env": {"REMIND": "中文提醒"}}))
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            self.assertEqual(json.loads(settings.read_text())["language"], "English")
            run_script("uninstall.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            self.assertEqual(json.loads(settings.read_text()), {"language": "English", "env": {"MINE": "1"}, "model": "opus"})

    def test_overlay_trusted_dirs_merge_into_trust_json_and_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            home = base / "home"
            overlay = make_overlay(base)
            (overlay / "pi/trust.json").write_text(json.dumps({"trusted": ["~/.herdr/worktrees", "/opt/w"]}))
            trust = home / ".pi/agent/trust.json"
            trust.parent.mkdir(parents=True)
            trust.write_text(json.dumps({"/opt/w": False, "/p": True}))
            env = {"WEIHUNG_OVERLAY": ""}
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            worktrees = str(home / ".herdr/worktrees")
            self.assertEqual(json.loads(trust.read_text()), {"/opt/w": True, "/p": True, worktrees: True})
            # Dropping a directory puts back its earlier decision.
            (overlay / "pi/trust.json").write_text(json.dumps({"trusted": ["~/.herdr/worktrees"]}))
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            self.assertEqual(json.loads(trust.read_text()), {"/opt/w": False, "/p": True, worktrees: True})
            run_script("uninstall.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            self.assertEqual(json.loads(trust.read_text()), {"/opt/w": False, "/p": True})

    def test_a_later_run_without_an_overlay_keeps_the_recorded_one(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            home = base / "home"
            overlay = make_overlay(base)
            plugin = base / "plugin"
            plugin.mkdir()
            (plugin / "package.json").write_text("{}")
            (overlay / "overlay.json").write_text(json.dumps({"plugins": {"gamma": {"name": "gamma", "variable": "PI_GAMMA_ROOT", "path": "../plugin"}}}))
            env = {"WEIHUNG_OVERLAY": "", "PI_GAMMA_ROOT": str(plugin)}
            agent = home / ".pi/agent"
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env=env)
            self.assertEqual(json.loads((agent / ".weihung-agent-root.json").read_text())["overlay"], str(overlay.resolve()))
            before = (agent / "AGENTS.md").read_text()
            settings = json.loads((agent / "settings.json").read_text())
            self.assertIn(str(plugin.resolve()), settings["packages"])
            # The auto-update and any manual rerun call the public installer bare: the layer stays.
            run_script("install.sh", home, "--skip-external", env=env)
            self.assertEqual((agent / "AGENTS.md").read_text(), before)
            self.assertIn("Overlay-only instruction.", before)
            self.assertEqual((home / ".agents/skills/extra-skill").readlink(), overlay.resolve() / "skills/extra-skill")
            self.assertEqual(json.loads((agent / "settings.json").read_text()), settings)
            # --no-overlay drops it, and the next bare run stays without it.
            run_script("install.sh", home, "--skip-external", "--no-overlay", env=env)
            self.assertNotIn("Overlay-only instruction.", (agent / "AGENTS.md").read_text())
            self.assertFalse((home / ".agents/skills/extra-skill").is_symlink())
            self.assertNotIn(str(plugin.resolve()), json.loads((agent / "settings.json").read_text())["packages"])
            run_script("install.sh", home, "--skip-external", env=env)
            self.assertNotIn("Overlay-only instruction.", (agent / "AGENTS.md").read_text())

    def test_a_bare_uninstall_removes_the_recorded_overlay_even_when_its_checkout_is_gone(self):
        for checkout_gone in (False, True):
            with tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                home = base / "home"
                overlay = make_overlay(base)
                plugin = base / "plugin"
                plugin.mkdir()
                (plugin / "package.json").write_text("{}")
                (overlay / "overlay.json").write_text(json.dumps({"plugins": {"gamma": {"name": "gamma", "variable": "PI_GAMMA_ROOT", "path": "../plugin"}}}))
                env = {"WEIHUNG_OVERLAY": "", "PI_GAMMA_ROOT": str(plugin)}
                agent = home / ".pi/agent"
                agent.mkdir(parents=True)
                (agent / "settings.json").write_text(json.dumps({"packages": ["npm:user-package"], "theme": "light"}))
                (agent / "AGENTS.md").write_text("user instructions\n")
                run_script("install.sh", home, "--skip-external", "--force", "--overlay", str(overlay), env=env)
                if checkout_gone:
                    shutil.rmtree(overlay)
                run_script("uninstall.sh", home, "--skip-external", env=env)
                self.assertEqual((agent / "AGENTS.md").read_text(), "user instructions\n")
                self.assertEqual(json.loads((agent / "settings.json").read_text()), {"packages": ["npm:user-package"], "theme": "light"})
                self.assertFalse([path for path in (home / ".agents").rglob("*") if path.is_symlink()])
                self.assertFalse((agent / "rules").exists())

    def test_a_recorded_overlay_that_is_gone_stops_a_bare_install(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            home = base / "home"
            overlay = make_overlay(base)
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), env={"WEIHUNG_OVERLAY": ""})
            shutil.rmtree(overlay)
            result = run_script("install.sh", home, "--skip-external", env={"WEIHUNG_OVERLAY": ""}, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("--no-overlay", result.stderr)
            run_script("install.sh", home, "--skip-external", "--no-overlay", env={"WEIHUNG_OVERLAY": ""})

    def test_a_skill_in_both_checkouts_stops_the_install(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            overlay = make_overlay(base, ("going-to-sleep",))
            result = run_script("install.sh", base / "home", "--skip-external", "--overlay", str(overlay), env={"WEIHUNG_OVERLAY": ""}, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("going-to-sleep exists in both", result.stderr)

    def test_the_profile_and_the_overlay_are_both_kept_by_a_bare_run(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            home = base / "home"
            overlay = make_overlay(base)
            run_script("install.sh", home, "--skip-external", "--overlay", str(overlay), "--profile", "unattended")
            run_script("install.sh", home, "--skip-external")
            marker = json.loads((home / ".pi/agent/.weihung-agent-root.json").read_text())
            self.assertEqual(marker["profile"], "unattended")
            self.assertEqual(marker["overlay"], str(overlay.resolve()))
            text = (home / ".pi/agent/AGENTS.md").read_text()
            self.assertIn("unattended", text.splitlines()[0])
            self.assertIn("Overlay-only instruction.", text, "the overlay still appends to the unattended text")
            run_script("uninstall.sh", home, "--skip-external")
            self.assertFalse((home / ".pi/agent/.weihung-agent-root.json").exists())


if __name__ == "__main__":
    unittest.main()
