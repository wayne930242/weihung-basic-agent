"""Install and uninstall: the order the managed parts are applied in, and restored in reverse."""

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple

from . import agy, agy_config, browser, configs, instructions, overlay_tools, packages, resources, skill_filters, tower_mode, unattended
from .context import Context
from .jsonfile import read_json
from .paths import MARKER, overlay_root
from .pins import CLAUDE_RULES_PACKAGE


class Step(NamedTuple):
    name: str
    apply: Callable[[Context], None]
    restore: Callable[[Context], None]


# Install runs these in order, saving the marker after each; uninstall restores them in reverse. The order sets the key
# order of files a fresh install creates. Restoring only reassigns or removes keys, so reverse order leaves it alone.
STEPS = (
    Step("instructions", instructions.apply, instructions.restore),
    Step("skill-filters", skill_filters.apply, skill_filters.restore),
    Step("mcp-adapter", configs.apply_mcp, configs.restore_mcp),
    Step("pi-lens", configs.retire_lens, configs.restore_lens),
    Step("open-tui", configs.apply_open_tui, configs.restore_open_tui),
    Step("claude-bridge", configs.apply_claude_bridge, configs.restore_claude_bridge),
    Step("computer-use", configs.retire_computer_use, configs.restore_computer_use),
    Step("ui", configs.apply_ui, configs.restore_ui),
    Step("default-model", configs.apply_default_model, configs.restore_default_model),
    Step("herdr-models", configs.apply_herdr_models, configs.restore_herdr_models),
    Step("enabled-models", configs.apply_enabled_models, configs.restore_enabled_models),
    Step("overlay-models", configs.apply_overlay_models, configs.restore_overlay_models),
    Step("overlay-mcp", configs.apply_overlay_servers, configs.restore_overlay_servers),
    Step("overlay-uv-tools", overlay_tools.apply, overlay_tools.restore),
    Step("overlay-trust", configs.apply_overlay_trust, configs.restore_overlay_trust),
    Step("overlay-claude-settings", configs.apply_overlay_claude_settings, configs.restore_overlay_claude_settings),
    Step("compaction", configs.apply_compaction, configs.restore_compaction),
    Step("tower-mode", tower_mode.apply, tower_mode.restore),
    # pi packages, the tools they need, and the resources ported beside them.
    Step("packages", packages.apply, packages.restore),
    # Antigravity CLI, when agy is on PATH; last, so it reads what the steps above settled.
    Step("agy-config", agy_config.apply, agy_config.restore),
    # Last: a plugin that left its pin fails here, after every other step applied.
    Step("agy-safety-net", agy.apply_safety_net, agy.restore_safety_net),
)


# What each step would refuse, in the order of the steps; agy's servers and hook groups are read only when its step runs.
CONFLICTS = (instructions.conflicts, configs.shuttle_server_conflicts, configs.herdr_model_conflicts, configs.overlay_model_conflicts, configs.overlay_server_conflicts,
             configs.overlay_claude_conflicts, configs.compaction_conflicts, tower_mode.conflicts, resources.link_conflicts, agy_config.conflicts)


def context(home: Path, skip_external: bool, force: bool, profile: str | None = None,
            *, browser_choice: str | None = None, keep_playwriter_cli: bool | None = None, with_orca: bool = False,
            models_file: Path | None = None, no_models_file: bool = False) -> Context:
    """What an install works on, its options checked. Nothing is written."""
    marker = home / MARKER
    state = read_json(marker)
    # A run without --profile keeps the recorded one, so the scheduled bare install never reverts an unattended box.
    profile = profile or state.get("profile", unattended.DEFAULT)
    source = configs.load_models(state, models_file, no_models_file, profile)
    ctx = Context(home, state, skip_external, force, first_install=not marker.exists(), profile=profile,
                  model_source=source, with_orca=with_orca and not unattended.is_unattended(profile))
    ctx.state["profile"] = profile
    browser.configure(state, browser_choice, keep_playwriter_cli)
    return ctx


def preflight(ctx: Context, taken: Iterable[Path] = ()) -> None:
    """Name every hand edit in the way at once. `taken`: the places install.sh links into that hold something else."""
    found = [f"{path} already exists; rerun with --force to back it up and replace it" for path in taken]
    found += [text for conflicts in CONFLICTS for text in conflicts(ctx)]
    if found:
        raise ValueError(f"{len(found)} conflict{'s' if len(found) > 1 else ''}, nothing was changed:\n" + "\n".join(f"  - {text}" for text in found))


def install(home: Path, skip_external: bool, force: bool, profile: str | None = None,
            *, claude_rules: bool | None = None, herdr_enabled: bool | None = None, **options) -> None:
    ctx = context(home, skip_external, force, profile, **options)
    state = ctx.state
    if herdr_enabled is not None:
        ctx.state["herdr_enabled"] = herdr_enabled
    # The claude-rules extension installs by default; --no-claude-rules records the opt-out, and a run without either flag keeps the recorded choice.
    if claude_rules is not None:
        ctx.state["claude_rules"] = claude_rules
    # The overlay is recorded with the first step's marker save, so a later run without --overlay keeps it.
    if overlay := overlay_root():
        ctx.state["overlay"] = str(overlay)
    else:
        ctx.state.pop("overlay", None)
    # Planning writes nothing, so an install that stops at its first step leaves no marker behind.
    configs.overlay_servers()
    overlay_tools.pins()
    # --claude-rules asks for its package again, also after a `pi remove`.
    packages.plan(ctx, asked_for=[CLAUDE_RULES_PACKAGE] if claude_rules else [])
    for step in STEPS:
        step.apply(ctx)
        ctx.save()
    if ctx.state.pop("uninstalling", None):
        ctx.save()


def uninstall_preflight(home: Path, skip_external: bool) -> Context | None:
    marker = home / MARKER
    if not marker.exists():
        return None
    state = read_json(marker)
    if not skip_external:
        packages.require_herdr_for_restore(state)
    return Context(home, state, skip_external, profile=state.get("profile", unattended.DEFAULT))


def uninstall(home: Path, skip_external: bool) -> None:
    ctx = uninstall_preflight(home, skip_external)
    if ctx is None:
        return
    # Until an install completes again, what is missing is this uninstall's work and not the user's.
    ctx.state["uninstalling"] = True
    ctx.save()
    for step in reversed(STEPS):
        step.restore(ctx)
    (home / MARKER).unlink()

