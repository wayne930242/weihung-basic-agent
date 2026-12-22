"""A fresh machine has neither an anchorloop checkout nor the optional plugins an overlay declares."""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from support.statechart import make_pin

ROOT = Path(__file__).resolve().parent.parent
ANCHORLOOP_PACKAGE = "npm:pi-anchorloop@3.17.0"
LEDGER_PACKAGE = "npm:pi-todo-ledger@0.22.2"
MONITOR_PACKAGE = "npm:pi-todo-monitor@0.2.0"
PINS = (ROOT / "scripts/pi_root/pins.py").read_text()


def pinned(pattern: str) -> tuple[str, ...]:
    match = re.search(pattern, PINS)
    assert match, pattern
    return match.groups()


STRAW_BOSS = pinned(r'"(npm:pi-straw-boss@[^"]+)"')[0]
AGENT_DESKTOP = pinned(r'AGENT_DESKTOP = "([^"]+)"')[0]
SAFETY_NET = pinned(r'"npm:(cc-safety-net@[^"]+)"')[0]
# Each Herdr plugin as (id, repository path, tag).
HERDR_PLUGINS = [match[:3] for match in re.findall(r'\("(wayne930242\.[^"]+)", "([^"]+)", "([^"]+)", "([^"]+)"\)', PINS)]
assert [plugin_id for plugin_id, _, _ in HERDR_PLUGINS] == ["wayne930242.straw-boss", "wayne930242.straw-boss-reaper"], HERDR_PLUGINS
STRAW_BOSS_PLUGIN_ID, *STRAW_BOSS_PLUGIN = HERDR_PLUGINS[0]
HERDR_WEB_UI_ID = "devswha.herdr-web-ui"


def write(path, content, executable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    if executable:
        path.chmod(0o755)


def run(script: str, home: Path, env: dict[str, str], *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(ROOT / "scripts" / script), "--home", str(home), *args],
                          env=env, check=check, capture_output=True, text=True)


with tempfile.TemporaryDirectory(prefix="pi-fresh-machine-") as temporary:
    base = Path(temporary)
    home = base / "home"
    bin_dir = base / "bin"
    calls = base / "pi-calls.log"
    npm_calls = base / "npm-calls.log"
    cli = bin_dir / "playwriter"
    invoked = base / "playwriter-invoked"
    write(cli, f"#!/bin/sh\ntouch '{invoked}'\nexit 1\n", True)
    fixture = base / "team-toon-tack"
    write(fixture / "skills/managing-linear-tasks/SKILL.md", "---\nname: managing-linear-tasks\ndescription: Test skill\n---\n")
    write(fixture / "commands/ttt-status.md", "# ttt status\n")
    write(bin_dir / "npm", """#!/usr/bin/env python3
import os, shutil, sys
from pathlib import Path
args = sys.argv[1:]
with open(os.environ['TEST_NPM_CALLS'], 'a') as log:
    log.write(' '.join(args) + '\\n')
if args[:1] == ['ls']:
    sys.exit(1)
if '--prefix' in args:
    prefix = Path(args[args.index('--prefix') + 1])
    shutil.copytree(os.environ['TEST_TTT_FIXTURE'], prefix / 'node_modules/team-toon-tack', dirs_exist_ok=True)
    cli = prefix / 'node_modules/.bin/ttt'
    cli.parent.mkdir(parents=True, exist_ok=True)
    cli.write_text('#!/bin/sh\\n')
    cli.chmod(0o755)
""", True)
    pi_skills = base / "pi-skills"
    write(pi_skills / "brave-search/SKILL.md", "---\nname: brave-search\ndescription: Test skill\n---\n")
    subprocess.run(["git", "init", "-q", str(pi_skills)], check=True)
    subprocess.run(["git", "-C", str(pi_skills), "add", "."], check=True)
    subprocess.run(["git", "-C", str(pi_skills), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "fixture"], check=True)
    # An optional plugin whose `pi` calls fail must not stop the install or uninstall.
    # Log the npm 12 allow-git setting on every call, including removals that rebuild an older package tree.
    allow_git = base / "pi-allow-git.log"
    write(bin_dir / "pi", f"#!/bin/sh\necho \"$@\" >> '{calls}'\necho \"${{npm_config_allow_git:-unset}} $*\" >> '{allow_git}'\n"
          "case \"$*\" in */beta) exit 1;; esac\n", True)
    overlay = base / "overlay"
    write(overlay / "overlay.json", '{"plugins": {"alpha": {"name": "alpha", "variable": "PI_ALPHA_ROOT", "path": "../no-alpha"}, "beta": {"name": "beta", "variable": "PI_BETA_ROOT", "path": "../no-beta"}}}')
    herdr_calls = base / "herdr-calls"
    herdr_plugins = base / "herdr-plugins"
    # Real herdr exits 1 when asked to remove a plugin it does not have, so the installed plugins decide what
    # `plugin list` reports.
    write(bin_dir / "herdr", f"""#!/bin/sh
echo "$@" >> '{herdr_calls}'
state='{herdr_plugins}'
case "$1 $2" in
  'plugin list')
    if [ -f "$state" ]; then cat "$state"; else echo 'No plugins installed.'; fi
    ;;
  'plugin install')
    case "$3" in */herdr-reaper) id=wayne930242.straw-boss-reaper;; *) id=wayne930242.straw-boss;; esac
    echo "- $id (Straw Boss) enabled [github:$3@$5]" >> "$state"
    echo "  config: /config/$id" >> "$state"
    ;;
  'plugin uninstall')
    if grep -q -- "- $3 (" "$state" 2>/dev/null; then grep -v -e "- $3 (" -e "/config/$3$" "$state" > "$state.new"; mv "$state.new" "$state"; else echo "plugin not installed: $3" >&2; exit 1; fi
    ;;
esac
""", True)
    # Antigravity CLI: a fake agy, and a fake npx standing in for the pinned cc-safety-net installer, which puts the plugin
    # where `agy plugin install` would.
    npx_calls = base / "npx-calls.log"
    write(bin_dir / "agy", "#!/bin/sh\nexit 0\n", True)
    # The upstream plugin branch's manifest, read before the installer runs; a file fixture keeps the test offline.
    upstream_manifest = base / "upstream-plugin.json"
    write(upstream_manifest, json.dumps({"name": "cc-safety-net", "version": SAFETY_NET.split("@")[1]}))
    write(bin_dir / "npx", f"""#!/bin/sh
echo "$@" >> '{npx_calls}'
plugin="$HOME/.gemini/config/plugins/cc-safety-net"
case "$*" in
  *' install --agy-cli') mkdir -p "$plugin/.antigravity-plugin"
    printf '{{"name": "cc-safety-net", "version": "{SAFETY_NET.split("@")[1]}"}}' > "$plugin/.antigravity-plugin/plugin.json";;
  *' uninstall --agy-cli') rm -rf "$plugin";;
esac
""", True)
    env = {**{key: value for key, value in os.environ.items() if key != "npm_config_allow_git"}, "HOME": str(home), "PATH": f"{bin_dir}:{os.environ['PATH']}",
           "WEIHUNG_OVERLAY": str(overlay), "PI_AGY_PLUGIN_MANIFEST_URL": upstream_manifest.as_uri(),
           "TEST_TTT_FIXTURE": str(fixture), "PI_SKILLS_GIT": str(pi_skills), "TEST_NPM_CALLS": str(npm_calls), **make_pin(base)}
    agent = home / ".pi/agent"
    marker = agent / ".weihung-agent-root.json"
    write(home / ".local/bin/codebase-memory-mcp", "#!/bin/sh\n", True)

    result = run("install.sh", home, env, "--no-herdr", "--with-herdr", check=False)
    assert result.returncode and "--no-herdr" in result.stderr and "--with-herdr" in result.stderr, result.stderr
    assert not agent.exists() and not (home / ".agents").exists() and not npm_calls.exists()

    result = run("install.sh", home, env)
    assert "alpha" in result.stderr and "skipped" in result.stderr, result.stderr
    assert not (agent / "alpha.json").exists()
    assert "beta not found" in result.stderr, result.stderr
    assert f"install {ANCHORLOOP_PACKAGE}" in calls.read_text().splitlines()
    installed = json.loads((agent / "settings.json").read_text())["packages"]
    assert {"source": ANCHORLOOP_PACKAGE, "extensions": ["-pi/ttsr.ts"]} in installed
    assert ANCHORLOOP_PACKAGE not in installed
    for pin in (LEDGER_PACKAGE, MONITOR_PACKAGE):
        assert calls.read_text().splitlines().count(f"install {pin}") == 1, calls.read_text()
        assert installed.count(pin) == 1, installed
    assert "install npm:pi-loop-monitor" not in calls.read_text(), calls.read_text()
    assert f"install {STRAW_BOSS}" in calls.read_text().splitlines()
    assert STRAW_BOSS in json.loads((agent / "settings.json").read_text())["packages"]
    assert "playwriter" not in npm_calls.read_text()
    assert json.loads(marker.read_text())["browser"] == "ego-lite"
    assert "ego-browser skill" in (home / ".gemini/config/AGENTS.md").read_text()
    assert f"install -g {AGENT_DESKTOP} --allow-scripts=agent-desktop" in npm_calls.read_text().splitlines()
    assert f"all install {STRAW_BOSS}" in allow_git.read_text().splitlines()
    assert npx_calls.read_text().splitlines() == [f"-y {SAFETY_NET} install --agy-cli"], npx_calls.read_text()
    assert (home / ".gemini/config/AGENTS.md").is_file()
    assert "codebase-memory-mcp" in json.loads((home / ".gemini/config/mcp_config.json").read_text())["mcpServers"]
    assert all(line.startswith("all ") for line in allow_git.read_text().splitlines()), allow_git.read_text()
    # Opt-in owns the CLI. A marker from before the selector migrates to ego, once, even after a config-only run.
    run("install.sh", home, env, "--browser", "playwriter")
    assert "playwriter skill" in (home / ".gemini/config/AGENTS.md").read_text()
    assert "install -g playwriter@0.16.0" in npm_calls.read_text().splitlines()
    state = json.loads(marker.read_text())
    assert state.pop("browser") == "playwriter" and state["playwriter_preinstalled"] is False
    marker.write_text(json.dumps(state))
    run("install.sh", home, env, "--skip-external")
    assert "uninstall -g playwriter" not in npm_calls.read_text()
    run("install.sh", home, env)
    assert "playwriter_preinstalled" not in json.loads(marker.read_text())
    assert npm_calls.read_text().splitlines().count("uninstall -g playwriter") == 1
    # Each Herdr plugin is installed at its pinned tag, once: a second install finds them there.
    plugin_installs = [f"plugin install {repo} --ref {ref} --yes" for _, repo, ref in HERDR_PLUGINS]
    assert [line for line in herdr_calls.read_text().splitlines() if line.startswith("plugin ") and line != "plugin list"] == plugin_installs
    run("install.sh", home, env)
    assert all(herdr_calls.read_text().splitlines().count(line) == 1 for line in plugin_installs)
    # A plugin at another tag is replaced, and the other plugin, whose id begins with its id, stays as it is.
    reaper = next(line for line in herdr_plugins.read_text().splitlines() if "herdr-reaper@" in line)
    write(herdr_plugins, f"- {STRAW_BOSS_PLUGIN_ID} (Straw Boss) enabled [github:{STRAW_BOSS_PLUGIN[0]}@v0.0.1]\n{reaper}\n")
    logged = len(herdr_calls.read_text().splitlines())
    run("install.sh", home, env)
    assert [line for line in herdr_calls.read_text().splitlines()[logged:] if line.startswith("plugin ") and line != "plugin list"] == [
        f"plugin uninstall {STRAW_BOSS_PLUGIN_ID}", plugin_installs[0]]
    assert f"github:{STRAW_BOSS_PLUGIN[0]}@{STRAW_BOSS_PLUGIN[1]}" in herdr_plugins.read_text()
    # Uninstall removes the plugins install added.
    run("uninstall.sh", home, env)
    assert npx_calls.read_text().splitlines()[-1] == f"-y {SAFETY_NET} uninstall --agy-cli", npx_calls.read_text()
    assert not (home / ".gemini").exists(), sorted(str(path) for path in (home / ".gemini").rglob("*"))
    assert not any(plugin_id in herdr_plugins.read_text() for plugin_id, _, _ in HERDR_PLUGINS)
    assert npm_calls.read_text().splitlines().count("uninstall -g playwriter") == 1
    run("install.sh", home, env, "--browser", "playwriter")

    plugin = base / "plugins/beta"
    write(plugin / "package.json", "{}")
    env = {**env, "PI_BETA_ROOT": str(plugin)}
    result = run("install.sh", home, env)
    assert f"could not run pi install for {plugin.resolve()}" in result.stderr, result.stderr
    assert str(plugin.resolve()) in json.loads((agent / "settings.json").read_text())["packages"]
    result = run("uninstall.sh", home, env)
    assert f"could not run pi remove for {plugin.resolve()}" in result.stderr, result.stderr
    assert npm_calls.read_text().splitlines().count("uninstall -g playwriter") == 2
    assert npm_calls.read_text().splitlines().count("install -g playwriter@0.16.0") == 3
    assert "uninstall -g agent-desktop" in npm_calls.read_text().splitlines()
    assert f"remove {ANCHORLOOP_PACKAGE}" in calls.read_text().splitlines()
    assert f"remove {STRAW_BOSS}" in calls.read_text().splitlines()

    # herdr web ui is retired: an earlier install that added the plugin removes it once, one the user had stays.
    for preinstalled, removed in ((False, True), (True, False)):
        run("install.sh", home, env)
        write(herdr_plugins, f"- {HERDR_WEB_UI_ID} (herdr web ui) enabled\n")
        state = json.loads(marker.read_text())
        marker.write_text(json.dumps({**state, "herdr_web_ui_preinstalled": preinstalled}))
        logged = len(herdr_calls.read_text().splitlines())
        run("install.sh", home, env)
        uninstalled = f"plugin uninstall {HERDR_WEB_UI_ID}" in herdr_calls.read_text().splitlines()[logged:]
        assert uninstalled == removed, (preinstalled, uninstalled)
        assert "herdr_web_ui_preinstalled" not in json.loads(marker.read_text())
        run("uninstall.sh", home, env)
        herdr_plugins.unlink(missing_ok=True)

    # No Herdr calls on a fresh opt-out, the scheduled bare reinstall, or uninstall, even with herdr on PATH.
    before = herdr_calls.read_bytes()
    bare = {**env, "WEIHUNG_OVERLAY": ""}
    run("install.sh", home, bare, "--overlay", str(overlay), "--no-herdr")
    # A user-owned Playwriter is neither reinstalled nor removed by the ego route.
    marker.write_text(json.dumps({**json.loads(marker.read_text()), "playwriter_preinstalled": True}))
    before_npm = npm_calls.read_bytes()
    run("install.sh", home, bare, "--keep-playwriter-cli")
    run("install.sh", home, bare)
    assert json.loads(marker.read_text())["playwriter_preinstalled"] is True
    run("install.sh", home, bare, "--release-playwriter-cli")
    run("install.sh", home, bare)
    state = json.loads(marker.read_text())
    assert state["overlay"] == str(overlay.resolve()) and state["integration_installed"] is False
    assert STRAW_BOSS in json.loads((agent / "settings.json").read_text())["packages"]
    assert json.loads((agent / "herdr-agents/config.json").read_text())["models"]
    run("uninstall.sh", home, bare)
    assert b"playwriter" not in npm_calls.read_bytes()[len(before_npm):]
    assert herdr_calls.read_bytes() == before

    # Unattended still defaults to Herdr. Opting out defers retirement and preserves ownership until uninstall.
    write(herdr_plugins, f"- {STRAW_BOSS_PLUGIN_ID} (Straw Boss) enabled [github:{STRAW_BOSS_PLUGIN[0]}@{STRAW_BOSS_PLUGIN[1]}]\n")
    before_npm = npm_calls.read_bytes()
    run("install.sh", home, env, "--profile", "unattended", "--browser", "playwriter")
    assert b"playwriter" not in npm_calls.read_bytes()[len(before_npm):]
    assert herdr_calls.read_bytes()[len(before):].startswith(b"integration install pi\n")
    state = json.loads(marker.read_text())
    marker.write_text(json.dumps({**state, "herdr_web_ui_preinstalled": False}))
    write(herdr_plugins, herdr_plugins.read_text() + f"- {HERDR_WEB_UI_ID} (herdr web ui) enabled\n")
    before = herdr_calls.read_bytes()
    run("install.sh", home, env, "--no-herdr")
    assert herdr_calls.read_bytes() == before
    assert json.loads(marker.read_text())["herdr_web_ui_preinstalled"] is False
    run("install.sh", home, env, "--with-herdr")
    run("install.sh", home, env)
    resumed = herdr_calls.read_bytes()[len(before):].decode().splitlines()
    assert resumed.count("integration install pi") == 2 and f"plugin uninstall {HERDR_WEB_UI_ID}" in resumed
    before = herdr_calls.read_bytes()
    run("install.sh", home, env, "--no-herdr")
    assert herdr_calls.read_bytes() == before
    # Hide both the fixture CLI and any real Herdr. Neither entry point may start restoring the home.
    missing = {**env, "PATH": f"{bin_dir}:/usr/bin:/bin", "WEIHUNG_PYTHON": sys.executable}
    (bin_dir / "herdr").rename(bin_dir / "herdr.hidden")
    links = [agent / "rules", *home.glob(".agents/skills/*"), *agent.glob("flows/*")]
    targets = {link: link.readlink() for link in links if link.is_symlink()}
    assert agent / "rules" in targets and len(targets) > 1
    files = (marker, agent / "settings.json", agent / "AGENTS.md", agent / "herdr-agents/config.json", calls, npm_calls, npx_calls)
    snapshot = {path: path.read_bytes() for path in files}
    for command in (["bash", str(ROOT / "scripts/uninstall.sh")], [sys.executable, str(ROOT / "scripts/pi-target.py"), "uninstall"]):
        result = subprocess.run([*command, "--home", str(home)], env=missing, capture_output=True, text=True)
        assert result.returncode and "herdr" in result.stderr, result.stderr
        assert all(link.is_symlink() and link.readlink() == target for link, target in targets.items()), result.stderr
        assert all(path.read_bytes() == data for path, data in snapshot.items()), result.stderr
        assert "PATH" in result.stderr and "retry" in result.stderr, result.stderr
    (bin_dir / "herdr.hidden").rename(bin_dir / "herdr")
    run("uninstall.sh", home, env)
    assert not marker.exists() and not (agent / "rules").is_symlink()
    assert b"integration uninstall pi" in herdr_calls.read_bytes()[len(before):]
    assert STRAW_BOSS_PLUGIN_ID in herdr_plugins.read_text() and HERDR_PLUGINS[1][0] not in herdr_plugins.read_text()

    # pi-pins.py auto runs this same install: an upstream plugin ahead of the pin, or an unreachable one, skips the installer
    # with one warning and the install still succeeds.
    write(upstream_manifest, json.dumps({"name": "cc-safety-net", "version": "99.0.0"}))
    for url, expected in ((upstream_manifest.as_uri(), "99.0.0"), ((base / "offline.json").as_uri(), "could not read")):
        logged = len(npx_calls.read_text().splitlines())
        result = run("install.sh", home, {**env, "PI_AGY_PLUGIN_MANIFEST_URL": url})
        assert expected in result.stderr and "no guard" in result.stderr, result.stderr
        assert len(npx_calls.read_text().splitlines()) == logged, npx_calls.read_text()
        run("uninstall.sh", home, env)

    # Keep the active CLI through a switch, scheduled bare installs and profile changes.
    run("install.sh", home, env, "--browser", "playwriter")
    before_cli = cli.read_bytes()
    before_npm = npm_calls.stat().st_size

    def playwriter_calls() -> list[str]:
        return [line for line in npm_calls.read_bytes()[before_npm:].decode().splitlines() if "playwriter" in line]

    for args in [("--browser", "ego-lite", "--keep-playwriter-cli"), (), ("--profile", "unattended"),
                 ("--profile", "default", "--browser", "ego-lite"), ()]:
        # pi-pins.py uses the bare command for both update and rollback.
        subprocess.run(["bash", str(ROOT / "scripts/install.sh"), *args], env=bare, check=True, capture_output=True)
        state = json.loads(marker.read_text())
        assert state["browser"] == "ego-lite" and state["keep_playwriter_cli"] is True
        assert state["playwriter_preinstalled"] is False
        assert "playwriter" not in (agent / "AGENTS.md").read_text().lower()
        assert not playwriter_calls() and cli.read_bytes() == before_cli and not invoked.exists()
    # Legacy selection resumes the pin without reclassifying the managed CLI as user-owned.
    run("install.sh", home, env, "--browser", "playwriter")
    state = json.loads(marker.read_text())
    assert state["browser"] == "playwriter" and "keep_playwriter_cli" not in state
    assert state["playwriter_preinstalled"] is False
    assert playwriter_calls() == ["install -g playwriter@0.16.0"]
    # A pre-selector marker can also opt in during a configuration-only upgrade.
    del state["browser"]
    marker.write_text(json.dumps(state))
    before_npm = npm_calls.stat().st_size
    run("install.sh", home, env, "--browser", "ego-lite", "--keep-playwriter-cli", "--skip-external")
    run("install.sh", home, env)
    assert not playwriter_calls()
    run("install.sh", home, env, "--release-playwriter-cli")
    run("install.sh", home, env)
    state = json.loads(marker.read_text())
    assert "keep_playwriter_cli" not in state and "playwriter_preinstalled" not in state
    assert playwriter_calls() == ["uninstall -g playwriter"] and not invoked.exists()
    print("pi fresh machine: pass")
