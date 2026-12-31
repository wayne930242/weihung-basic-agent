#!/usr/bin/env bash

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_SCRIPT="$REPO_ROOT/scripts/install.sh"
UNINSTALL_SCRIPT="$REPO_ROOT/scripts/uninstall.sh"
# shellcheck source=tests/support/no-agy.sh
source "$REPO_ROOT/tests/support/no-agy.sh"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

run_install() {
  local fake_home="$1"
  shift
  HOME="$fake_home" bash "$INSTALL_SCRIPT" --home "$fake_home" --skip-external "$@" >/dev/null
}

run_uninstall() {
  local fake_home="$1"
  shift
  HOME="$fake_home" bash "$UNINSTALL_SCRIPT" --home "$fake_home" --skip-external "$@" >/dev/null
}

fresh_install_uninstall_removes_managed_files() {
  local temp_dir
  temp_dir="$(mktemp -d)"
  local fake_home="$temp_dir/home"
  local user_skill="$temp_dir/user-skill"
  mkdir -p "$user_skill"

  run_install "$fake_home"
  ln -s "$user_skill" "$fake_home/.agents/skills/user-skill"
  run_uninstall "$fake_home"

  [[ ! -e "$fake_home/.pi/agent/rules" && ! -L "$fake_home/.pi/agent/rules" ]] || fail "expected rules link removed"
  [[ ! -e "$fake_home/.pi/agent/agents" && ! -L "$fake_home/.pi/agent/agents" ]] || fail "expected agents link removed"
  [[ ! -e "$fake_home/.pi/agent/AGENTS.md" ]] || fail "expected generated pi instructions removed"
  [[ ! -e "$fake_home/.pi/agent/.weihung-agent-root.json" ]] || fail "expected install marker removed"
  [[ ! -e "$fake_home/.pi/agent/mcp-adapter.json" ]] || fail "expected managed mcp-adapter.json removed"
  [[ ! -e "$fake_home/.pi-lens/config.json" ]] || fail "expected managed pi-lens config removed"
  [[ ! -e "$fake_home/.pi/agent/open-tui.json" ]] || fail "expected managed open-tui config removed"
  [[ ! -e "$fake_home/.pi/agent/claude-bridge.json" ]] || fail "expected managed claude-bridge config removed"
  [[ -z "$(find "$fake_home/.agents/skills" -type l -lname "$REPO_ROOT/*")" ]] || fail "expected repository skill links removed"
  [[ "$(readlink "$fake_home/.agents/skills/user-skill")" == "$user_skill" ]] || fail "expected user skill link kept"

  rm -rf "$temp_dir"
}

uninstall_restores_backed_up_targets() {
  local temp_dir
  temp_dir="$(mktemp -d)"
  local fake_home="$temp_dir/home"
  mkdir -p "$fake_home/.pi/agent/rules"
  printf 'mine\n' > "$fake_home/.pi/agent/rules/own.md"

  run_install "$fake_home" --force
  run_uninstall "$fake_home"

  [[ -d "$fake_home/.pi/agent/rules" && ! -L "$fake_home/.pi/agent/rules" ]] || fail "expected user rules directory restored"
  [[ "$(cat "$fake_home/.pi/agent/rules/own.md")" == "mine" ]] || fail "expected restored rule content"

  rm -rf "$temp_dir"
}

uninstall_finds_rules_backup_behind_a_newer_backup() {
  local temp_dir
  temp_dir="$(mktemp -d)"
  local fake_home="$temp_dir/home"
  mkdir -p "$fake_home/.pi/agent/rules"
  printf 'mine\n' > "$fake_home/.pi/agent/rules/own.md"

  run_install "$fake_home" --force
  mkdir -p "$fake_home/.local/state/weihung-agent-root/backups/99991231-235959/.pi/agent"
  run_uninstall "$fake_home"

  [[ -d "$fake_home/.pi/agent/rules" && ! -L "$fake_home/.pi/agent/rules" ]] || fail "expected rules restored from an older backup directory"
  [[ "$(cat "$fake_home/.pi/agent/rules/own.md")" == "mine" ]] || fail "expected restored rule content from the older backup"
  rm -rf "$temp_dir"
}

uninstall_keeps_a_foreign_rules_link() {
  local temp_dir
  temp_dir="$(mktemp -d)"
  local fake_home="$temp_dir/home"
  local other="$temp_dir/other-rules"
  mkdir -p "$other"

  run_install "$fake_home"
  rm "$fake_home/.pi/agent/rules"
  ln -s "$other" "$fake_home/.pi/agent/rules"
  run_uninstall "$fake_home"

  [[ "$(readlink "$fake_home/.pi/agent/rules")" == "$other" ]] || fail "expected a rules link owned elsewhere to stay"

  rm -rf "$temp_dir"
}

uninstall_after_dropping_overlay_keeps_only_user_rules() (
  local temp_dir
  temp_dir="$(mktemp -d)"
  trap 'rm -rf "$temp_dir"' EXIT
  local home="$temp_dir/home" overlay="$temp_dir/layer" rules="$temp_dir/home/.pi/agent/rules"
  mkdir -p "$overlay/pi/rules"
  printf 'extra\n' > "$overlay/pi/rules/extra.md"
  run_install "$home" --overlay "$overlay"
  printf 'mine\n' > "$rules/local.md"
  ln -s ../absent "$rules/personal.md"
  run_install "$home" --no-overlay --force
  run_uninstall "$home"
  [[ "$(<"$rules/local.md")" == mine && -L "$rules/personal.md" ]] || fail 'lost local rules'
  [[ ! -L "$rules/shell.md" && ! -L "$rules/extra.md" ]] || fail 'restored managed links'
)

uninstall_merges_rule_backups_newest_first() (
  local temp_dir
  temp_dir="$(mktemp -d)"
  trap 'rm -rf "$temp_dir"' EXIT
  local home="$temp_dir/home" rules="$temp_dir/home/.pi/agent/rules"
  local backups="$home/.local/state/weihung-agent-root/backups"
  local old="$backups/20260101-010101/.pi/agent/rules" new="$backups/20260102-010101/.pi/agent/rules"
  mkdir -p "$temp_dir/layer/pi/rules" "$old" "$new"
  touch "$temp_dir/layer/pi/rules/extra.md"
  run_install "$home" --overlay "$temp_dir/layer"
  printf 'current\n' > "$rules/local.md"
  printf 'older\n' > "$old/first.md"
  printf 'older\n' > "$old/shared.md"
  printf 'newer\n' > "$new/shared.md"
  printf 'newer\n' > "$new/local.md"
  ln -s "$REPO_ROOT/rules/shell.md" "$new/shell.md"
  printf 'original\n' > "$old/shell.md"
  HOME="$home" bash "$UNINSTALL_SCRIPT" --home "$home" --skip-external > "$temp_dir/log"
  [[ -f "$rules/first.md" && "$(<"$rules/first.md")" == older ]] || fail 'missed older backup'
  [[ "$(<"$rules/shared.md")" == newer && "$(<"$rules/local.md")" == current ]] || fail 'overwrote newer rule'
  [[ ! -L "$rules/shell.md" && "$(<"$rules/shell.md")" == original ]] || fail 'managed link hid user backup'
  grep -Fq "Restored $rules/first.md from $old/first.md" "$temp_dir/log" || fail 'missing restore log'
)

run_all_tests() {
  uninstall_after_dropping_overlay_keeps_only_user_rules
  uninstall_merges_rule_backups_newest_first
  fresh_install_uninstall_removes_managed_files
  uninstall_restores_backed_up_targets
  uninstall_finds_rules_backup_behind_a_newer_backup
uninstall_keeps_a_foreign_rules_link
}

if [[ "${1:-}" == "" ]]; then
  run_all_tests
  printf 'uninstall: pass\n'
else
  "$1"
fi
