"""Antigravity CLI (agy): the cc-safety-net plugin, on a machine that has agy on PATH.

Only the default profile installs it: the unattended profile drops cc-safety-net with the other desktop packages, and a switch to
it takes the plugin back out.

The cc-safety-net pin selects the installer that runs (`npx -y cc-safety-net@<pin> install --agy-cli`). That installer runs
`agy plugin install` on the upstream `plugin` branch, whatever it holds at the time, so the step then reads the installed plugin's
version and fails when it is not the pin's: a plugin this install added goes back out, one the user had stays.
"""

import json
import shutil
import sys
from pathlib import Path

from . import external, unattended
from .context import Context
from .packages import package_id, package_source
from .paths import AGY_SAFETY_NET_PLUGIN
from .pins import PACKAGES

AGY = "agy"
SAFETY_NET_ID = "npm:cc-safety-net"
SAFETY_NET_PREINSTALLED = "agy_safety_net_preinstalled"


def on_path() -> bool:
    return shutil.which(AGY) is not None


# Folders an install may create under a home without Antigravity's; uninstall removes the ones it created once they are empty.
CREATED_DIRS = (Path(".gemini"), Path(".gemini/config"), Path(".gemini/config/plugins"))
CREATED_DIRS_KEY = "agy_created_dirs"


def note_created_dirs(ctx: Context) -> None:
    """Record, before a write, which of Antigravity's folders do not exist yet."""
    created = ctx.state.setdefault(CREATED_DIRS_KEY, [])
    created.extend(str(path) for path in CREATED_DIRS if not (ctx.home / path).exists() and str(path) not in created)
    ctx.save()


def remove_created_dirs(ctx: Context) -> None:
    """Remove the folders install created, deepest first, while they are empty."""
    created = ctx.state.get(CREATED_DIRS_KEY, [])
    for name in sorted(created, key=len, reverse=True):
        path = ctx.home / name
        if path.is_dir() and not path.is_symlink() and not any(path.iterdir()):
            path.rmdir()
        if not path.exists():
            created.remove(name)
    if not created:
        ctx.state.pop(CREATED_DIRS_KEY, None)
    ctx.save()


def installed_plugin_version(home: Path) -> str | None:
    try:
        return json.loads((home / AGY_SAFETY_NET_PLUGIN / ".antigravity-plugin/plugin.json").read_text()).get("version")
    except (OSError, ValueError, AttributeError):
        return None


def safety_net_spec() -> str:
    """The npm spec of the pinned pi package, so the agy plugin's installer runs the same release."""
    [source] = [package_source(entry) for entry in PACKAGES if package_id(entry, Path()) == SAFETY_NET_ID]
    return source.removeprefix("npm:")


def apply_safety_net(ctx: Context) -> None:
    """Install the plugin through the pinned release's own installer (`agy plugin install`, PreToolUse on run_command and manage_task)."""
    if ctx.skip_external:
        return
    if not on_path():
        print("agy is not on PATH; skipped the cc-safety-net plugin for Antigravity CLI.", file=sys.stderr)
        return
    if unattended.is_unattended(ctx.profile):
        restore_safety_net(ctx)
        return
    note_created_dirs(ctx)
    if SAFETY_NET_PREINSTALLED not in ctx.state:
        ctx.state[SAFETY_NET_PREINSTALLED] = (ctx.home / AGY_SAFETY_NET_PLUGIN).is_dir()
        ctx.save()
    spec = safety_net_spec()
    external.run(["npx", "-y", spec, "install", "--agy-cli"], ctx.home)
    pinned = spec.rsplit("@", 1)[1]
    found = installed_plugin_version(ctx.home)
    if found != pinned:
        added = not ctx.state[SAFETY_NET_PREINSTALLED]
        if added:
            restore_safety_net(ctx)
        raise ValueError(f"the cc-safety-net plugin agy installed is {found or 'unreadable'}, not the pinned {pinned}: its installer "
                         "takes the plugin from the upstream plugin branch. "
                         + ("This install took it back out" if added else "It was there before this install, so it stays")
                         + "; bump the npm:cc-safety-net pin to the plugin's release and rerun.")


def restore_safety_net(ctx: Context) -> None:
    """Uninstall the plugin install added; one the user had before stays. Its uninstaller leaves other hooks.json groups alone."""
    if ctx.skip_external or SAFETY_NET_PREINSTALLED not in ctx.state or not on_path():
        return
    if not ctx.state[SAFETY_NET_PREINSTALLED]:
        external.run(["npx", "-y", safety_net_spec(), "uninstall", "--agy-cli"], ctx.home)
    ctx.state.pop(SAFETY_NET_PREINSTALLED)
    remove_created_dirs(ctx)
