#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=scripts/python.sh
source "$SCRIPT_DIR/python.sh"
SKILLS_DIR="$REPO_ROOT/skills"
RULES_DIR="$REPO_ROOT/rules"
CODEBASE_MEMORY_INSTALL_URL="https://raw.githubusercontent.com/DeusData/codebase-memory-mcp/main/install.sh"

OVERLAY_ROOT=""
SAVED_OVERLAY=""
NO_OVERLAY=0
PROFILE=""
CLAUDE_RULES_ARG=""
PREFLIGHT_ARGS=()
TARGET_HOME="${HOME}"
FORCE=0
CHECK=0
SKIP_EXTERNAL=0
WITH_ORCA=0
BACKUP_ROOT=""

usage() {
  cat <<'EOF'
Usage: bash scripts/install.sh [--home PATH] [--check | --force] [--skip-external] [--overlay PATH | --no-overlay] [--profile default|unattended]
                               [--browser ego-lite|playwriter] [--keep-playwriter-cli | --release-playwriter-cli]
                               [--with-herdr | --no-herdr] [--with-orca]
                               [--claude-rules | --no-claude-rules]
                               [--models-file PATH | --no-models-file]

Installs this repository's pi setup:
  - ~/.pi/agent/flows/*.yaml   links to pi/flows/ from this checkout and its overlay
  - ~/.pi/agent/agents/*.md    links to pi/agents/ (subagent roles) from this checkout and its overlay
  - ~/.agents/skills/*/        links to skills/ (and the overlay's skills/)
  - ~/.pi/agent/rules          link to rules/, or a folder with a link per rule when the overlay has pi/rules/
  - removes the retired ~/.pi/agent/agents link to agents/ (pi-straw-boss ships the roles)
  - ~/.local/bin/codebase-memory-mcp when missing
  - --profile unattended (saved; a bare run keeps it, --profile default restores) leaves out the desktop-only packages,
    skills and tools and uses pi/AGENTS.unattended.md.in
  - everything scripts/pi-target.py install manages: pi itself, the optional Herdr
    integration and plugins, pi packages, anchorloop, this repository's pi package, the
    generated ~/.pi/agent/AGENTS.md, model routing, UI settings,
    the overlay's optional plugins (when their checkouts exist), team-toon-tack,
    and, when agy is on PATH, Antigravity CLI's cc-safety-net plugin and its
    ~/.gemini/config AGENTS.md, skills.json and mcp_config.json

Pass --skip-external to install configuration only, without npm, pi, Herdr,
or network installers.

--browser ego-lite (default, including upgrades) uses the app's ego-browser
skill. Install ego lite and finish onboarding separately. --browser playwriter
selects the previous browser setup. Both profiles remember your choice.
With ego lite, --keep-playwriter-cli leaves the existing CLI untouched on
this and later installs. --release-playwriter-cli removes it only if Basic
installed it. Selecting Playwriter again resumes normal CLI management.

--no-herdr skips the Herdr CLI, leaving any existing integration and plugins
in place. Basic remembers this choice until --with-herdr restores the default
on either profile. Uninstall still removes Herdr items Basic added earlier.

--with-orca enables Orca skills and browser guidance in pi on the default
profile until the next install. Combine it with --no-herdr to skip Herdr.
With external installs enabled in your own home, it also installs SB Net in
local Orca. If Orca needs approval, review its grants and retry just that
step with the printed scripts/install-orca.py command.

Start pi in a Herdr pane by default or in an Orca terminal with
--no-herdr --with-orca. In a plain terminal, pi runs without Straw Boss
subagent dispatch.

--overlay PATH layers a second checkout over this one: its skills/ are linked
beside ours, its pi/AGENTS.append.md is appended to the generated AGENTS.md, and
its overlay.json may declare optional plugins. The WEIHUNG_OVERLAY variable
does the same. The install records the overlay, so a later install or uninstall
without --overlay keeps it; --no-overlay installs without it.

--no-claude-rules leaves the claude-rules extension (npm:pi-code's extensions/claude-rules.ts,
which appends path-scoped ~/.claude/rules docs to tool results) out of pi's packages and removes it
when an earlier install added it; the choice is saved, so a bare run keeps it. --claude-rules
(the default) installs it again. Claude Code itself is untouched.

--models-file PATH replaces the profile's shared subagent model routing
with a host JSON file. Later installs re-read the recorded file;
--no-models-file clears the override and restores the profile's shared routing.

--check names every hand edit an install would stop at, changes nothing, and
fails when there is one.

Defaults to failing on conflicts, all named at once before anything changes. Pass --force to back up conflicting targets
before replacing them.
EOF
}

log() {
  printf '%s\n' "$*"
}

fail() {
  printf 'Error: %s\n' "$*" >&2
  exit 1
}

ensure_backup_root() {
  if [[ -n "$BACKUP_ROOT" ]]; then
    return
  fi

  local stamp
  stamp="$(date +%Y%m%d-%H%M%S)"
  BACKUP_ROOT="$TARGET_HOME/.local/state/weihung-agent-root/backups/$stamp"
  mkdir -p "$BACKUP_ROOT"
}

backup_target() {
  local dest="$1"
  local rel_dest="${dest#"$TARGET_HOME"/}"

  ensure_backup_root
  mkdir -p "$BACKUP_ROOT/$(dirname "$rel_dest")"
  mv "$dest" "$BACKUP_ROOT/$rel_dest"
  log "Backed up $dest -> $BACKUP_ROOT/$rel_dest"
}

install_link() {
  local src="$1"
  local dest="$2"

  mkdir -p "$(dirname "$dest")"

  if [[ -L "$dest" ]] && [[ "$(readlink "$dest")" == "$src" ]]; then
    log "OK: $dest"
    return
  fi

  # A link into this checkout or its overlay is ours (a checkout that moved or was split leaves a stale one): re-point it.
  if [[ -L "$dest" ]] && is_managed_target "$(readlink "$dest")"; then
    rm "$dest"
    log "Re-pointed $dest"
  fi

  if [[ -e "$dest" || -L "$dest" ]]; then
    if [[ "$FORCE" -ne 1 ]]; then
      fail "$dest already exists. Re-run with --force to back it up and replace it."
    fi
    backup_target "$dest"
  fi

  ln -s "$src" "$dest"
  log "Linked $dest -> $src"
}

# Adds a place install links into to the preflight's list when something of the user's stands there.
note_taken() {
  local src="$1"
  local dest="$2"

  if [[ -L "$dest" ]] && { [[ "$(readlink "$dest")" == "$src" ]] || is_managed_target "$(readlink "$dest")"; }; then return 0; fi
  if [[ -e "$dest" || -L "$dest" ]]; then check_args+=("--taken=$dest"); fi
}

is_in_list() {
  local target="$1"
  shift
  local item
  for item in "$@"; do
    if [[ "$item" == "$target" ]]; then
      return 0
    fi
  done
  return 1
}

is_managed_target() {
  local target="$1"
  [[ "$target" == "$REPO_ROOT"/* ]] && return 0
  # The recorded overlay counts too, so --no-overlay and a changed overlay still prune the links the old one made.
  [[ -n "$OVERLAY_ROOT" && "$target" == "$OVERLAY_ROOT"/* ]] && return 0
  [[ -n "$SAVED_OVERLAY" && "$target" == "$SAVED_OVERLAY"/* ]]
}

# Whether a folder is one install made: it holds links into this checkout or its overlay and nothing else.
holds_only_managed_links() {
  local dir="$1"
  local entry
  local found=1

  [[ -d "$dir" && ! -L "$dir" ]] || return 1
  while IFS= read -r entry; do
    if [[ ! -L "$entry" ]] || ! is_managed_target "$(readlink "$entry")"; then return 1; fi
    found=0
  done < <(find "$dir" -maxdepth 1 -mindepth 1)
  return "$found"
}

prune_managed_entries() {
  local target_dir="$1"
  shift
  local allowed=("$@")

  [[ -d "$target_dir" ]] || return 0

  while IFS= read -r link; do
    local link_name
    link_name="$(basename "$link")"
    local link_target
    link_target="$(readlink "$link" || true)"

    if is_managed_target "$link_target"; then
      if ! is_in_list "$link_name" ${allowed[@]+"${allowed[@]}"} || [[ ! -e "$link" ]]; then
        rm "$link"
        log "Pruned retired managed link $link"
      fi
    fi
  done < <(find "$target_dir" -maxdepth 1 -mindepth 1 -type l | sort)
}

# pi reads personal skills from ~/.agents/skills. Directory copies left there
# under a repository skill name are stale snapshots, so they move to the backup
# before the repository links take their place.
retire_skill_copies() {
  local skills_dir="$1"
  shift
  local name

  for name in "$@"; do
    if [[ -e "$skills_dir/$name" && ! -L "$skills_dir/$name" ]]; then
      backup_target "$skills_dir/$name"
    fi
  done
}

install_codebase_memory_mcp() {
  local bin_dir="$TARGET_HOME/.local/bin"

  if [[ -x "$bin_dir/codebase-memory-mcp" ]]; then
    log "OK: $bin_dir/codebase-memory-mcp"
    return
  fi

  # The upstream installer downloads a large binary, so a sandboxed run skips it. pi-target.py registers the
  # server with pi-mcp-adapter itself, which is why --skip-config keeps the installer out of other agents' configs.
  if [[ "$SKIP_EXTERNAL" -eq 1 ]]; then
    log "Skipping codebase-memory-mcp: --skip-external installs configuration only."
    return
  fi

  log "Installing codebase-memory-mcp from $CODEBASE_MEMORY_INSTALL_URL"
  curl -fsSL "$CODEBASE_MEMORY_INSTALL_URL" | bash -s -- --dir "$bin_dir" --skip-config
  if [[ ! -x "$bin_dir/codebase-memory-mcp" ]]; then
    log "codebase-memory-mcp install did not produce $bin_dir/codebase-memory-mcp"
    exit 1
  fi
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --home)
      [[ $# -ge 2 ]] || fail "--home requires a path"
      TARGET_HOME="$2"
      shift 2
      ;;
    --check)
      CHECK=1
      shift
      ;;
    --force)
      FORCE=1
      shift
      ;;
    --skip-external)
      SKIP_EXTERNAL=1
      shift
      ;;
    --with-herdr|--no-herdr|--keep-playwriter-cli|--release-playwriter-cli)
      PREFLIGHT_ARGS+=("$1")
      shift
      ;;
    --with-orca)
      WITH_ORCA=1
      shift
      ;;
    --overlay)
      [[ $# -ge 2 ]] || fail "--overlay requires a path"
      OVERLAY_ROOT="$2"
      shift 2
      ;;
    --no-overlay)
      NO_OVERLAY=1
      shift
      ;;
    --profile)
      [[ $# -ge 2 ]] || fail "--profile requires default or unattended"
      PROFILE="$2"
      shift 2
      ;;
    --browser)
      [[ $# -ge 2 && -n "$2" && "$2" != --* ]] || fail "--browser requires ego-lite or playwriter"
      PREFLIGHT_ARGS+=("--browser=$2")
      shift 2
      ;;
    --claude-rules)
      [[ -z "$CLAUDE_RULES_ARG" || "$CLAUDE_RULES_ARG" == "--claude-rules" ]] || fail "--claude-rules and --no-claude-rules cannot be combined"
      CLAUDE_RULES_ARG="--claude-rules"
      shift
      ;;
    --no-claude-rules)
      [[ -z "$CLAUDE_RULES_ARG" || "$CLAUDE_RULES_ARG" == "--no-claude-rules" ]] || fail "--claude-rules and --no-claude-rules cannot be combined"
      CLAUDE_RULES_ARG="--no-claude-rules"
      shift
      ;;
    --models-file)
      [[ $# -ge 2 && -n "$2" && "$2" != --* ]] || fail "--models-file requires a path"
      PREFLIGHT_ARGS+=("--models-file=$2")
      shift 2
      ;;
    --no-models-file)
      PREFLIGHT_ARGS+=(--no-models-file)
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      fail "unknown argument: $1"
      ;;
  esac
done

# An install profile (not a model profile): unattended leaves out the packages, skills and tools that need a person at the computer.
# No profile given: keep the one the last install recorded.
case "$PROFILE" in ""|default|unattended) ;; *) fail "unknown profile: $PROFILE (use default or unattended)" ;; esac
SAVED_OVERLAY="$("$PYTHON" "$REPO_ROOT/scripts/pi-target.py" saved-overlay --home "$TARGET_HOME")"
if [[ "$NO_OVERLAY" -eq 1 ]]; then
  [[ -z "$OVERLAY_ROOT" ]] || fail "--overlay and --no-overlay cannot be combined"
  unset WEIHUNG_OVERLAY
else
  OVERLAY_ROOT="${OVERLAY_ROOT:-${WEIHUNG_OVERLAY:-}}"
  # No overlay given: keep the one the last install recorded.
  OVERLAY_ROOT="${OVERLAY_ROOT:-$SAVED_OVERLAY}"
fi
if [[ -n "$OVERLAY_ROOT" ]]; then
  [[ -d "$OVERLAY_ROOT" ]] || fail "overlay $OVERLAY_ROOT is not a directory; pass --overlay PATH, or --no-overlay to install without it"
  OVERLAY_ROOT="$(cd -- "$OVERLAY_ROOT" && pwd -P)"
  export WEIHUNG_OVERLAY="$OVERLAY_ROOT"
fi

dropped_skills=()
while IFS= read -r skill_name; do
  [[ -z "$skill_name" ]] || dropped_skills+=("$skill_name")
done < <("$PYTHON" "$REPO_ROOT/scripts/pi-target.py" dropped-skills --home "$TARGET_HOME" ${PROFILE:+--profile "$PROFILE"})

root_skills=()
skill_sources=()
skill_roots=("$SKILLS_DIR")
if [[ -n "$OVERLAY_ROOT" && -d "$OVERLAY_ROOT/skills" ]]; then skill_roots+=("$OVERLAY_ROOT/skills"); fi
for skills_root in "${skill_roots[@]}"; do
  while IFS= read -r skill_dir; do
    skill_name="$(basename "$skill_dir")"
    if is_in_list "$skill_name" ${dropped_skills[@]+"${dropped_skills[@]}"}; then continue; fi
    if is_in_list "$skill_name" ${root_skills[@]+"${root_skills[@]}"}; then
      fail "skill $skill_name exists in both $SKILLS_DIR and the overlay"
    fi
    root_skills+=("$skill_name")
    skill_sources+=("$skill_dir")
  done < <(find "$skills_root" -maxdepth 1 -mindepth 1 \( -type d -o -type l \) | sort)
done

flow_roots=("$REPO_ROOT/pi/flows")
if [[ -n "$OVERLAY_ROOT" ]]; then flow_roots+=("$OVERLAY_ROOT/pi/flows"); fi
flow_names=()
flow_sources=()
for flow_root in "${flow_roots[@]}"; do
  for source in "$flow_root"/*.yaml; do
    [[ -f "$source" ]] || continue
    name="${source##*/}"
    if is_in_list "$name" ${flow_names[@]+"${flow_names[@]}"}; then
      fail "duplicate flow: $REPO_ROOT/pi/flows/$name and $source"
    fi
    flow_names+=("$name")
    flow_sources+=("$source")
  done
done
role_roots=("$REPO_ROOT/pi/agents")
if [[ -n "$OVERLAY_ROOT" ]]; then role_roots+=("$OVERLAY_ROOT/pi/agents"); fi
role_names=()
role_sources=()
for role_root in "${role_roots[@]}"; do
  for source in "$role_root"/*.md; do
    [[ -f "$source" ]] || continue
    name="${source##*/}"
    if is_in_list "$name" ${role_names[@]+"${role_names[@]}"}; then
      fail "duplicate subagent role: $REPO_ROOT/pi/agents/$name and $source"
    fi
    role_names+=("$name")
    role_sources+=("$source")
  done
done
rule_names=()
rule_sources=()
# An overlay with rules of its own turns the one link to rules/ into a folder that links each file of both.
if [[ -n "$OVERLAY_ROOT" ]] && compgen -G "$OVERLAY_ROOT/pi/rules/*.md" >/dev/null; then
  for source in "$RULES_DIR"/*.md "$OVERLAY_ROOT"/pi/rules/*.md; do
    name="${source##*/}"
    if is_in_list "$name" ${rule_names[@]+"${rule_names[@]}"}; then
      fail "duplicate rule: $RULES_DIR/$name and $source"
    fi
    rule_names+=("$name")
    rule_sources+=("$source")
  done
fi
rules_dest="$TARGET_HOME/.pi/agent/rules"
flow_dest="$TARGET_HOME/.pi/agent/flows"
role_dest="$TARGET_HOME/.pi/agent/agents"

# Validate the options and the selected models, and name every hand edit in the way, before anything changes.
check_args=(--home "$TARGET_HOME")
if [[ "$NO_OVERLAY" -eq 1 ]]; then check_args+=(--no-overlay); fi
if [[ "$SKIP_EXTERNAL" -eq 1 ]]; then check_args+=(--skip-external); fi
if [[ "$FORCE" -eq 1 && "$CHECK" -eq 0 ]]; then check_args+=(--force); fi
if [[ -n "$PROFILE" ]]; then check_args+=(--profile "$PROFILE"); fi
for source in ${flow_sources[@]+"${flow_sources[@]}"}; do note_taken "$source" "$flow_dest/${source##*/}"; done
for source in ${role_sources[@]+"${role_sources[@]}"}; do note_taken "$source" "$role_dest/${source##*/}"; done
for index in "${!root_skills[@]}"; do
  dest="$TARGET_HOME/.agents/skills/${root_skills[$index]}"
  # A folder there is a stale copy, which retire_skill_copies backs up without asking.
  if [[ -L "$dest" ]]; then note_taken "${skill_sources[$index]}" "$dest"; fi
done
if [[ "${#rule_sources[@]}" -gt 0 && -d "$rules_dest" && ! -L "$rules_dest" ]]; then
  for source in "${rule_sources[@]}"; do note_taken "$source" "$rules_dest/${source##*/}"; done
elif ! holds_only_managed_links "$rules_dest"; then
  note_taken "$RULES_DIR" "$rules_dest"
fi
"$PYTHON" "$REPO_ROOT/scripts/pi-target.py" install-preflight "${check_args[@]}" ${PREFLIGHT_ARGS[@]+"${PREFLIGHT_ARGS[@]}"}
if [[ "$CHECK" -eq 1 ]]; then
  log "No conflicts: an install would replace no hand edit."
  exit 0
fi

mkdir -p "$TARGET_HOME/.agents/skills"
prune_managed_entries "$flow_dest" ${flow_names[@]+"${flow_names[@]}"}
for source in ${flow_sources[@]+"${flow_sources[@]}"}; do
  install_link "$source" "$flow_dest/${source##*/}"
done

prune_managed_entries "$TARGET_HOME/.agents/skills" "${root_skills[@]}"
retire_skill_copies "$TARGET_HOME/.agents/skills" "${root_skills[@]}"

for index in "${!root_skills[@]}"; do
  install_link "${skill_sources[$index]}" "$TARGET_HOME/.agents/skills/${root_skills[$index]}"
done
if [[ "${#rule_sources[@]}" -gt 0 ]]; then
  if [[ -L "$rules_dest" ]] && is_managed_target "$(readlink "$rules_dest")"; then
    rm "$rules_dest"
  elif [[ -L "$rules_dest" || ( -e "$rules_dest" && ! -d "$rules_dest" ) ]]; then
    [[ "$FORCE" -eq 1 ]] || fail "$rules_dest already exists. Re-run with --force to back it up and replace it."
    backup_target "$rules_dest"
  fi
  prune_managed_entries "$rules_dest" "${rule_names[@]}"
  for source in "${rule_sources[@]}"; do install_link "$source" "$rules_dest/${source##*/}"; done
else
  if holds_only_managed_links "$rules_dest"; then
    prune_managed_entries "$rules_dest"
    rmdir "$rules_dest"
  elif [[ "$FORCE" -eq 1 && -d "$rules_dest" && ! -L "$rules_dest" ]]; then
    # This is the last run that knows which links belong to the dropped overlay.
    prune_managed_entries "$rules_dest"
  fi
  install_link "$RULES_DIR" "$rules_dest"
fi
# agents/ held global role overrides that bridged pi-herdr-roles to pi-straw-boss's role pack; it is gone, so its link goes.
# A link to an agents/ of this checkout or its overlay, or a dangling one a moved checkout left, is ours; anything else is the user's.
retired_agents="$(readlink "$TARGET_HOME/.pi/agent/agents" 2>/dev/null || true)"
if [[ -L "$TARGET_HOME/.pi/agent/agents" && "$retired_agents" == */agents ]] \
  && { is_managed_target "$retired_agents" || [[ ! -e "$retired_agents" ]]; }; then
  rm "$TARGET_HOME/.pi/agent/agents"
  log "Removed retired $TARGET_HOME/.pi/agent/agents"
fi

# Subagent roles beside the ones pi-straw-boss ships. The trailing slash lets the prune follow a user's own agents link.
prune_managed_entries "$role_dest/" ${role_names[@]+"${role_names[@]}"}
for source in ${role_sources[@]+"${role_sources[@]}"}; do
  install_link "$source" "$role_dest/${source##*/}"
done

install_codebase_memory_mcp

pi_args=(install --home "$TARGET_HOME")
if [[ "$NO_OVERLAY" -eq 1 ]]; then pi_args+=(--no-overlay); fi
if [[ "$WITH_ORCA" -eq 1 ]]; then pi_args+=(--with-orca); fi
if [[ "$SKIP_EXTERNAL" -eq 1 ]]; then pi_args+=(--skip-external); fi
if [[ "$FORCE" -eq 1 ]]; then pi_args+=(--force); fi
if [[ -n "$PROFILE" ]]; then pi_args+=(--profile "$PROFILE"); fi
if [[ -n "$CLAUDE_RULES_ARG" ]]; then pi_args+=("$CLAUDE_RULES_ARG"); fi
"$PYTHON" "$REPO_ROOT/scripts/pi-target.py" "${pi_args[@]}" ${PREFLIGHT_ARGS[@]+"${PREFLIGHT_ARGS[@]}"}

if [[ "$WITH_ORCA" -eq 1 ]]; then
  if [[ "$SKIP_EXTERNAL" -eq 1 || ! "$TARGET_HOME" -ef "$HOME" ]]; then
    log "Skipping SB Net: Orca requires external installs in your own home."
  else
    "$PYTHON" "$SCRIPT_DIR/install-orca.py"
  fi
fi

log "Install complete."
