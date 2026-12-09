"""Where the repository, the marker, and the managed files live; roots other checkouts may override."""

import os
from pathlib import Path

from .jsonfile import read_json

ROOT = Path(__file__).resolve().parents[2]
MARKER = Path(".pi/agent/.weihung-agent-root.json")
LOCAL_PACKAGE = str(ROOT)
# Testing an unpushed anchorloop change: this variable names a checkout that replaces the latest commit.
ANCHORLOOP_ROOT_VARIABLE = "PI_ANCHORLOOP_ROOT"
# The `models` object (role, default, and task models) this repository writes into herdr-agents/config.json, which
# pi-straw-boss's subagent host reads.
HERDR_MODELS = ROOT / "pi/herdr-agents-models.json"
# The unattended install profile's role models (Opus where the default routes to Fable: the box's plan has no Fable quota).
HERDR_MODELS_UNATTENDED = ROOT / "pi/herdr-agents-models.unattended.json"
# The model strategy profile was removed; its generated tier roles and marker keys are retired on install.
RETIRED_ROLES_DIR = Path(".pi/agent/herdr-agents/roles")
LENS_CONFIG = Path(".pi-lens/config.json")
OPEN_TUI_CONFIG = Path(".pi/agent/open-tui.json")
CLAUDE_BRIDGE_CONFIG = Path(".pi/agent/claude-bridge.json")
COMPUTER_USE_CONFIG = Path(".pi/agent/extensions/pi-computer-use.json")
# The cc-safety-net plugin `agy plugin install` puts in Antigravity's personal plugin folder.
AGY_SAFETY_NET_PLUGIN = Path(".gemini/config/plugins/cc-safety-net")
# The plugin manifest on the upstream branch cc-safety-net's installer fetches; the installer tests point the variable at a fixture.
AGY_PLUGIN_MANIFEST_URL = "https://raw.githubusercontent.com/kenryu42/cc-safety-net/plugin/.antigravity-plugin/plugin.json"
AGY_PLUGIN_MANIFEST_URL_VARIABLE = "PI_AGY_PLUGIN_MANIFEST_URL"
TTT_PREFIX = Path(".local/share/weihung-agent-root/team-toon-tack")
# pi-skills ships bare skill directories without a pi manifest; its README installs it as a clone under the skills root.
PI_SKILLS_GIT = os.environ.get("PI_SKILLS_GIT", "https://github.com/badlogic/pi-skills.git")
PI_SKILLS_CLONE = Path(".local/share/weihung-agent-root/pi-skills")
# The pinned statechart skill: a sparse clone of its source, the TLC jar, and the skill folder linked into ~/.agents/skills.
# PI_STATECHART_PIN names a JSON file that replaces the keys of pins.STATECHART, for the installer tests.
STATECHART_ROOT = Path(".local/share/weihung-agent-root/statechart")
STATECHART_PIN_VARIABLE = "PI_STATECHART_PIN"
# An overlay is a second checkout layered over this one: its skills/ directory is linked beside ours, its pi/AGENTS.append.md
# is appended to the generated AGENTS.md, its pi/models.json providers are merged into ~/.pi/agent/models.json, its pi/trust.json directories are marked trusted, and its
# overlay.json may declare optional plugins. install.sh --overlay sets the variable.
OVERLAY_VARIABLE = "WEIHUNG_OVERLAY"


def overlay_root() -> Path | None:
    value = os.environ.get(OVERLAY_VARIABLE)
    return Path(value).expanduser().resolve() if value else None


def saved_overlay(home: Path) -> str | None:
    """The overlay the last install recorded in the marker, or None when it ran without one."""
    return read_json(home / MARKER).get("overlay")


def saved_profile(home: Path) -> str | None:
    """The install profile the last install recorded in the marker, or None before the profile existed."""
    return read_json(home / MARKER).get("profile")


def optional_plugins() -> dict[str, tuple[str, str, Path]]:
    """Key, display name, root variable, and default checkout of each optional plugin the overlay declares.

    A plugin is a pi package in a checkout that may be absent: a machine without it skips it. overlay.json holds
    {"plugins": {key: {"name": ..., "variable": ..., "path": <relative to the overlay>}}}.
    """
    root = overlay_root()
    if root is None:
        return {}
    config = read_json(root / "overlay.json").get("plugins", {})
    return {key: (entry["name"], entry["variable"], (root / entry["path"]).resolve()) for key, entry in config.items()}
