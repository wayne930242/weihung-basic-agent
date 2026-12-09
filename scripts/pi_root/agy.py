"""Antigravity CLI (agy): the cc-safety-net plugin, on a machine that has agy on PATH.

Only the default profile installs it: the unattended profile drops cc-safety-net with the other desktop packages, and a switch to
it takes the plugin back out.
"""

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
    if SAFETY_NET_PREINSTALLED not in ctx.state:
        ctx.state[SAFETY_NET_PREINSTALLED] = (ctx.home / AGY_SAFETY_NET_PLUGIN).is_dir()
        ctx.save()
    external.run(["npx", "-y", safety_net_spec(), "install", "--agy-cli"], ctx.home)


def restore_safety_net(ctx: Context) -> None:
    """Uninstall the plugin install added; one the user had before stays. Its uninstaller leaves other hooks.json groups alone."""
    if ctx.skip_external or SAFETY_NET_PREINSTALLED not in ctx.state or not on_path():
        return
    if not ctx.state[SAFETY_NET_PREINSTALLED]:
        external.run(["npx", "-y", safety_net_spec(), "uninstall", "--agy-cli"], ctx.home)
    ctx.state.pop(SAFETY_NET_PREINSTALLED)
    ctx.save()
