#!/usr/bin/env bash

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_SCRIPT="$REPO_ROOT/scripts/install.sh"
UNINSTALL_SCRIPT="$REPO_ROOT/scripts/uninstall.sh"
unset WEIHUNG_OVERLAY
# shellcheck source=tests/support/no-agy.sh
source "$REPO_ROOT/tests/support/no-agy.sh"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

assert_symlink_target() {
  local path="$1"
  local expected="$2"

  [[ -L "$path" ]] || fail "expected symlink at $path"
  local actual
  actual="$(readlink "$path")"
  [[ "$actual" == "$expected" ]] || fail "expected $path -> $expected, got $actual"
}

assert_absent() {
  [[ ! -e "$1" && ! -L "$1" ]] || fail "expected $1 to be absent"
}

run_install() {
  local fake_home="$1"
  shift

  HOME="$fake_home" bash "$INSTALL_SCRIPT" --home "$fake_home" --skip-external "$@"
}

install_removes_retired_agents_link() {
  local temp_dir
  temp_dir="$(mktemp -d)"
  local fake_home="$temp_dir/home"

  mkdir -p "$fake_home/.pi/agent"
  ln -s "$REPO_ROOT/agents" "$fake_home/.pi/agent/agents"
  run_install "$fake_home" >/dev/null
  [[ ! -L "$fake_home/.pi/agent/agents" ]] || fail "expected the retired agents link removed"
  assert_symlink_target "$fake_home/.pi/agent/agents/pretraining-worker.md" "$REPO_ROOT/pi/agents/pretraining-worker.md"
  rm -r "$fake_home/.pi/agent/agents"
  ln -s "$temp_dir/moved-checkout/agents" "$fake_home/.pi/agent/agents"
  run_install "$fake_home" >/dev/null
  [[ ! -L "$fake_home/.pi/agent/agents" ]] || fail "expected the retired agents link removed"
  assert_symlink_target "$fake_home/.pi/agent/agents/pretraining-worker.md" "$REPO_ROOT/pi/agents/pretraining-worker.md"
  rm -r "$fake_home/.pi/agent/agents"
  mkdir -p "$temp_dir/user/agents"
  ln -s "$temp_dir/user/agents" "$fake_home/.pi/agent/agents"
  run_install "$fake_home" >/dev/null
  [[ -L "$fake_home/.pi/agent/agents" ]] || fail "expected the user's own agents link kept"

  rm -rf "$temp_dir"
}

fresh_install_creates_expected_links() {
  local temp_dir
  temp_dir="$(mktemp -d)"
  local fake_home="$temp_dir/home"

  run_install "$fake_home" >/dev/null

  local skill_dir
  for skill_dir in "$REPO_ROOT"/skills/*/; do
    local name
    name="$(basename "$skill_dir")"
    assert_symlink_target "$fake_home/.agents/skills/$name" "$REPO_ROOT/skills/$name"
  done
  assert_symlink_target "$fake_home/.pi/agent/rules" "$REPO_ROOT/rules"
  [[ ! -L "$fake_home/.pi/agent/agents" ]] || fail "expected the retired agents link removed"
  assert_symlink_target "$fake_home/.pi/agent/agents/pretraining-worker.md" "$REPO_ROOT/pi/agents/pretraining-worker.md"
  rm -r "$fake_home/.pi/agent/agents"
  [[ -f "$fake_home/.pi/agent/AGENTS.md" ]] || fail "expected generated pi instructions"
  # The literal tilde is the text the generated instructions contain, not a path to expand.
  # shellcheck disable=SC2088
  grep -q '~/.pi/agent/rules/' "$fake_home/.pi/agent/AGENTS.md" || fail "expected pi instructions to point to the rules"
  assert_absent "$fake_home/.claude"
  assert_absent "$fake_home/.codex"
  assert_absent "$fake_home/.gemini"

  rm -rf "$temp_dir"
}

install_is_idempotent_and_writes_pi_settings() {
  python3 - "$INSTALL_SCRIPT" <<'PY'
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

install = sys.argv[1]
sys.path.insert(0, str(Path(install).resolve().parent))
from pi_root.configs import COMPACTION_OVERRIDES
from pi_root.pins import BRIDGE_SOURCE, CLAUDE_RULES_SOURCE, MEMORY_SOURCE, PACKAGES
sys.path.insert(0, str(Path(install).resolve().parents[1] / "tests"))
from support.pi import expected_host_models


def run(home, *args):
    env = {**os.environ, "HOME": str(home)}
    subprocess.run(["bash", install, "--home", str(home), "--skip-external", *args], env=env, check=True, stdout=subprocess.DEVNULL)


def snapshot(home):
    return {str(path.relative_to(home)): (os.readlink(path) if path.is_symlink() else hashlib.sha256(path.read_bytes()).hexdigest())
            for path in home.rglob("*") if path.is_symlink() or path.is_file()}


with tempfile.TemporaryDirectory() as directory:
    home = Path(directory)
    run(home)
    first = snapshot(home)
    run(home)
    assert snapshot(home) == first
    text = (home / ".pi/agent/AGENTS.md").read_text()
    assert all(word not in text for word in ("@shared/", "/codex:rescue"))
    assert "## Lasting facts" in text and "memory_write" not in text, text
    assert "In a large project, search code through the `codebase-memory-mcp` server" in text, text
    settings = json.loads((home / ".pi/agent/settings.json").read_text())
    assert len(settings["packages"]) == len(PACKAGES) + 2, settings  # the pinned packages, anchorloop, and this package
    assert settings["packages"][0] == BRIDGE_SOURCE, settings
    assert not any("pi-herdr-agents" in (p["source"] if isinstance(p, dict) else p) for p in settings["packages"]), settings
    assert not any("pi-herdr-roles" in (p["source"] if isinstance(p, dict) else p) for p in settings["packages"]), settings
    sources = [package["source"] if isinstance(package, dict) else package for package in settings["packages"]]
    registry = [source.removeprefix("npm:") for source in sources if source.startswith("npm:")]
    assert registry and all("@" in name[1:] for name in registry), registry
    assert {"source": "npm:@sherif-fanous/pi-catppuccin@0.3.0", "themes": ["!**", "+themes/catppuccin-mocha.json"]} in settings["packages"], settings
    todo_ledger, = [pin for pin in PACKAGES if isinstance(pin, str) and pin.startswith("npm:pi-todo-ledger@")]
    assert todo_ledger in sources and "npm:cc-safety-net@2.12.7" in sources, sources
    assert not any(s.startswith("npm:@juicesharp/rpiv-todo@") for s in sources), sources
    assert "npm:pi-codex-image-gen@0.4.0" in sources and "npm:pi-web-access@0.49.0" in sources, sources
    robot_hand, = [pin for pin in PACKAGES if isinstance(pin, str) and pin.startswith("npm:pi-robot-hand@")]
    assert robot_hand in sources and not any("pi-secret-drop" in source for source in sources), sources
    assert not any("pi-phoenix-otel" in source for source in sources), sources
    assert {"source": MEMORY_SOURCE, "extensions": ["!**"], "skills": ["!**"]} in settings["packages"], settings  # switched off, its files stay
    assert not any(s.startswith("npm:@pify/memory") for s in sources), sources
    assert [s for s in sources if s.split("@", 1)[0] in {"npm:pi-loop-monitor", "npm:pi-todo-monitor"}] == ["npm:pi-todo-monitor@0.5.0"], sources
    assert "npm:@narumitw/pi-goal@0.59.0" in sources, sources
    assert {"source": CLAUDE_RULES_SOURCE, "extensions": ["!**", "+extensions/claude-rules.ts"]} in settings["packages"], settings
    assert not any(s.startswith("npm:pi-todo@") or "pi-curated-themes" in s for s in sources), sources
    assert (settings["defaultProvider"], settings["defaultModel"]) == ("claude-bridge", "claude-opus-5-6"), settings
    assert not {"defaultThinkingLevel", "enabledModels"} & set(settings), settings
    assert settings["theme"] == "catppuccin-mocha", settings
    assert "enableInstallTelemetry" not in settings, settings
    assert settings["editorPaddingX"] == 1, settings
    assert settings["collapseChangelog"] is True, settings
    assert settings["terminal"]["showTerminalProgress"] is True, settings
    assert settings["terminal"]["images"] == "kitty", settings
    assert settings["compaction"] == {"modelOverrides": COMPACTION_OVERRIDES}, settings
    assert "powerline" not in settings and "npm:pi-open-tui@0.5.2" in settings["packages"], settings
    mcp = json.loads((home / ".pi/agent/mcp-adapter.json").read_text())
    assert mcp["settings"] == {"hostConfigDiscovery": "on", "namespaceProxyTools": False}, mcp
    assert mcp["mcpServers"]["codebase-memory-mcp"] == {"command": str(home.resolve() / ".local/bin/codebase-memory-mcp")}, mcp
    assert set(mcp["mcpServers"]) == {"codebase-memory-mcp"}, mcp
    assert not (home / ".pi-lens/config.json").exists(), "pi-lens is retired"
    assert not any("pi-lens" in str(package) for package in settings["packages"]), settings
    open_tui = json.loads((home / ".pi/agent/open-tui.json").read_text())
    assert open_tui == {"footerSegments": {"runtime": False, "cost": False}}, open_tui
    bridge = json.loads((home / ".pi/agent/claude-bridge.json").read_text())
    assert bridge == {"provider": {"systemPromptPreset": False}}, bridge
    config = json.loads((home / ".pi/agent/herdr-agents/config.json").read_text())
    repo_models = json.loads((Path(install).resolve().parents[1] / "pi/herdr-agents-models.json").read_text())
    assert config == {"status": {"enabled": True}, "panes": {"mode": "split", "direction": "right"}, "models": expected_host_models(repo_models)}, config
    assert not (home / ".pi/agent/herdr-agents/roles").exists()
    # Role models stay in config; the explicit Fable dispatch is the one exception.
    assert "claude-bridge/" not in text.replace('model: "claude-bridge/claude-fable-5-2"', "", 1)
PY
}

target_option_is_rejected() {
  local temp_dir
  temp_dir="$(mktemp -d)"

  if run_install "$temp_dir/home" --target pi >/dev/null 2>&1; then
    fail "expected --target to be rejected"
  fi

  rm -rf "$temp_dir"
}

conflict_without_force_fails() {
  local temp_dir
  temp_dir="$(mktemp -d)"
  local fake_home="$temp_dir/home"
  mkdir -p "$fake_home/.pi/agent/rules"
  printf 'mine\n' > "$fake_home/.pi/agent/rules/own.md"

  if run_install "$fake_home" >/dev/null 2>&1; then
    fail "expected install to fail when ~/.pi/agent/rules already exists without --force"
  fi

  rm -rf "$temp_dir"
}

force_replaces_and_backs_up_conflicts() {
  local temp_dir
  temp_dir="$(mktemp -d)"
  local fake_home="$temp_dir/home"
  mkdir -p "$fake_home/.pi/agent/rules"
  printf 'mine\n' > "$fake_home/.pi/agent/rules/own.md"
  printf 'user instructions\n' > "$fake_home/.pi/agent/AGENTS.md"

  run_install "$fake_home" --force >/dev/null

  assert_symlink_target "$fake_home/.pi/agent/rules" "$REPO_ROOT/rules"
  local backup_base="$fake_home/.local/state/weihung-agent-root/backups"
  local backup_file
  backup_file="$(find "$backup_base" -type f -path '*/.pi/agent/rules/own.md' | head -n 1)"
  [[ -n "$backup_file" && "$(cat "$backup_file")" == "mine" ]] || fail "expected backed up rules directory"
  backup_file="$(find "$backup_base" -type f -path '*/.pi/agent/AGENTS.md' | head -n 1)"
  [[ -n "$backup_file" && "$(cat "$backup_file")" == "user instructions" ]] || fail "expected backed up pi instructions"

  rm -rf "$temp_dir"
}

install_prunes_retired_links_and_retires_skill_copies() {
  local temp_dir
  temp_dir="$(mktemp -d)"
  local fake_home="$temp_dir/home"
  local user_skill="$temp_dir/my-custom-skill"
  mkdir -p "$fake_home/.agents/skills/going-to-sleep" "$user_skill"
  printf 'stale copy\n' > "$fake_home/.agents/skills/going-to-sleep/SKILL.md"
  ln -s "$REPO_ROOT/skills/leveraging-tasks" "$fake_home/.agents/skills/leveraging-tasks"
  ln -s "$user_skill" "$fake_home/.agents/skills/my-custom-skill"

  run_install "$fake_home" >/dev/null

  assert_absent "$fake_home/.agents/skills/leveraging-tasks"
  assert_symlink_target "$fake_home/.agents/skills/my-custom-skill" "$user_skill"
  assert_symlink_target "$fake_home/.agents/skills/going-to-sleep" "$REPO_ROOT/skills/going-to-sleep"
  [[ -n "$(find "$fake_home/.local/state/weihung-agent-root/backups" -path '*/going-to-sleep/SKILL.md')" ]] \
    || fail "expected the stale skill copy in the backup"

  rm -rf "$temp_dir"
}

install_preserves_user_pi_state() {
  python3 - "$INSTALL_SCRIPT" "$UNINSTALL_SCRIPT" <<'PY'
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

install, uninstall = sys.argv[1:]
sys.path.insert(0, str(Path(install).resolve().parent))
from pi_root.configs import COMPACTION_OVERRIDES
from pi_root.pins import BRIDGE_SOURCE
sys.path.insert(0, str(Path(install).resolve().parents[1] / "tests"))
from support.pi import expected_host_models


def run(script, home, *args):
    env = {**os.environ, "HOME": str(home)}
    subprocess.run(["bash", script, "--home", str(home), "--skip-external", *args], env=env, check=True, stdout=subprocess.DEVNULL)


with tempfile.TemporaryDirectory() as directory:
    home = Path(directory)
    agent = home / ".pi/agent"
    agent.mkdir(parents=True)
    (agent / "AGENTS.md").write_text("user instructions\n")
    (agent / "settings.json").write_text(json.dumps({"packages": ["git:github.com/wayne930242/pi-claude-bridge@old-commit", "npm:user-package", "npm:pi-lens"], "theme": "light", "enabledModels": ["user/model"], "terminal": {"showImages": False}, "powerline": {"welcome": False}, "compaction": {"keepRecentTokens": 30000, "modelOverrides": {"user/big": {"reserveTokens": 1}}}}))
    original_mcp = {"settings": {"namespaceProxyTools": True}, "mcpServers": {"codebase-memory-mcp": {"command": "cbm"}, "user": {"url": "https://example.test/mcp"}}}
    (agent / "mcp-adapter.json").write_text(json.dumps(original_mcp))
    pi_mcp = {"mcpServers": {"docs": {"url": "https://example.test/docs"}}}
    (agent / "mcp.json").write_text(json.dumps(pi_mcp))  # pi's own file, which the adapter also reads
    lens_path = home / ".pi-lens/config.json"
    lens_path.parent.mkdir()
    original_lens = {"lsp": {"enabled": False}, "tools": {"symbol_search": {"enabled": True}}, "dispatch": {"disabledRunners": ["javac"], "runnerTimeoutFloorMs": 5}}
    lens_path.write_text(json.dumps(original_lens))
    open_tui_path = agent / "open-tui.json"
    original_open_tui = {"cursorStyle": "bar", "footerSegments": {"cwd": True, "cost": True}}
    open_tui_path.write_text(json.dumps(original_open_tui))
    bridge_path = agent / "claude-bridge.json"
    original_bridge = {"startupNoticeShown": "2026-09-25", "provider": {"reportApiCost": True, "systemPromptPreset": True}}
    bridge_path.write_text(json.dumps(original_bridge))
    config = agent / "herdr-agents/config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    original_models = {"default": "user/model", "agents": {"scout": "user/scout"}}
    config.write_text(json.dumps({"models": original_models, "panes": {"mode": "tab"}, "other": True}))
    run(install, home, "--force")
    installed_packages = json.loads((agent / "settings.json").read_text())["packages"]
    assert "git:github.com/wayne930242/pi-claude-bridge@old-commit" not in installed_packages, "an earlier revision of a git pin is retired"
    assert BRIDGE_SOURCE in installed_packages, installed_packages
    assert not any("pi-lens" in str(package) for package in installed_packages), installed_packages
    assert json.loads((agent / "mcp.json").read_text()) == pi_mcp, "pi's mcp.json stays untouched"
    installed_mcp = json.loads((agent / "mcp-adapter.json").read_text())
    assert installed_mcp["mcpServers"]["codebase-memory-mcp"] == {"command": str(home.resolve() / ".local/bin/codebase-memory-mcp")}, installed_mcp
    assert installed_mcp["settings"]["namespaceProxyTools"] is False, installed_mcp
    assert json.loads(lens_path.read_text()) == original_lens, "pi-lens is retired: its config is left as the user had it"
    installed_open_tui = json.loads(open_tui_path.read_text())
    assert installed_open_tui == {"cursorStyle": "bar", "footerSegments": {"cwd": True, "cost": False, "runtime": False}}, installed_open_tui
    installed_bridge = json.loads(bridge_path.read_text())
    assert installed_bridge == {"startupNoticeShown": "2026-09-25", "provider": {"reportApiCost": True, "systemPromptPreset": False}}, installed_bridge
    repo_models = json.loads((Path(install).resolve().parents[1] / "pi/herdr-agents-models.json").read_text())
    assert json.loads(config.read_text())["models"] == expected_host_models(repo_models), "--force replaces the user's herdr-agents models"
    enabled = json.loads((agent / "settings.json").read_text())["enabledModels"]
    assert enabled[0] == "user/model" and "claude-bridge/claude-opus-5-6" in enabled, enabled  # the user's stay, the routed ones are added
    installed_compaction = json.loads((agent / "settings.json").read_text())["compaction"]
    assert installed_compaction == {"keepRecentTokens": 30000, "modelOverrides": {
        "user/big": {"reserveTokens": 1}, **COMPACTION_OVERRIDES}}, installed_compaction
    run(uninstall, home)
    assert (agent / "AGENTS.md").read_text() == "user instructions\n"
    settings = json.loads((agent / "settings.json").read_text())
    assert settings["packages"] == ["git:github.com/wayne930242/pi-claude-bridge@old-commit", "npm:user-package", "npm:pi-lens"], settings
    assert settings["theme"] == "light", settings
    assert settings["enabledModels"] == ["user/model"], settings
    assert "enableInstallTelemetry" not in settings, settings
    assert json.loads((agent / "mcp-adapter.json").read_text()) == original_mcp
    assert json.loads((agent / "mcp.json").read_text()) == pi_mcp
    assert json.loads(lens_path.read_text()) == original_lens
    assert json.loads(open_tui_path.read_text()) == original_open_tui
    assert json.loads(bridge_path.read_text()) == original_bridge
    assert settings["terminal"] == {"showImages": False}, settings
    assert settings["powerline"] == {"welcome": False}, settings
    assert settings["compaction"] == {"keepRecentTokens": 30000, "modelOverrides": {"user/big": {"reserveTokens": 1}}}, settings
    assert json.loads(config.read_text()) == {"models": original_models, "panes": {"mode": "tab"}, "other": True}
PY
}

run_all_tests() {
  fresh_install_creates_expected_links
  install_removes_retired_agents_link
  install_is_idempotent_and_writes_pi_settings
  target_option_is_rejected
  conflict_without_force_fails
  force_replaces_and_backs_up_conflicts
  install_prunes_retired_links_and_retires_skill_copies
  install_preserves_user_pi_state
}

if [[ "${1:-}" == "" ]]; then
  run_all_tests
  printf 'install: pass\n'
else
  "$1"
fi
