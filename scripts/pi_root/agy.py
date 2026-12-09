"""Antigravity CLI (agy): the cc-safety-net plugin, on a machine that has agy on PATH.

Only the default profile installs it: the unattended profile drops cc-safety-net with the other desktop packages, and a switch to
it takes the plugin back out.

The cc-safety-net pin selects the installer that runs (`npx -y cc-safety-net@<pin> install --agy-cli`). That installer runs
`agy plugin install` on the upstream `plugin` branch, whatever it holds at the time, so the step first reads that branch's
plugin version. Only when it equals the pin does the installer run; otherwise, or when the branch cannot be read, the step keeps
whatever plugin is installed and warns. Nothing here fails the install: a newer upstream plugin, a network outage or a failing
installer must never stop `install.sh`, take the guard away, or make `pi-pins.py auto` reject a pin.
"""

import json
import os
import re
import subprocess
import shutil
import sys
from pathlib import Path

from . import external, unattended
from .context import Context
from .jsonfile import write_json
from .packages import package_id, package_source
from .paths import AGY_PLUGIN_MANIFEST_URL, AGY_PLUGIN_MANIFEST_URL_VARIABLE, AGY_SAFETY_NET_PLUGIN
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


HOOKS = Path(".gemini/config/hooks.json")
MAESTRO_GROUP = "maestro-agy"
# The hook entry cc-safety-net wrote into hooks.json before it shipped a plugin; its installer removes it.
LEGACY_HOOK = re.compile(r"cc-safety-net(?:\.js)?\s+hook\s+(?:\S+\s+)*(?:--agy-cli|-ac)(?:\s|[\"']|$)")
PREVIOUS_HOOKS, INSTALLED_HOOKS = "previous_agy_hooks", "installed_agy_hooks"


def read_text(path: Path) -> str | None:
    return path.read_text() if path.is_file() else None


def record_legacy_hook(ctx: Context, before: str | None) -> None:
    """Keep the hooks.json the installer rewrote when it dropped a legacy entry, so uninstall can give it back."""
    after = read_text(ctx.home / HOOKS)
    if PREVIOUS_HOOKS in ctx.state or before is None or after == before or not LEGACY_HOOK.search(before):
        return
    ctx.state[PREVIOUS_HOOKS], ctx.state[INSTALLED_HOOKS] = before, after
    ctx.save()


def write_maestro_groups(ctx: Context, groups: dict, *, keep_file: bool) -> None:
    """Carry our own group change through a matching legacy snapshot; user edits still invalidate it."""
    path = ctx.home / HOOKS
    tracks_legacy = PREVIOUS_HOOKS in ctx.state and read_text(path) == ctx.state[INSTALLED_HOOKS]
    if keep_file or groups:
        write_json(path, groups)
    else:
        path.unlink(missing_ok=True)
    if tracks_legacy:
        previous = json.loads(ctx.state[PREVIOUS_HOOKS])
        installed = json.loads(ctx.state[INSTALLED_HOOKS] or "{}")
        # If the plugin removed a legacy entry inside this group itself, keep that original until uninstall.
        if previous.get(MAESTRO_GROUP) == installed.get(MAESTRO_GROUP):
            if MAESTRO_GROUP in groups:
                previous[MAESTRO_GROUP] = groups[MAESTRO_GROUP]
            else:
                previous.pop(MAESTRO_GROUP, None)
        ctx.state[PREVIOUS_HOOKS] = json.dumps(previous, indent=2, ensure_ascii=False) + "\n"
        ctx.state[INSTALLED_HOOKS] = read_text(path)
        ctx.save()


def restore_legacy_hook(ctx: Context) -> None:
    previous, installed = ctx.state.pop(PREVIOUS_HOOKS, None), ctx.state.pop(INSTALLED_HOOKS, None)
    if previous is None:
        return
    path = ctx.home / HOOKS
    if read_text(path) == installed:
        path.write_text(previous)
    else:
        print(f"{path} changed since install; the legacy cc-safety-net hook it held before stays out.", file=sys.stderr)


def upstream_plugin_version(home: Path) -> str | None:
    """The version the upstream plugin branch would install now, or None when it cannot be read."""
    url = os.environ.get(AGY_PLUGIN_MANIFEST_URL_VARIABLE, AGY_PLUGIN_MANIFEST_URL)
    try:
        version = json.loads(external.capture(["curl", "-fsSL", "--max-time", "10", url], home)).get("version")
    except (ValueError, AttributeError, OSError):
        return None
    return version if isinstance(version, str) else None


def warn(message: str) -> None:
    print(f"cc-safety-net for Antigravity CLI: {message}", file=sys.stderr)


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
        restore_safety_net(ctx, switching=True)
        return
    spec = safety_net_spec()
    pinned = spec.rsplit("@", 1)[1]
    upstream = upstream_plugin_version(ctx.home)
    if upstream != pinned:
        installed = installed_plugin_version(ctx.home)
        branch = f"the upstream plugin branch is at {upstream}" if upstream else "could not read the upstream plugin branch's version"
        kept = (f"kept the installed plugin {installed}" if installed else "agy has no guard until the pin and the plugin match")
        warn(f"skipped the installer: {branch}, the pin is {pinned}; {kept}.")
        return
    note_created_dirs(ctx)
    if SAFETY_NET_PREINSTALLED not in ctx.state:
        ctx.state[SAFETY_NET_PREINSTALLED] = (ctx.home / AGY_SAFETY_NET_PLUGIN).is_dir()
        ctx.save()
    hooks_before = read_text(ctx.home / HOOKS)
    try:
        external.run(["npx", "-y", spec, "install", "--agy-cli"], ctx.home)
    except (subprocess.CalledProcessError, OSError) as error:
        installed = installed_plugin_version(ctx.home)
        warn(f"the installer failed ({error}); "
             + (f"kept the installed plugin {installed}." if installed else "agy has no guard until an install succeeds."))
        return
    record_legacy_hook(ctx, hooks_before)
    if (found := installed_plugin_version(ctx.home)) != pinned:
        # The branch moved between the check and the install; the next run with a matching pin settles it.
        warn(f"the plugin agy installed is {found or 'unreadable'}, not the pinned {pinned}; kept it.")


def restore_safety_net(ctx: Context, *, switching: bool = False) -> None:
    """Uninstall the plugin install added; one the user had before stays. Its uninstaller leaves other hooks.json groups alone."""
    if ctx.skip_external or SAFETY_NET_PREINSTALLED not in ctx.state or not on_path():
        return
    if not ctx.state[SAFETY_NET_PREINSTALLED]:
        try:
            external.run(["npx", "-y", safety_net_spec(), "uninstall", "--agy-cli"], ctx.home)
        except (subprocess.CalledProcessError, OSError) as error:
            # The plugin is left behind. A switch to the unattended profile keeps the record, so its next run tries again;
            # an uninstall drops the marker with it, so it names the command that removes the plugin by hand.
            fix = "the next run tries again" if switching else f"remove it by hand with `npx {safety_net_spec()} uninstall --agy-cli`"
            warn(f"the uninstaller failed ({error}); left the plugin behind, {fix}.")
            return
        # The legacy hook guarded agy before the plugin did; with the plugin gone it comes back.
        restore_legacy_hook(ctx)
    ctx.state.pop(PREVIOUS_HOOKS, None)
    ctx.state.pop(INSTALLED_HOOKS, None)
    ctx.state.pop(SAFETY_NET_PREINSTALLED)
    remove_created_dirs(ctx)
