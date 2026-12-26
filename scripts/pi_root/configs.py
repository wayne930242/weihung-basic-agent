"""The small managed settings: UI, terminal, panes, subagent models (herdr-agents/config.json), built-in MCP, mcp-adapter, open-tui, claude-bridge, computer use, compaction."""

import hashlib
import json
import os
import re
from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path

from . import browser
from .context import Context, ModelSource, State
from .jsonfile import read_json, write_json
from .managed import record_keys, remember_keys, restore_keys, restore_nested, restore_value
from . import unattended
from .paths import CLAUDE_BRIDGE_CONFIG, COMPUTER_USE_CONFIG, HERDR_MODELS, HERDR_MODELS_UNATTENDED, LENS_CONFIG, OPEN_TUI_CONFIG, RETIRED_ROLES_DIR, ROOT, overlay_root

# pi's own default model. `/model` and the user own the choice: install fills it in when unset and moves it only from the
# default an earlier install left.
DEFAULT_MODEL = {"defaultProvider": "claude-bridge", "defaultModel": "claude-opus-5-6"}
UI_SETTINGS = {"theme": "catppuccin-mocha", "editorPaddingX": 1, "collapseChangelog": True}
# pi 1.7.0 removed install telemetry and its setting; apply_ui gives back the `false` an earlier install wrote.
RETIRED_UI_SETTINGS = ("enableInstallTelemetry",)
# install.sh puts codebase-memory-mcp in ~/.local/bin; registering it here replaces any copy imported from another
# agent's config, so its tools stay behind the `mcp` gateway instead of joining every prompt.
CODEBASE_MEMORY = "codebase-memory-mcp"
CODEBASE_MEMORY_BINARY = Path(".local/bin/codebase-memory-mcp")
MCP_SETTINGS = {"namespaceProxyTools": False}
# research-hub is no longer registered globally: the projects that use it register it in their own .mcp.json.
# An earlier install's entry is retired on the next install.
RESEARCH_HUB = "research-hub"
# Registered while --browser shuttle is selected. Shuttle serves MCP itself on loopback; the user installs and starts it.
SHUTTLE = "shuttle"
SHUTTLE_SERVER = {"url": "http://127.0.0.1:9222/mcp"}
# pi-mcp-adapter accepts comments and trailing commas; each pattern keeps strings (group 1) and drops one of the two.
JSONC_NOISE = (re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', re.DOTALL), re.compile(r'("(?:\\.|[^"\\])*")|,(?=\s*[\]}])'))
# pi-mcp-adapter owns /mcp; pi's built-in MCP support would otherwise warn on every start that it stepped aside.
BUILTIN_MCP_OFF = "-builtin:mcp"
# pi-straw-boss's subagent host falls back to its config.json.example only while config.json is missing; once this install creates the
# file, `status` is required, so a fresh machine gets the example's value (the other example sections have defaults).
HERDR_STATUS = {"enabled": True}
# pi-open-tui footer segments kept off to keep the footer to what gets read; `/open-tui` still owns every other setting.
OPEN_TUI_HIDDEN_SEGMENTS = ("runtime", "cost")
# The key an earlier install set in pi-computer-use's config (retired for agent-desktop); retire_computer_use gives it back.
COMPUTER_USE_SETTINGS = {"headless": True}


def write_or_remove(path: Path, value: dict) -> None:
    """Write what is left, or remove a file restoring emptied."""
    if value:
        write_json(path, value)
    elif path.exists():
        path.unlink()


def apply_ui(ctx: Context) -> None:
    state = ctx.state
    settings = read_json(ctx.settings_path)
    config = read_json(ctx.herdr_config_path)
    restore_keys(state, "ui_settings", settings, RETIRED_UI_SETTINGS)
    remember_keys(state, "ui_settings", settings, UI_SETTINGS)
    state.setdefault("previous_terminal", deepcopy(settings.get("terminal")))
    state.setdefault("previous_panes", deepcopy(config.get("panes")))
    settings.update(UI_SETTINGS)
    terminal = settings.setdefault("terminal", {})
    terminal["showTerminalProgress"] = True
    # pi treats TERM_PROGRAM=herdr as unable to show images, but herdr forwards kitty graphics to Ghostty.
    terminal["images"] = "kitty"
    disable_builtin_mcp(settings, state)
    if "status" not in config:
        config["status"] = deepcopy(HERDR_STATUS)
        state["added_herdr_status"] = True
    # Split placement opens each worker beside its caller's pane, in the caller's own tab. The host's split guard opens it in
    # an Agents tab instead once a right split would leave the caller under `panes.minSplitCols` (default 80): on 2026-11-24
    # ten splits left a main ~3 columns wide, where pi-tui's editor recursed forever on a wide character and pi crashed.
    config["panes"] = {**config.get("panes", {}), "mode": "split", "direction": "right"}
    write_json(ctx.settings_path, settings)
    write_json(ctx.herdr_config_path, config)
    record_keys(state, "ui_settings", settings, UI_SETTINGS)
    state["installed_terminal"] = deepcopy(settings["terminal"])
    state["installed_panes"] = deepcopy(config["panes"])


def apply_default_model(ctx: Context) -> None:
    settings = read_json(ctx.settings_path)
    current = {key: settings.get(key) for key in DEFAULT_MODEL}
    unset = all(value is None for value in current.values())
    if not unset and current not in (DEFAULT_MODEL, ctx.state.get("installed_default_model")):
        return
    ctx.state.setdefault("previous_default_model", {key: settings[key] for key in DEFAULT_MODEL if key in settings})
    settings.update(DEFAULT_MODEL)
    write_json(ctx.settings_path, settings)
    ctx.state["installed_default_model"] = dict(DEFAULT_MODEL)


def restore_default_model(ctx: Context) -> None:
    installed = ctx.state.get("installed_default_model")
    settings = read_json(ctx.settings_path)
    if installed is None or {key: settings.get(key) for key in DEFAULT_MODEL} != installed:
        return
    for key in DEFAULT_MODEL:
        del settings[key]
    settings.update(ctx.state["previous_default_model"])
    write_json(ctx.settings_path, settings)


def installed_model_ids(ctx: Context) -> list[str]:
    """pi's default model and every subagent model of the install profile, in first-seen order."""
    profile = ctx.state.get("profile", unattended.DEFAULT)
    models = read_json(HERDR_MODELS_UNATTENDED if unattended.is_unattended(profile) else HERDR_MODELS)
    ids = [f"{DEFAULT_MODEL['defaultProvider']}/{DEFAULT_MODEL['defaultModel']}", models["default"], *models["agents"].values()]
    ids += [model for candidates in models["tasks"].values() for model in candidates]
    return list(dict.fromkeys(ids))


def apply_enabled_models(ctx: Context) -> None:
    """Add the models this install routes to into a user's `enabledModels`, so `/model` and pi's startup can pick them.

    Without the key pi enables every model, so install leaves it absent; it never reorders or removes the user's entries."""
    settings = read_json(ctx.settings_path)
    enabled = settings.get("enabledModels")
    if not isinstance(enabled, list):
        return
    added = [model for model in installed_model_ids(ctx) if model not in enabled]
    if not added:
        return
    enabled.extend(added)
    write_json(ctx.settings_path, settings)
    ctx.state["added_enabled_models"] = list(dict.fromkeys([*ctx.state.get("added_enabled_models", []), *added]))


def restore_enabled_models(ctx: Context) -> None:
    added = ctx.state.get("added_enabled_models")
    if not added:
        return
    settings = read_json(ctx.settings_path)
    enabled = settings.get("enabledModels")
    if isinstance(enabled, list):
        settings["enabledModels"] = [model for model in enabled if model not in added]
        write_json(ctx.settings_path, settings)


def restore_ui(ctx: Context) -> None:
    state = ctx.state
    settings = read_json(ctx.settings_path)
    restore_keys(state, "ui_settings", settings, UI_SETTINGS)
    restore_nested(settings, "terminal", state.get("installed_terminal"), state.get("previous_terminal"), ("showTerminalProgress", "images"))
    restore_builtin_mcp(settings, state)
    write_json(ctx.settings_path, settings)
    config = read_json(ctx.herdr_config_path)
    restore_nested(config, "panes", state.get("installed_panes"), state.get("previous_panes"), ("mode", "direction"))
    if state.get("added_herdr_status") and config.get("status") == HERDR_STATUS:
        del config["status"]
    write_or_remove(ctx.herdr_config_path, config)


# Marker keys the removed model strategy profile wrote; none of them is read or restored any more.
RETIRED_PROFILE_KEYS = ("installed_agent_models", "installed_models", "installed_roles", "installed_settings",
                        "installed_status", "previous_models", "previous_settings", "previous_settings_present",
                        "previous_status", "strategy")


def retire_model_profile(ctx: Context) -> None:
    """Remove the tier roles an install with the model strategy profile wrote, and its marker keys."""
    state = ctx.state
    roles_dir = ctx.home / RETIRED_ROLES_DIR
    for name, digest in state.get("installed_roles", {}).items():
        path = roles_dir / name
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            path.unlink()
    if roles_dir.exists() and not any(roles_dir.iterdir()):
        roles_dir.rmdir()
    for key in RETIRED_PROFILE_KEYS:
        state.pop(key, None)


def load_models(state: State, path: Path | None, clear: bool, profile: str | None) -> ModelSource:
    """Validate the selected override or shared profile before any install step writes to the home."""
    if not clear and path is None and (saved := state.get("herdr_models_file")):
        path = Path(saved)
    is_override = path is not None
    if path is None:
        profile = profile or state.get("profile", unattended.DEFAULT)
        path = HERDR_MODELS_UNATTENDED if unattended.is_unattended(profile) else HERDR_MODELS
    else:
        path = path.expanduser().absolute()
    if not path.is_file():
        raise ValueError(f"models file {path} does not exist or is not a regular file; "
                         "pass --models-file PATH to replace it or --no-models-file to clear it")
    try:
        models = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError(f"models file {path} is not valid JSON: {error}") from error
    except OSError as error:
        raise ValueError(f"cannot read models file {path}: {error}") from error

    def require_model_id(value: object, key: str) -> None:
        # A model ID can contain slashes (for example an OpenRouter model) or a colon suffix.
        if not isinstance(value, str) or not re.fullmatch(r"[\w.-]+(?:/[^/,\s*?\[\]]+)+", value):
            raise ValueError(f"models file {path}: {key} must be an exact provider/model ID (list fallbacks as a JSON array)")

    def require_candidates(candidates: list, key: str) -> None:
        for index, model in enumerate(candidates):
            require_model_id(model, f"{key}[{index}]")
        if len(set(candidates)) != len(candidates):
            raise ValueError(f"models file {path}: {key} contains duplicate model IDs")

    if not isinstance(models, dict) or models.keys() != {"default", "agents", "tasks"}:
        raise ValueError(f"models file {path} must be a JSON object with exactly these keys: default, agents, tasks")
    require_model_id(models["default"], "default")
    for key in ("agents", "tasks"):
        if not isinstance(models[key], dict):
            raise ValueError(f"models file {path}: {key} must be an object")
    # The shared models tests require the default and unattended files to list the same roles and tasks.
    shared = read_json(HERDR_MODELS_UNATTENDED) if is_override else None
    for role, model in models["agents"].items():
        if shared is not None and role not in shared["agents"]:
            raise ValueError(f"models file {path}: agents.{role} is not a supported role")
        if isinstance(model, list):
            if not model:
                raise ValueError(f"models file {path}: agents.{role} must be a model ID or a nonempty array")
            require_candidates(model, f"agents.{role}")
        else:
            require_model_id(model, f"agents.{role}")
    for task, candidates in models["tasks"].items():
        if shared is not None and task not in shared["tasks"]:
            raise ValueError(f"models file {path}: tasks.{task} is not a supported task category")
        if not isinstance(candidates, list) or not candidates:
            raise ValueError(f"models file {path}: tasks.{task} must be a nonempty array")
        require_candidates(candidates, f"tasks.{task}")
    return ModelSource(path, models, is_override)


def host_models(models: dict) -> dict:
    """The models object as the subagent host reads it: a role's fallback array becomes its ordered comma-separated list."""
    written = deepcopy(models)
    written["agents"] = {role: ", ".join(model) if isinstance(model, list) else model
                         for role, model in models.get("agents", {}).items()}
    return written


def herdr_model_conflicts(ctx: Context) -> Iterator[str]:
    """Hand edits install would lose; so do the `*_conflicts` of the other steps. They write nothing, so a preflight can list them all."""
    source = ctx.model_source
    current = read_json(ctx.herdr_config_path).get("models")
    if source and current not in (None, host_models(source.models), ctx.state.get("installed_herdr_models")):
        yield (f"{ctx.herdr_config_path} `models` differs from {source.path}; move the change into the source file, or into a "
               "models file of this machine (--models-file PATH), or rerun with --force to replace it")


def apply_herdr_models(ctx: Context) -> None:
    """Write the host override or profile's shared models; a hand edit since the last install stops the run."""
    source = ctx.model_source
    if source is None:
        raise ValueError("missing validated model source")
    ctx.refuse(herdr_model_conflicts(ctx))
    retire_model_profile(ctx)
    state = ctx.state
    config = read_json(ctx.herdr_config_path)
    desired = host_models(source.models)
    current = config.get("models")
    state.setdefault("previous_herdr_models", deepcopy(current))
    config["models"] = desired
    write_json(ctx.herdr_config_path, config)
    state["installed_herdr_models"] = deepcopy(desired)
    if source.is_override:
        state["herdr_models_file"] = str(source.path)
    else:
        state.pop("herdr_models_file", None)


def restore_herdr_models(ctx: Context) -> None:
    state = ctx.state
    config = read_json(ctx.herdr_config_path)
    restore_value(config, "models", state.get("installed_herdr_models"), state.get("previous_herdr_models"))
    write_or_remove(ctx.herdr_config_path, config)


def overlay_model_providers() -> dict:
    """The providers the overlay's pi/models.json declares, or none without an overlay or that file."""
    root = overlay_root()
    return read_json(root / "pi/models.json").get("providers", {}) if root else {}


def overlay_model_conflicts(ctx: Context) -> Iterator[str]:
    path = ctx.agent_dir / "models.json"
    providers = read_json(path).get("providers", {})
    installed = ctx.state.get("installed_model_providers", {})
    for name, value in overlay_model_providers().items():
        if providers.get(name) not in (None, value, installed.get(name)):
            yield (f"{path} provider `{name}` differs from the overlay's pi/models.json; move the change into "
                   "the overlay, or rerun with --force to replace it")


def apply_overlay_models(ctx: Context) -> None:
    """Merge the overlay's model providers into ~/.pi/agent/models.json; a provider edited by hand stops the run."""
    ctx.refuse(overlay_model_conflicts(ctx))
    state = ctx.state
    path = ctx.agent_dir / "models.json"
    config = read_json(path)
    providers = config.get("providers", {})
    installed = state.get("installed_model_providers", {})
    previous = state.setdefault("previous_model_providers", {})
    desired = overlay_model_providers()
    for name, value in desired.items():
        if name not in installed:
            previous.setdefault(name, deepcopy(providers.get(name)))
        providers[name] = deepcopy(value)
    # A provider the overlay dropped goes back to what it replaced, while it still holds what install wrote.
    for name in set(installed) - set(desired):
        restore_value(providers, name, installed[name], previous.pop(name, None))
    if providers:
        config["providers"] = providers
    else:
        config.pop("providers", None)
    write_or_remove(path, config)
    state["installed_model_providers"] = deepcopy(desired)


def restore_overlay_models(ctx: Context) -> None:
    state = ctx.state
    path = ctx.agent_dir / "models.json"
    config = read_json(path)
    providers = config.get("providers", {})
    previous = state.get("previous_model_providers", {})
    for name, value in state.get("installed_model_providers", {}).items():
        restore_value(providers, name, value, previous.get(name))
    if providers:
        config["providers"] = providers
    else:
        config.pop("providers", None)
    write_or_remove(path, config)


def overlay_servers() -> dict:
    root = overlay_root()
    servers = read_json(root / "pi/mcp.json").get("mcpServers", {}) if root else {}
    if not isinstance(servers, dict) or not all(isinstance(entry, dict) for entry in servers.values()):
        raise ValueError("overlay pi/mcp.json: mcpServers must map server names to objects")
    if CODEBASE_MEMORY in servers:
        raise ValueError(f"overlay pi/mcp.json: {CODEBASE_MEMORY} is managed by basic")
    return servers


def defines_server(path: Path, name: str, keys: tuple[str, ...]) -> bool:
    """Whether the adapter gets this server from the file: its first key that holds a value, comments and a BOM
    accepted. A file that cannot be read gives the adapter nothing either."""
    try:
        text = path.read_text(encoding="utf-8-sig")
        for noise in JSONC_NOISE:
            text = noise.sub(lambda found: found.group(1) or "", text)
        config = json.loads(text)
        servers = next((config[key] for key in keys if config.get(key) is not None), {})
        return isinstance(servers.get(name), dict)
    except (OSError, ValueError, AttributeError):
        return False


def settle_shuttle(state: State, servers: dict) -> None:
    """A run stopped around the write of `shuttle` left its intent; the file says whether the write happened."""
    pending = state.pop("pending_shuttle", None)
    if pending is not None and servers.get(SHUTTLE) == pending:
        state["installed_overlay_servers"] = {**state.get("installed_overlay_servers", {}), SHUTTLE: pending}


def users_shuttle(ctx: Context) -> bool:
    """Whether the adapter's file holds a `shuttle` entry of the user's, whatever its value: one the installer did not
    write, or the one an overlay's entry replaced. A shape basic's entry would shadow or break stops the run."""
    path = mcp_config_path(ctx.agent_dir)
    config = read_json(path)
    servers = config.get("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError(f"{path}: mcpServers must be an object")
    # The adapter reads mcp-servers only while mcpServers is absent, and the install writes mcpServers.
    if SHUTTLE in (config.get("mcp-servers") or {}):
        raise ValueError(f"{path}: move `{SHUTTLE}` from mcp-servers to mcpServers")
    settle_shuttle(ctx.state, servers)
    if SHUTTLE not in servers:
        return False
    installed = ctx.state.get("installed_overlay_servers", {})
    if SHUTTLE not in installed or servers[SHUTTLE] != installed[SHUTTLE]:
        return True
    return ctx.state.get("previous_overlay_servers", {}).get(SHUTTLE) is not None


def managed_servers(ctx: Context) -> dict:
    """The overlay's servers, and basic's `shuttle` under --browser shuttle where nothing else defines that name.
    One record holds both, so passing the name between basic and an overlay keeps what the user had."""
    servers = overlay_servers()
    if browser.selected(ctx.state) != browser.SHUTTLE:
        return servers
    # Read first: it also checks the shape of the adapter's file, which an overlay's entry goes into too.
    if users_shuttle(ctx) or SHUTTLE in servers:
        return servers
    # The adapter's file overrides these; pi's own mcp.json is read under mcpServers only.
    shared = [(ctx.home / name, ("mcpServers", "mcp-servers"))
              for name in (".config/mcp/mcp.json", ".agents/mcp.json", ".agents/mcp/mcp.json")]
    if any(defines_server(path, SHUTTLE, keys) for path, keys in [*shared, (ctx.agent_dir / "mcp.json", ("mcpServers",))]):
        return servers
    return {**servers, SHUTTLE: dict(SHUTTLE_SERVER)}


def overlay_server_conflicts(ctx: Context) -> Iterator[str]:
    wanted = managed_servers(ctx)
    path = mcp_config_path(ctx.agent_dir)
    servers = read_json(path).get("mcpServers", {})
    installed = ctx.state.get("installed_overlay_servers", {})
    for name, entry in wanted.items():
        if servers.get(name) not in (None, entry, installed.get(name)):
            yield f"{path} server `{name}` differs from overlay pi/mcp.json; rerun with --force to replace it"


def merge_overlay_servers(ctx: Context, desired: dict) -> None:
    path = mcp_config_path(ctx.agent_dir)
    config = read_json(path)
    servers = config.get("mcpServers", {})
    previous = ctx.state.setdefault("previous_overlay_servers", {})
    settle_shuttle(ctx.state, servers)
    installed = ctx.state.get("installed_overlay_servers", {})
    # Dropping `shuttle` gives back what the file held when the installer took the name, or the user's later edit of the
    # installer's entry. While the installer does not hold the name, a value an earlier run noted is stale.
    if SHUTTLE not in installed:
        previous.pop(SHUTTLE, None)
    elif SHUTTLE in servers and servers[SHUTTLE] != installed[SHUTTLE]:
        previous[SHUTTLE] = servers[SHUTTLE]
    # Recorded before the write, so a run stopped around it still knows the entry is the installer's.
    if SHUTTLE in desired and servers.get(SHUTTLE) != desired[SHUTTLE]:
        previous.setdefault(SHUTTLE, servers.get(SHUTTLE))
        ctx.state["pending_shuttle"] = desired[SHUTTLE]
        ctx.save()
    for name, entry in desired.items():
        previous.setdefault(name, servers.get(name))
        servers[name] = entry
    for name in installed.keys() - desired.keys():
        restore_value(servers, name, installed[name], previous.pop(name, None))
    if servers:
        config["mcpServers"] = servers
    else:
        config.pop("mcpServers", None)
    write_or_remove(path, config)
    ctx.state["installed_overlay_servers"] = desired
    ctx.state.pop("pending_shuttle", None)


def apply_overlay_servers(ctx: Context) -> None:
    ctx.refuse(overlay_server_conflicts(ctx))
    merge_overlay_servers(ctx, managed_servers(ctx))


def restore_overlay_servers(ctx: Context) -> None:
    merge_overlay_servers(ctx, {})


def overlay_trusted_dirs(home: Path) -> list[str]:
    """The directories the overlay's pi/trust.json lists, `~` expanded and canonical like pi's own trust keys."""
    root = overlay_root()
    dirs = read_json(root / "pi/trust.json").get("trusted", []) if root else []
    return [os.path.realpath(home / entry[2:] if entry.startswith("~/") else entry) for entry in dirs]


def apply_overlay_trust(ctx: Context) -> None:
    """Mark the overlay's directories trusted in ~/.pi/agent/trust.json; pi trusts every directory below a trusted one."""
    state = ctx.state
    path = ctx.agent_dir / "trust.json"
    trust = read_json(path)
    installed = state.get("installed_trusted_dirs", [])
    previous = state.setdefault("previous_trusted_dirs", {})
    desired = overlay_trusted_dirs(ctx.home)
    for key in desired:
        if key not in installed:
            previous.setdefault(key, trust.get(key))
        trust[key] = True
    # A directory the overlay dropped goes back to its earlier decision, while it still holds what install wrote.
    for key in set(installed) - set(desired):
        restore_value(trust, key, True, previous.pop(key, None))
    write_or_remove(path, dict(sorted(trust.items())))
    state["installed_trusted_dirs"] = desired


def restore_overlay_trust(ctx: Context) -> None:
    state = ctx.state
    path = ctx.agent_dir / "trust.json"
    trust = read_json(path)
    previous = state.get("previous_trusted_dirs", {})
    for key in state.get("installed_trusted_dirs", []):
        restore_value(trust, key, True, previous.get(key))
    write_or_remove(path, trust)


def overlay_claude_settings() -> dict[str, object]:
    """The overlay's claude/settings.json as managed entries: a top-level key, or `key.sub` for each entry of an object
    such as `env`, so the user's own entries beside them stay theirs."""
    root = overlay_root()
    entries: dict[str, object] = {}
    for key, value in (read_json(root / "claude/settings.json") if root else {}).items():
        if isinstance(value, dict):
            entries.update({f"{key}.{sub}": item for sub, item in value.items()})
        else:
            entries[key] = value
    return entries


def _claude_slot(settings: dict, entry: str, create: bool) -> tuple[dict | None, str]:
    """The object holding a managed entry and its key there; None when its parent object is missing."""
    if "." not in entry:
        return settings, entry
    parent, key = entry.split(".", 1)
    if create:
        settings.setdefault(parent, {})
    container = settings.get(parent)
    return (container if isinstance(container, dict) else None), key


def _drop_empty_parent(settings: dict, entry: str) -> None:
    parent = entry.split(".", 1)[0]
    if "." in entry and settings.get(parent) == {}:
        settings.pop(parent)


def overlay_claude_conflicts(ctx: Context) -> Iterator[str]:
    desired = overlay_claude_settings()
    if not desired:
        return  # nobody manages the file, so it is not read
    path = ctx.home / ".claude/settings.json"
    settings = read_json(path)
    installed = ctx.state.get("installed_claude_settings", {})
    for parent in sorted({entry.split(".", 1)[0] for entry in desired if "." in entry}):
        if not isinstance(settings.get(parent, {}), dict):
            yield f"{path} `{parent}` is not an object"
    for entry, value in desired.items():
        container, key = _claude_slot(settings, entry, create=False)
        if container is not None and container.get(key) not in (None, value, installed.get(entry)):
            yield (f"{path} `{entry}` differs from the overlay's claude/settings.json; move the change into "
                   "the overlay, or rerun with --force to replace it")


def apply_overlay_claude_settings(ctx: Context) -> None:
    """Merge the overlay's Claude Code settings into ~/.claude/settings.json; an entry edited by hand stops the run."""
    ctx.refuse(overlay_claude_conflicts(ctx))
    state = ctx.state
    path = ctx.home / ".claude/settings.json"
    desired = overlay_claude_settings()
    installed = state.get("installed_claude_settings", {})
    if not desired and not installed:
        return
    settings = read_json(path)
    previous = state.setdefault("previous_claude_settings", {})
    for entry, value in desired.items():
        container, key = _claude_slot(settings, entry, create=True)
        if container is None:
            raise ValueError(f"{path} `{entry.split('.', 1)[0]}` is not an object")
        if entry not in installed:
            previous.setdefault(entry, deepcopy(container.get(key)))
        container[key] = deepcopy(value)
    # An entry the overlay dropped goes back to what it replaced, while it still holds what install wrote.
    for entry in set(installed) - set(desired):
        container, key = _claude_slot(settings, entry, create=False)
        if container is not None:
            restore_value(container, key, installed[entry], previous.pop(entry, None))
            _drop_empty_parent(settings, entry)
    write_or_remove(path, settings)
    state["installed_claude_settings"] = deepcopy(desired)


def restore_overlay_claude_settings(ctx: Context) -> None:
    state = ctx.state
    installed = state.get("installed_claude_settings", {})
    if not installed:
        return
    path = ctx.home / ".claude/settings.json"
    settings = read_json(path)
    previous = state.get("previous_claude_settings", {})
    for entry, value in installed.items():
        container, key = _claude_slot(settings, entry, create=False)
        if container is not None:
            restore_value(container, key, value, previous.get(entry))
            _drop_empty_parent(settings, entry)
    write_or_remove(path, settings)


def disable_builtin_mcp(settings: dict, state: State) -> None:
    if state.get("managed_packages", {}).get("npm:pi-mcp-adapter", {}).get("status") == "removed":
        # Nothing replaces the built-in support then. Ownership goes with the entry: one added later is the user's.
        restore_builtin_mcp(settings, state)
        for key in ("previous_extensions_present", "added_builtin_mcp_off"):
            state.pop(key, None)
        return
    extensions = settings.get("extensions")
    state.setdefault("previous_extensions_present", extensions is not None)
    state.setdefault("added_builtin_mcp_off", BUILTIN_MCP_OFF not in (extensions or []))
    if BUILTIN_MCP_OFF not in (extensions or []):
        settings["extensions"] = [*(extensions or []), BUILTIN_MCP_OFF]


def restore_builtin_mcp(settings: dict, state: State) -> None:
    extensions = settings.get("extensions")
    if not state.get("added_builtin_mcp_off") or not isinstance(extensions, list):
        return
    settings["extensions"] = [item for item in extensions if item != BUILTIN_MCP_OFF]
    if not settings["extensions"] and not state.get("previous_extensions_present", True):
        settings.pop("extensions")


def mcp_config_path(agent_dir: Path) -> Path:
    """The adapter's own settings file; mcp.json stays pi's, which pi-mcp-adapter 5.0.0 also reads."""
    return agent_dir / "mcp-adapter.json"


def apply_mcp(ctx: Context) -> None:
    path = mcp_config_path(ctx.agent_dir)
    mcp = read_json(path)
    update_mcp(mcp, ctx.state, ctx.home)
    write_json(path, mcp)


def update_mcp(mcp: dict, state: State, home: Path) -> None:
    state.setdefault("previous_discovery", mcp.get("settings", {}).get("hostConfigDiscovery"))
    settings = mcp.setdefault("settings", {})
    state.setdefault("previous_mcp_settings", {key: deepcopy(settings[key]) for key in MCP_SETTINGS if key in settings})
    settings["hostConfigDiscovery"] = "on"
    settings.update(MCP_SETTINGS)
    servers = mcp.setdefault("mcpServers", {})
    state.setdefault("previous_mcp_server", deepcopy(servers.get(CODEBASE_MEMORY)))
    servers[CODEBASE_MEMORY] = {"command": str(home / CODEBASE_MEMORY_BINARY)}
    state["installed_mcp_settings"] = dict(MCP_SETTINGS)
    state["installed_mcp_server"] = deepcopy(servers[CODEBASE_MEMORY])
    retire_research_hub(servers, state)


def retire_research_hub(servers: dict, state: State) -> None:
    """Give back the research-hub entry an earlier install replaced, unless the user changed it since."""
    if "installed_research_hub_server" in state:
        restore_value(servers, RESEARCH_HUB, state["installed_research_hub_server"], state.get("previous_research_hub_server"))
    for key in ("previous_research_hub_server", "installed_research_hub_server"):
        state.pop(key, None)


def restore_mcp(ctx: Context) -> None:
    state = ctx.state
    path = mcp_config_path(ctx.agent_dir)
    mcp = read_json(path)
    if mcp.get("settings", {}).get("hostConfigDiscovery") == "on":
        previous = state.get("previous_discovery")
        if previous is None:
            mcp["settings"].pop("hostConfigDiscovery", None)
        else:
            mcp["settings"]["hostConfigDiscovery"] = previous
    restore_nested(mcp, "settings", state.get("installed_mcp_settings"), state.get("previous_mcp_settings"), tuple(MCP_SETTINGS))
    if "mcpServers" in mcp:
        restore_value(mcp["mcpServers"], CODEBASE_MEMORY, state.get("installed_mcp_server"), state.get("previous_mcp_server"))
        # A marker from an install before the retirement still records the research-hub entry it wrote.
        if "installed_research_hub_server" in state:
            restore_value(mcp["mcpServers"], RESEARCH_HUB, state["installed_research_hub_server"], state.get("previous_research_hub_server"))
        if not mcp["mcpServers"]:
            mcp.pop("mcpServers")
    if mcp.get("settings") == {}:
        mcp.pop("settings")
    write_or_remove(path, mcp)


def retire_lens(ctx: Context) -> None:
    """pi-lens is retired: give back ~/.pi-lens/config.json as it was before an earlier install managed it."""
    state = ctx.state
    if "installed_lens_tools" in state or "installed_lens_dispatch" in state:
        restore_lens(ctx)
    for key in ("previous_lens_tools", "installed_lens_tools", "previous_lens_dispatch", "installed_lens_dispatch"):
        state.pop(key, None)


def restore_lens(ctx: Context) -> None:
    state = ctx.state
    path = ctx.home / LENS_CONFIG
    config = read_json(path)
    if "installed_lens_dispatch" in state:
        restore_nested(config, "dispatch", state["installed_lens_dispatch"], state.get("previous_lens_dispatch"), ("disabledRunners",))
    tools = config.get("tools")
    if isinstance(tools, dict) and "installed_lens_tools" in state:
        previous = state.get("previous_lens_tools", {})
        for name, installed in state["installed_lens_tools"].items():
            restore_nested(tools, name, installed, previous.get(name), ("enabled",))
        if not tools:
            config.pop("tools")
    write_or_remove(path, config)


def apply_open_tui(ctx: Context) -> None:
    state = ctx.state
    path = ctx.home / OPEN_TUI_CONFIG
    config = read_json(path)
    segments = config.setdefault("footerSegments", {})
    state.setdefault("previous_open_tui_present", path.exists())
    state.setdefault("previous_open_tui_segments", {name: segments[name] for name in OPEN_TUI_HIDDEN_SEGMENTS if name in segments})
    segments.update(dict.fromkeys(OPEN_TUI_HIDDEN_SEGMENTS, False))
    write_json(path, config)
    state["installed_open_tui_segments"] = dict.fromkeys(OPEN_TUI_HIDDEN_SEGMENTS, False)


def restore_open_tui(ctx: Context) -> None:
    state = ctx.state
    path = ctx.home / OPEN_TUI_CONFIG
    config = read_json(path)
    if "installed_open_tui_segments" not in state:
        return
    restore_nested(config, "footerSegments", state["installed_open_tui_segments"],
                   state.get("previous_open_tui_segments"), OPEN_TUI_HIDDEN_SEGMENTS)
    if config or state.get("previous_open_tui_present", True):
        write_json(path, config)
    elif path.exists():
        path.unlink()


def retire_computer_use(ctx: Context) -> None:
    """pi-computer-use is retired: give back its config file as it was before an earlier install set `headless`."""
    state = ctx.state
    if "installed_computer_use" in state:
        restore_computer_use(ctx)
    for key in ("previous_computer_use", "previous_computer_use_present", "installed_computer_use", "previous_computer_use_file_present"):
        state.pop(key, None)


def restore_computer_use(ctx: Context) -> None:
    state = ctx.state
    path = ctx.home / COMPUTER_USE_CONFIG
    if "installed_computer_use" not in state or not path.exists():
        return
    config = read_json(path)
    restore_keys(state, "computer_use", config, COMPUTER_USE_SETTINGS)
    if config or state.get("previous_computer_use_file_present", True):
        write_json(path, config)
    else:
        path.unlink()


# pi-claude-bridge sends Claude Code's system prompt preset ahead of pi's own unless provider.systemPromptPreset is false;
# pi's prompt alone is the whole system prompt on every machine and profile (the boss's decision, 2026-11-16).
CLAUDE_BRIDGE_PROVIDER = {"systemPromptPreset": False}


def apply_claude_bridge(ctx: Context) -> None:
    state = ctx.state
    path = ctx.home / CLAUDE_BRIDGE_CONFIG
    config = read_json(path)
    state.setdefault("previous_claude_bridge_present", path.exists())
    provider = config.setdefault("provider", {})
    state.setdefault("previous_claude_bridge_provider", {key: provider[key] for key in CLAUDE_BRIDGE_PROVIDER if key in provider})
    provider.update(CLAUDE_BRIDGE_PROVIDER)
    write_json(path, config)
    state["installed_claude_bridge_provider"] = deepcopy(CLAUDE_BRIDGE_PROVIDER)


def restore_claude_bridge(ctx: Context) -> None:
    state = ctx.state
    path = ctx.home / CLAUDE_BRIDGE_CONFIG
    if "installed_claude_bridge_provider" not in state:
        return
    config = read_json(path)
    restore_nested(config, "provider", state["installed_claude_bridge_provider"],
                   state.get("previous_claude_bridge_provider"), tuple(CLAUDE_BRIDGE_PROVIDER))
    if config or state.get("previous_claude_bridge_present", True):
        write_json(path, config)
    elif path.exists():
        path.unlink()


def compaction_overrides(policy: dict) -> dict[str, dict[str, int]]:
    """Convert the shared idle/native policy to pi's per-model reserves."""
    def tokens(value: object, name: str) -> int:
        if type(value) is not int or not 0 < value < 2 ** 53:
            raise ValueError(f"pi/compaction.json: {name} must be a positive safe integer")
        return value

    if not isinstance(policy, dict) or not isinstance(policy.get("models"), dict) or not policy["models"]:
        raise ValueError("pi/compaction.json: expected a nonempty models object")
    tokens(policy.get("defaultIdleTokens"), "defaultIdleTokens")
    overrides = {}
    for key, rule in policy["models"].items():
        if not re.fullmatch(r"[\w.-]+(?:/[^/,\s*?\[\]]+)+", key) or not isinstance(rule, dict):
            raise ValueError(f"pi/compaction.json: expected an exact provider/model and settings object for {key}")
        window = tokens(rule.get("contextWindow"), f"{key}.contextWindow")
        if rule.get("nativeTokens") == "codex":
            # Codex ModelInfo::auto_compact_token_limit uses the full window, not the usable input budget.
            limit = tokens(rule.get("autoCompactTokenLimit", window), f"{key}.autoCompactTokenLimit")
            native = min(window * 9 // 10, limit)
        else:
            native = tokens(rule.get("nativeTokens"), f"{key}.nativeTokens")
        if not 0 < native < window:
            raise ValueError(f"pi/compaction.json: {key} requires 0 < native threshold < contextWindow")
        if "idleTokens" not in rule:
            raise ValueError(f"pi/compaction.json: {key} requires idleTokens (null disables idle compaction)")
        idle = rule["idleTokens"]
        if idle is not None and tokens(idle, f"{key}.idleTokens") >= native:
            raise ValueError(f"pi/compaction.json: {key} requires idleTokens < native threshold")
        overrides[key] = {"reserveTokens": window - native}
    return overrides


COMPACTION_OVERRIDES = compaction_overrides(read_json(ROOT / "pi/compaction.json"))


def _installed_reserves(state: State, overrides: dict) -> dict[str, int]:
    """Read the owned reserves and recover user fields hidden by the old whole-model installer."""
    if "installed_compaction_reserves" in state:
        return state["installed_compaction_reserves"]
    # Older markers saved the entire map but replaced only these two entries, including any user fields.
    legacy = state.get("installed_compaction_overrides", {})
    previous = state.get("previous_compaction_overrides") or {}
    reserves = {}
    for key in ("claude-bridge/claude-opus-5-5", "claude-bridge/claude-sonnet-5-5"):
        if "reserveTokens" in legacy.get(key, {}):
            reserves[key] = legacy[key]["reserveTokens"]
            if overrides.get(key) == legacy[key]:
                overrides[key] = {**(previous.get(key) or {}), **legacy[key]}
    return reserves


def _restore_reserve(overrides: dict, key: str, reserve: int, prior: dict | None) -> None:
    entry = overrides.get(key)
    if not isinstance(entry, dict) or entry.get("reserveTokens") != reserve:
        return
    restore_value(entry, "reserveTokens", reserve, (prior or {}).get("reserveTokens"))
    if not entry and prior is None:
        del overrides[key]


def compaction_conflicts(ctx: Context) -> Iterator[str]:
    compaction = read_json(ctx.settings_path).get("compaction", {})
    if not isinstance(compaction, dict):
        yield f"{ctx.settings_path} compaction must be an object"
        return
    overrides = compaction.get("modelOverrides", {})
    if not isinstance(overrides, dict):
        yield f"{ctx.settings_path} compaction.modelOverrides must be an object"
        return
    installed = _installed_reserves(ctx.state, overrides)
    for key, rule in COMPACTION_OVERRIDES.items():
        entry = overrides.get(key, {})
        if not isinstance(entry, dict):
            yield f"{ctx.settings_path} compaction.modelOverrides[{key}] must be an object"
        elif entry.get("reserveTokens") not in (None, rule["reserveTokens"], installed.get(key)):
            yield f"{ctx.settings_path} {key} reserveTokens differs from pi/compaction.json; rerun with --force to replace it"


def apply_compaction(ctx: Context) -> None:
    ctx.refuse(compaction_conflicts(ctx))
    state = ctx.state
    settings = read_json(ctx.settings_path)
    state.setdefault("previous_compaction_present", "compaction" in settings)
    compaction = settings.setdefault("compaction", {})
    before = state.get("previous_compaction_overrides", compaction.get("modelOverrides"))
    state.setdefault("previous_compaction_overrides_present", before is not None)
    overrides = compaction.setdefault("modelOverrides", {})
    if not isinstance(overrides, dict):
        raise ValueError(f"{ctx.settings_path} compaction.modelOverrides must be an object")
    installed = _installed_reserves(state, overrides)
    previous = state.get("previous_compaction_overrides") or {}
    for key in installed.keys() - COMPACTION_OVERRIDES.keys():
        _restore_reserve(overrides, key, installed[key], previous.get(key))
    originals = {}
    for key, rule in COMPACTION_OVERRIDES.items():
        originals[key] = previous.get(key) if key in installed else deepcopy(overrides.get(key))
        entry = overrides.setdefault(key, {})
        if not isinstance(entry, dict):
            raise ValueError(f"{ctx.settings_path} compaction.modelOverrides[{key}] must be an object")
        entry.update(rule)
    write_json(ctx.settings_path, settings)
    state["previous_compaction_overrides"] = originals
    state["installed_compaction_reserves"] = {key: rule["reserveTokens"] for key, rule in COMPACTION_OVERRIDES.items()}
    state.pop("installed_compaction_overrides", None)


def restore_compaction(ctx: Context) -> None:
    state = ctx.state
    settings = read_json(ctx.settings_path)
    compaction = settings.get("compaction")
    if not isinstance(compaction, dict):
        return
    overrides = compaction.get("modelOverrides")
    if not isinstance(overrides, dict):
        return
    previous = state.get("previous_compaction_overrides") or {}
    installed = _installed_reserves(state, overrides)
    if not installed:
        return
    for key, reserve in installed.items():
        _restore_reserve(overrides, key, reserve, previous.get(key))
    if not overrides and not state.get("previous_compaction_overrides_present", state.get("previous_compaction_overrides") is not None):
        compaction.pop("modelOverrides")
    if not compaction and not state.get("previous_compaction_present", True):
        settings.pop("compaction")
    write_json(ctx.settings_path, settings)
