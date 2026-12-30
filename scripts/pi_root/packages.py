"""Pi packages: identity, the packages this repository owns, and the install step that also brings the tools they need."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import browser, external, resources, unattended
from .context import Context, State
from .jsonfile import read_json, write_json
from .paths import (
    ANCHORLOOP_ROOT_VARIABLE,
    LOCAL_PACKAGE,
    MARKER,
    optional_plugins,
    overlay_root,
)
from .pins import (
    AGENT_DESKTOP,
    ANCHORLOOP_PACKAGE,
    CLAUDE_RULES_PACKAGE,
    HERDR_PLUGINS,
    MONITOR_PACKAGE,
    PACKAGES,
    PINNED_GIT,
    PLAYWRITER,
    RETIRED_COMPACTION,
    RETIRED_SOURCES,
    UPSTREAM_MONITOR,
)

Package = str | dict


def package_source(value: Package) -> str:
    return value["source"] if isinstance(value, dict) else value


def git_url_path(path: str) -> str:
    """Match URL dot segments, including encoded dots, without merging distinct empty segments."""
    parts: list[str] = []
    for part in path.split("/"):
        decoded = unquote(part)
        if decoded == "..":
            if parts:
                parts.pop()
        elif decoded != ".":
            parts.append(part)
    return "/".join(parts).lstrip("/")


def git_id(source: str) -> str | None:
    """Pi keys Git packages by host/path, independent of transport, credentials and ref."""
    source = source.strip()
    if source.startswith("git:"):
        url = source[4:].strip()
        if url.startswith("github:"):
            url = "//github.com/" + url[7:]
        elif url.startswith("git@"):
            url = "//" + url.replace(":", "/", 1)
        elif "://" not in url and not url.startswith("//"):
            # Pi accepts both git:owner/repo and git:host/owner/repo.
            path = url.partition("@")[0].partition("#")[0].rstrip("/")
            url = ("//github.com/" if path.count("/") == 1 and ":" not in path else "//") + url
    elif source.startswith(("https://", "http://", "ssh://")):
        url = source
    else:
        return None
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    host = parsed.hostname
    path = git_url_path(parsed.path).partition("@")[0]
    if host in ("github.com", "www.github.com"):
        host = "github.com"
        # Hosted SSH shorthand can put the owner after a colon instead of a slash.
        suffix = parsed.netloc.rpartition("@")[2].partition(":")[2]
        if suffix and not suffix.isdigit():
            path = f"{suffix}/{path}"
        path = unquote(path).rstrip("/").removesuffix(".git")
        parts = path.split("/")
        if len(parts) >= 3 and parts[2] == "tree":
            path = "/".join(parts[:2])
    if not host or "/" not in path:
        return None
    return f"git:{host}/{path.removesuffix('.git')}"


def npm_name(spec: str) -> str:
    """The package name of an npm spec such as `name@1.2.3` or `@scope/name@1.2.3`."""
    at = spec.find("@", 1)
    return spec[:at] if at > 0 else spec


def package_id(value: Package, agent_dir: Path) -> str:
    source = package_source(value)
    if source.startswith("npm:"):
        # Pi identifies npm packages by name, so a pinned spec replaces its unpinned predecessor.
        return "npm:" + npm_name(source.removeprefix("npm:").strip())
    return git_id(source) or str((agent_dir / source).resolve())


# The only upstream pin basic wrote. A different version or a settings object can be a user's own edit.
LEGACY_MONITOR_PIN = f"{UPSTREAM_MONITOR}@0.2.8"
FORK_MONITOR = package_id(MONITOR_PACKAGE, Path())
MONITOR_IDS = {UPSTREAM_MONITOR, FORK_MONITOR}


def user_monitor(ctx: Context, current: list[Package]) -> Package | None:
    """Return the original monitor, or a custom declaration added after install."""
    saved = [p for p in ctx.state.get("previous_packages", []) if package_id(p, ctx.agent_dir) in MONITOR_IDS]
    where = str(ctx.settings_path) if ctx.first_install else f"previous_packages in {ctx.home / MARKER}"
    if not saved:
        # The fork pin can advance before the next install. Basic writes strings; an object carries the user's filters.
        for package in [*current, *ctx.state.get("retired_packages", [])]:
            identity = package_id(package, ctx.agent_dir)
            if identity == UPSTREAM_MONITOR and package != LEGACY_MONITOR_PIN:
                saved.append(package)
            elif identity == FORK_MONITOR and isinstance(package, dict):
                saved.append(package)
        where = str(ctx.settings_path)
    if len({package_id(p, ctx.agent_dir) for p in saved}) > 1:
        raise ValueError(f"{UPSTREAM_MONITOR} and {FORK_MONITOR} register the same tools; keep only one in {where} and retry")
    return saved[0] if saved else None


def unique_packages(values: list[Package], agent_dir: Path) -> list[Package]:
    seen = set()
    result = []
    for value in values:
        identity = package_id(value, agent_dir)
        if identity not in seen:
            seen.add(identity)
            result.append(value)
    return result


def obsolete_pin(value: Package) -> bool:
    identity = package_id(value, Path())
    return identity in RETIRED_SOURCES or (identity in PINNED_GIT and package_source(value) != PINNED_GIT[identity])


KEEP_CHECKOUT = ("git:github.com/wayne930242/pi-herdr-agents",)


def remove_retired_installs(agent_dir: Path, home: Path) -> None:
    """Take retired packages out of pi's npm and git roots: retiring one drops it from settings, after which `pi remove` no longer finds it."""
    npm_root = agent_dir / "npm"
    installed = read_json(npm_root / "package.json").get("dependencies", {})
    for source in RETIRED_SOURCES:
        if source.startswith("npm:"):
            spec = source.removeprefix("npm:")
            name = spec[:spec.find("@", 1)] if spec.find("@", 1) > 0 else spec
            if name in installed:
                # pi uninstalls with --legacy-peer-deps too; without it a stale peer range elsewhere fails the uninstall.
                # Rebuilding an older tree can refetch Git dependencies, which npm 12 blocks by default (see external.run).
                external.run(["npm", "uninstall", name, "--prefix", str(npm_root), "--legacy-peer-deps", "--allow-git=all"], home)
        elif source in KEEP_CHECKOUT:
            # Running sessions that loaded it before the switch launch their children from this checkout; it leaves settings now
            # and the disk once every session has reloaded onto pi-straw-boss's host.
            continue
        elif (checkout := agent_dir / "git" / source.removeprefix("git:").split("@")[0]).is_dir():
            shutil.rmtree(checkout)


def anchorloop_source() -> str:
    """The pinned anchorloop release, or the checkout PI_ANCHORLOOP_ROOT names for testing."""
    value = os.environ.get(ANCHORLOOP_ROOT_VARIABLE)
    if not value:
        return ANCHORLOOP_PACKAGE
    root = Path(value).expanduser().resolve()
    if not (root / "package.json").is_file():
        raise ValueError(f"{ANCHORLOOP_ROOT_VARIABLE}={value} has no package.json; point it at a checkout or unset it to use {ANCHORLOOP_PACKAGE}")
    return str(root)



def plugin_source(name: str, variable: str, default: Path) -> str | None:
    root = Path(os.environ.get(variable, default)).resolve()
    if (root / "package.json").is_file():
        return str(root)
    print(f"{name} not found at {root}; skipped. Set {variable} to the plugin checkout and rerun to add it.", file=sys.stderr)
    return None


def dropped_ids(state: State) -> set[str]:
    """The package ids this install leaves out: the recorded profile's drops, and claude-rules once the install opted out of it."""
    dropped = unattended.dropped_ids(state.get("profile"))
    if state.get("claude_rules", True) is False:
        dropped.add(package_id(CLAUDE_RULES_PACKAGE, Path()))
    return dropped


def owned_packages(state: State) -> list[Package]:
    """PACKAGES minus the recorded profile's drops and an opted-out claude-rules."""
    dropped = dropped_ids(state)
    return [package for package in PACKAGES if package_id(package, Path()) not in dropped]


def profile_dropped(state: State) -> list[Package]:
    """The PACKAGES entries this install leaves out."""
    dropped = dropped_ids(state)
    return [package for package in PACKAGES if package_id(package, Path()) in dropped]


def plugin_keys(state: State) -> list[str]:
    """The overlay's optional plugins, including those the install recorded from an overlay that is gone now."""
    return list(dict.fromkeys([*state.get("overlay_plugins", []), *optional_plugins()]))


def local_packages(state: State) -> list[Package]:
    return [state.get("anchorloop", ANCHORLOOP_PACKAGE), LOCAL_PACKAGE, *(state[key] for key in plugin_keys(state) if state.get(key))]


def without_upstream_ttsr(package: Package) -> Package:
    """Prefer Straw Boss's TTSR over an older anchorloop copy. Keep an explicit user choice; Straw Boss then stands down."""
    entry = package if isinstance(package, dict) else {"source": package}
    extensions = entry.get("extensions")
    upstream = "pi/ttsr.ts"
    if extensions == [] or any(pattern.lstrip("+-!") == upstream for pattern in extensions or []):
        return entry
    return {**entry, "extensions": [*(extensions or []), f"-{upstream}"]}


# How a `managed_packages` record stands to settings: an install put the entry there; the user took it out since; or it may
# be missing for another reason (a profile, an option, another source, an unfinished run), which is never a removal.
INSTALLED, REMOVED, AWAY = "installed", "removed", "away"
ANCHORLOOP = package_id(ANCHORLOOP_PACKAGE, Path())


def record_key(ctx: Context, value: Package) -> str:
    """The package id, and one key for anchorloop as npm release, git install or checkout."""
    identity = package_id(value, ctx.agent_dir)
    forms = [ctx.state["anchorloop"], *ctx.state.get("latest_displaced", [])]
    return ANCHORLOOP if identity in {package_id(form, ctx.agent_dir) for form in forms} else identity


def package_filters(value: Package | None) -> dict:
    return {key: filters for key, filters in value.items() if key != "source"} if isinstance(value, dict) else {}


def changed_filters(value: Package | None, own: dict) -> dict:
    return {key: filters for key, filters in package_filters(value).items() if filters != own.get(key)}


def narrowed(value: object, own: list[str] | None) -> object:
    """Keep "only these" in a filter the installer starts with `!**`.

    Earlier installers wrote plain paths. `pi config` drops the path it switches, and its lone `+` or `-` pattern then loads
    every other file of the package.
    """
    if not own or own[0] != "!**" or not isinstance(value, list):
        return value
    if value == [pattern[1:] for pattern in own[1:]]:
        return own
    return ["!**", *value] if value and all(pattern.startswith(("+", "-")) for pattern in value) else value


def managed_entry(ctx: Context, package: Package, current: Package | None) -> Package:
    """The installer's entry with the user's filters, recorded as installed. `current` is the entry settings hold."""
    records = ctx.state["managed_packages"]
    key = record_key(ctx, package)
    record = records.get(key, {"own": {}, "user": {}, "status": AWAY})
    own = package_filters(without_upstream_ttsr(package) if key == ANCHORLOOP else package)
    # An entry that was away comes back plain, so its filters come from the record.
    user = {**(record["user"] if record["status"] == AWAY else {}), **changed_filters(current, record["own"])}
    user = {name: narrowed(value, own.get(name)) for name, value in user.items()}
    user = {name: value for name, value in user.items() if value != own.get(name)}
    records[key] = {"own": own, "user": user, "status": INSTALLED}
    source = package_source(package)
    if current is not None and not source.startswith(("npm:", "git:")):
        # Registry and git specs are written as declared; `pi install` records a local path relative to the agent directory.
        source = package_source(current)
    entry = {"source": source, **own, **user} if own or user else source
    return without_upstream_ttsr(entry) if key == ANCHORLOOP else entry


def record_changes(ctx: Context, settings: dict, asked_for: list[Package]) -> None:
    """Record what the user removed or filtered since the last install, before this run changes settings itself."""
    state, agent_dir = ctx.state, ctx.agent_dir
    records = state.setdefault("managed_packages", {})
    present: dict[str, Package] = {}
    for value in settings.get("packages", []):
        present.setdefault(record_key(ctx, value), value)
    asked = {record_key(ctx, value) for value in asked_for}
    owned = {package_id(value, agent_dir) for value in owned_packages(state) + local_packages(state)}
    known = {record_key(ctx, value) for value in [*PACKAGES, *local_packages(state)]}
    # `pi remove` leaves an empty list; settings without one were reset, and an unfinished uninstall removed entries itself.
    reset = "packages" not in settings or state.get("uninstalling", False)
    for key in [*records, *(key for key in present if key in known and key not in records)]:
        record = records.setdefault(key, {"own": {}, "user": {}, "status": AWAY})
        entry = present.get(key)
        # A failed switch from the upstream monitor puts that one back in the fork's place.
        switching = key == FORK_MONITOR and UPSTREAM_MONITOR in present
        if entry is not None:
            record["user"] = changed_filters(entry, record["own"])
            if record["status"] == REMOVED or package_id(entry, agent_dir) not in owned:
                record["status"] = AWAY
        elif record["status"] == INSTALLED and not switching:
            record.update(user={}, status=AWAY if reset else REMOVED)
        if switching or (record["status"] == REMOVED and key in asked):
            record["status"] = AWAY


def is_removed(ctx: Context, package: Package) -> bool:
    return ctx.state["managed_packages"].get(record_key(ctx, package), {}).get("status") == REMOVED


def pi_install(ctx: Context, package: Package) -> None:
    """Install one package and give its entry its filters at once, so a run that stops later leaves none unfiltered."""
    external.run(["pi", "install", package_source(package)], ctx.home)
    settings = read_json(ctx.settings_path)
    entries = settings.get("packages", [])
    for index, value in enumerate(entries):
        if package_id(value, ctx.agent_dir) == package_id(package, ctx.agent_dir):
            entries[index] = managed_entry(ctx, package, value)
            write_json(ctx.settings_path, settings)
            ctx.save()
            return


def plan(ctx: Context, asked_for: list[Package] | None = None) -> None:
    """Record which package sources this run uses, what settings held before the first install, and what the user changed since.

    `asked_for` names packages an option of this run asks to have again.
    """
    state = ctx.state
    # A source that changed form (checkout to npm or back, or the git install aaaav had before 1.0, or pi-aaaav before its rename) leaves settings;
    # so does a straw-boss checkout from before Straw Boss moved to the pi-straw-boss npm package, and a local pi-herdr-agents
    # checkout an earlier install took from PI_HERDR_AGENTS_ROOT before pi-straw-boss became the subagent host.
    # Old checkouts stay recorded until a run completes, so a run that fails midway still removes them on the next one.
    sources = {"anchorloop": anchorloop_source()}
    state["latest_displaced"] = [old for old in dict.fromkeys([*state.get("latest_displaced", []), state.pop("straw_boss", None), state.pop("aaaav", None),
                                 *state.pop("herdr_agents_displaced", []), state.pop("herdr_agents", None),
                                 *(state.get(key) for key in sources)]) if old and old not in sources.values()]
    state.update(sources)
    declared = optional_plugins()
    for key in plugin_keys(state):
        if key in declared and (source := plugin_source(*declared[key])):
            state[key] = source
        elif key in state:
            ctx.gone_plugins.append(state.pop(key))
    state["overlay_plugins"] = list(declared)
    settings = read_json(ctx.settings_path)
    current = settings.get("packages", [])
    state.setdefault("previous_packages", current)
    user_monitor(ctx, current)
    state.setdefault("retired_packages", [package for package in current if obsolete_pin(package)])
    state.setdefault("integration_installed", not ctx.first_install)
    record_changes(ctx, settings, asked_for or [])


# Each desktop CLI records whether it was present before Basic installed it.
GLOBAL_CLIS = ((PLAYWRITER, "playwriter_preinstalled"), (AGENT_DESKTOP, "agent_desktop_preinstalled"))
# npm 12 runs no install script unless allowScripts covers it; agent-desktop's postinstall links its native binary, without
# which the CLI only prints how to allow it.
SCRIPTED_CLIS = ("agent-desktop",)


def install_global_clis(ctx: Context) -> None:
    for spec, preinstalled in GLOBAL_CLIS:
        name = npm_name(spec)
        if spec == PLAYWRITER and browser.selected(ctx.state) != browser.PLAYWRITER:
            if ctx.state.get("keep_playwriter_cli"):
                continue
            # A legacy install or a --skip-external switch can leave the CLI behind.
            if preinstalled in ctx.state:
                if ctx.state[preinstalled] is False:
                    external.run(["npm", "uninstall", "-g", name], ctx.home)
                del ctx.state[preinstalled]
                ctx.save()
            continue
        if unattended.is_unattended(ctx.profile):
            continue
        if preinstalled not in ctx.state:
            listed = subprocess.run(["npm", "ls", "-g", "--depth=0", name], capture_output=True, check=False,
                                    env=external.environment(ctx.home))
            ctx.state[preinstalled] = listed.returncode == 0
            ctx.save()
        allow = [f"--allow-scripts={name}"] if name in SCRIPTED_CLIS else []
        external.run(["npm", "install", "-g", spec, *allow], ctx.home)


# herdr web ui was the remote control until it was retired; an install that added the plugin removes it once.
HERDR_WEB_UI_ID = "devswha.herdr-web-ui"


def require_herdr_for_restore(state: State) -> None:
    # Legacy markers assume integration ownership, but only explicit plugin ownership triggers a lookup.
    if (state.get("integration_installed", True) or not state.get("herdr_web_ui_preinstalled", True)
            or any(not state.get(key, True) for _, _, _, key in HERDR_PLUGINS)):
        external.require("herdr", "put herdr back on PATH and retry uninstall to remove the integration or plugins Basic installed")


def retire_herdr_web_ui(ctx: Context) -> None:
    if "herdr_web_ui_preinstalled" not in ctx.state:
        return
    # `herdr plugin uninstall` fails on a plugin that is not there, which an install with a failed build left behind.
    if not ctx.state["herdr_web_ui_preinstalled"] and HERDR_WEB_UI_ID in external.capture(["herdr", "plugin", "list"], ctx.home):
        external.run(["herdr", "plugin", "uninstall", HERDR_WEB_UI_ID], ctx.home)
    ctx.state.pop("herdr_web_ui_preinstalled")
    ctx.save()


def plugin_line(home: Path, plugin_id: str) -> str | None:
    """A plugin's line in `herdr plugin list`, or None when it is not installed."""
    listed = external.capture(["herdr", "plugin", "list"], home)
    # One id can begin another (straw-boss, straw-boss-reaper), and each plugin's config line names its id too.
    return next((line for line in listed.splitlines() if f"{plugin_id} (" in line), None)


def install_herdr_plugins(ctx: Context) -> None:
    """Install each Herdr plugin at its pinned tag; a plugin at another source or tag is replaced."""
    for plugin_id, repo, ref, preinstalled in HERDR_PLUGINS:
        line = plugin_line(ctx.home, plugin_id)
        if preinstalled not in ctx.state:
            ctx.state[preinstalled] = line is not None
            ctx.save()
        if line and f"github:{repo}@{ref}" in line:
            continue
        if line:
            external.run(["herdr", "plugin", "uninstall", plugin_id], ctx.home)
        external.run(["herdr", "plugin", "install", repo, "--ref", ref, "--yes"], ctx.home)


def install_pins(ctx: Context, pinned: list[Package]) -> None:
    """Switch monitors before pi can persist the fork alongside the upstream package."""
    settings = read_json(ctx.settings_path)
    entries = settings.get("packages", [])
    # Drop all variants in one write before pi can persist a stale checkout or a shadowed, unfiltered alias.
    current = [p for p in entries if package_id(p, ctx.agent_dir) not in RETIRED_COMPACTION]
    if len(current) != len(entries):
        settings["packages"] = current
        write_json(ctx.settings_path, settings)
    previous = user_monitor(ctx, current)
    others: list[Package] = []
    active: dict[str, tuple[int, Package]] = {}
    for package in current:
        identity = package_id(package, ctx.agent_dir)
        if identity not in MONITOR_IDS:
            others.append(package)
        elif identity not in active or package == previous:
            # Count only unrelated entries: the other monitor won't be reinserted on failure.
            active[identity] = (len(others), package)
    if MONITOR_PACKAGE in pinned and UPSTREAM_MONITOR in active:
        # Roll back to the user's active monitor, otherwise to the old pin still on disk.
        preferred = package_id(previous, ctx.agent_dir) if previous is not None else UPSTREAM_MONITOR
        index, rollback = active.get(preferred, active[UPSTREAM_MONITOR])
        write_json(ctx.settings_path, {**settings, "packages": [*others, MONITOR_PACKAGE]})
        try:
            pi_install(ctx, MONITOR_PACKAGE)
        except (OSError, subprocess.CalledProcessError, KeyboardInterrupt):
            # Undo only this switch: another session may have saved preferences or installed a package meanwhile.
            latest = read_json(ctx.settings_path)
            restored = [p for p in latest.get("packages", []) if package_id(p, ctx.agent_dir) not in MONITOR_IDS]
            restored.insert(index, rollback)
            write_json(ctx.settings_path, {**latest, "packages": restored})
            raise
        pinned = [p for p in pinned if p != MONITOR_PACKAGE]
    for package in pinned:
        pi_install(ctx, package)


def apply(ctx: Context) -> None:
    """Install pi, its tools, and every owned package, then write the package list in the order pi expects."""
    home, state, agent_dir, settings_path = ctx.home, ctx.state, ctx.agent_dir, ctx.settings_path
    retired_ids = {package_id(value, agent_dir) for value in state["latest_displaced"]}
    # An overlay checkout is not a pi package; a machine whose settings still list it from before the overlay split sheds it.
    if overlay := overlay_root():
        retired_ids.add(package_id(str(overlay), agent_dir))
    # An install profile's drops leave settings like any retired package, for this run only: the default profile installs them again.
    retired_ids |= {package_id(package, agent_dir) for package in profile_dropped(state)}
    headless = unattended.is_unattended(ctx.profile)
    left_out = [record_key(ctx, package) for package in owned_packages(state) + local_packages(state) if is_removed(ctx, package)]
    pinned = [package for package in owned_packages(state) if not is_removed(ctx, package)]
    local = [package for package in local_packages(state) if not is_removed(ctx, package)]
    owned_ids = {package_id(value, agent_dir) for value in pinned + local}
    # `pi install` moves an anchorloop bump in place; removing the old version first would lose the user's filters.
    retired_ids -= owned_ids
    if not ctx.skip_external:
        herdr_enabled = state.get("herdr_enabled", True)
        if herdr_enabled:
            external.require("herdr", "install Herdr first or pass --no-herdr to skip its integration and plugins")
        external.run(["npm", "install", "-g", "@earendil-works/pi-coding-agent@latest"], home)
        install_global_clis(ctx)
        if herdr_enabled:
            external.run(["herdr", "integration", "install", "pi"], home)
            state["integration_installed"] = True
            ctx.save()
            retire_herdr_web_ui(ctx)
            install_herdr_plugins(ctx)
        install_pins(ctx, pinned)
        for package in state["retired_packages"]:
            settings = read_json(settings_path)
            if package not in settings.get("packages", []):
                continue
            source = package_source(package)
            if git_id(source):
                settings["packages"] = [value for value in settings["packages"] if value != package]
                write_json(settings_path, settings)
            else:
                external.run(["pi", "remove", source], home)
        for package in read_json(settings_path).get("packages", []):
            if package_id(package, agent_dir) in retired_ids:
                external.run(["pi", "remove", package_source(package)], home)
        remove_retired_installs(agent_dir, home)
        if state["anchorloop"] in local:
            pi_install(ctx, state["anchorloop"])
        if headless:
            # The pi-skills clone and the statechart skill (needs Java) are desktop-side tools; a switch from the default
            # profile takes them back out. Linear's ttt stays: agents there use it in a project where a person ran
            # `ttt init` with their own key.
            resources.uninstall_pi_skills(home, state)
            resources.uninstall_statechart(home, state)
            resources.install_ttt(home, state, ctx.force)
        else:
            resources.install_ported_resources(home, state, ctx.force)
        ctx.save()
        if LOCAL_PACKAGE in local:
            pi_install(ctx, LOCAL_PACKAGE)
        for key in plugin_keys(state):
            if state.get(key) in local:
                external.run_optional_plugin("install", home, state[key])
        if gaps := npm_root_gaps(agent_dir):
            # npm trusts this file while it is newer than the folders, and would call the same gap up to date.
            (agent_dir / "npm/node_modules/.package-lock.json").unlink(missing_ok=True)
            raise ValueError("packages are not whole on disk, though npm said they were installed; another npm may have run in "
                             f"{agent_dir / 'npm'} at the same time. Run the install again:\n  " + "\n  ".join(gaps))
    settings = read_json(settings_path)
    current = settings.get("packages", [])
    entries: dict[str, Package] = {}
    for value in current:
        entries.setdefault(package_id(value, agent_dir), value)
    unmanaged = [value for value in current
                 if package_id(value, agent_dir) not in owned_ids | retired_ids and not obsolete_pin(value)]
    declared = [managed_entry(ctx, package, entries.get(package_id(package, agent_dir))) for package in pinned + local]
    gone_ids = {package_id(value, agent_dir) for value in ctx.gone_plugins}
    settings["packages"] = [value for value in unique_packages(unmanaged + declared, agent_dir)
                            if package_id(value, agent_dir) not in gone_ids]
    write_json(settings_path, settings)
    state.pop("latest_displaced")
    if left_out:
        print(f"Left out because you removed them: {', '.join(left_out)}. `pi install <package>` brings one back.")


def npm_root_gaps(agent_dir: Path) -> list[str]:
    """What pi's npm root lacks of its own package-lock.json, nested copies too. Two installs there at once remove each other's files."""
    root = agent_dir / "npm"
    gaps = []
    for path, entry in read_json(root / "package-lock.json").get("packages", {}).items():
        if not path or entry.get("link"):
            continue
        found = read_json(root / path / "package.json").get("version")
        if found != entry.get("version") and not (found is None and (entry.get("optional") or entry.get("peer"))):
            gaps.append(f"{path}: want {entry.get('version')}, found {found}")
    return gaps


def restore_installs(ctx: Context, pending: list[Package]) -> None:
    """Pi writes settings on each install. Keep retired extensions disabled until all user filters can be restored."""
    sources = [package_source(p) for p in pending if package_id(p, ctx.agent_dir) in RETIRED_COMPACTION]
    if sources:
        settings = read_json(ctx.settings_path)
        settings["packages"] = [p for p in settings.get("packages", []) if package_id(p, ctx.agent_dir) not in RETIRED_COMPACTION]
        settings["packages"].extend({"source": source, "extensions": []} for source in sources)
        write_json(ctx.settings_path, settings)
    for value in pending:
        external.run(["pi", "install", package_source(value)], ctx.home)


def restore(ctx: Context) -> None:
    """Remove what install added and put back the packages and tools the user had before it."""
    home, state, agent_dir, settings_path = ctx.home, ctx.state, ctx.agent_dir, ctx.settings_path
    installed = read_json(settings_path).get("packages", [])
    monitor = user_monitor(ctx, installed)
    resources.uninstall_ported_resources(home, state)
    previous_packages = unique_packages(state.get("previous_packages", []), agent_dir)
    prior = {package_id(value, agent_dir): value for value in previous_packages}
    # A monitor entry an install wrote is Basic's, also with the user's filters.
    if monitor is not None and state.get("managed_packages", {}).get(package_id(monitor, agent_dir), {}).get("status") != INSTALLED:
        prior[package_id(monitor, agent_dir)] = monitor
    # A pi-herdr-agents checkout an install recorded before it was retired goes too, when no install has run since to remove it.
    managed_packages = owned_packages(state) + local_packages(state) + ([state["herdr_agents"]] if state.get("herdr_agents") else [])
    # A failed switch leaves the old pin in settings even though it is no longer in PACKAGES.
    managed_packages.append(LEGACY_MONITOR_PIN)
    # Direct uninstall of an older installation still owns its compaction packages, at their installed refs.
    managed_packages.extend(p for p in unique_packages(installed, agent_dir) if package_id(p, agent_dir) in RETIRED_COMPACTION)
    optional = [state[key] for key in plugin_keys(state) if state.get(key)]
    owned = {package_id(value, agent_dir) for value in managed_packages} - prior.keys()
    pending: list[Package] = []
    if not ctx.skip_external:
        installed_ids = {package_id(value, agent_dir) for value in installed}
        for package in managed_packages:
            identity = package_id(package, agent_dir)
            if identity in owned and identity in installed_ids:
                if package in optional:
                    external.run_optional_plugin("remove", home, package_source(package))
                else:
                    external.run(["pi", "remove", package_source(package)], home)
        # Uninstall follows ownership, even if a later install opted out of Herdr.
        if state.get("integration_installed", True):
            external.run(["herdr", "integration", "uninstall", "pi"], home)
        retire_herdr_web_ui(ctx)
        # A plugin the user had before install stays; one install added goes.
        for plugin_id, _, _, preinstalled in HERDR_PLUGINS:
            if not state.get(preinstalled, True) and plugin_line(home, plugin_id):
                external.run(["herdr", "plugin", "uninstall", plugin_id], home)
        # A CLI the user had before install stays; one install added goes.
        for spec, preinstalled in GLOBAL_CLIS:
            if state.get(preinstalled) is False:
                external.run(["npm", "uninstall", "-g", npm_name(spec)], home)
        # A compaction entry may still point to a managed checkout or be a seed from an interrupted restore.
        for identity, value in prior.items():
            changed_ref = identity in PINNED_GIT and package_source(value) != PINNED_GIT[identity]
            if identity in installed_ids and (changed_ref or identity in RETIRED_COMPACTION):
                pending.append(value)
    settings = read_json(settings_path)
    # A package the user declared before install keeps the spec they wrote, not the pinned one.
    settings["packages"] = [prior.get(package_id(package, agent_dir), package) for package in settings.get("packages", [])
                            if package_id(package, agent_dir) not in owned]
    # Retirement may have captured managed entries or shadowed aliases. Restore only the user's first declaration.
    prior_only = MONITOR_IDS.union(RETIRED_COMPACTION)
    retired = [p for p in state.get("retired_packages", []) if package_id(p, agent_dir) not in prior_only]
    dropped_ids = {package_id(package, agent_dir) for package in profile_dropped(state)}
    displaced = [value for identity, value in prior.items() if identity in dropped_ids | prior_only]
    restored = {package_id(value, agent_dir) for value in settings["packages"]}
    for package in unique_packages([*displaced, *retired], agent_dir):
        if package_id(package, agent_dir) not in restored:
            pending.append(package)
            settings["packages"].append(package)
    if pending and not ctx.skip_external:
        restore_installs(ctx, pending)
    settings["packages"] = unique_packages(
        [package for package in previous_packages if package in settings["packages"]] + settings["packages"], agent_dir
    )
    if not settings["packages"]:
        settings.pop("packages")
    write_json(settings_path, settings)
