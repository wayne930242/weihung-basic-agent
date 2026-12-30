"""Every pinned package source; `scripts/pi-pins.py` rewrites the versions in this file, so it imports nothing."""

BRIDGE_SOURCE = "git:github.com/wayne930242/pi-claude-bridge@6e25f125f74a94091b5b360df0ace643f82a6442"
# @pify/memory 0.14.1 (our fork). Switched off on 2026-12-30: nothing is loaded, so no session reads or writes memory. The files stay
# as history, which Straw Boss's `find_past` searches. The pin goes once their entries have moved into the projects' own files.
MEMORY_SOURCE = "git:github.com/wayne930242/memory@a4bc983c2accf982255df16c80e01f98b5ce72a8"
QUOTAS_SOURCE = "npm:@latentminds/pi-quotas@0.6.1"
CLAUDE_RULES_SOURCE = "npm:pi-code@1.10.5"
# Every other revision of a pinned git package, including an unpinned spec, is retired for the current pin.
PINNED_GIT = {source.partition("@")[0]: source for source in (BRIDGE_SOURCE, MEMORY_SOURCE)}
# Versioned specs keep every machine on the same release; `pi update` skips them, so bump them here.
# A filter that loads one file starts with `!**`: `pi config` rewrites the `+` pattern it switches, and without the exclusion
# the package's other files would load.
# Catppuccin Mocha with only official palette colors, matching Herdr, Ghostty, and SketchyBar; the filter loads Mocha alone.
THEME_PACKAGE = {"source": "npm:@sherif-fanous/pi-catppuccin@0.3.0", "themes": ["!**", "+themes/catppuccin-mocha.json"]}
MEMORY_PACKAGE = {"source": MEMORY_SOURCE, "extensions": ["!**"], "skills": ["!**"]}
# Both monitors register the same tools, so the installer switches their settings entry in one step.
UPSTREAM_MONITOR = "npm:pi-loop-monitor"
MONITOR_PACKAGE = "npm:pi-todo-monitor@0.5.0"
# Retire the fork and both npm variants together, including the disabled original.
RETIRED_COMPACTION = ("git:github.com/wayne930242/pi-jev-compaction", "npm:pi-jev-compaction", "npm:@lienat/pi-jev-compaction")
# Registry packages this setup installed before and now drops; install removes them from settings.
# pi-curated-themes shipped a catppuccin-mocha with off-palette accents; pi-secret-drop is now part of pi-robot-hand;
# pi-straw-boss hosts subagents since 0.110.0 (the `subagent` tools on its Maestro engine) and stands down beside
# pi-herdr-agents, so both its npm release and the wayne930242 fork pin are retired; the pi-antigravity fork pin
# gave way to the npm release once upstream shipped its change, and the npm release is retired too: Google suspended the
# account for using Antigravity through a third-party tool (its FAQ calls that a Terms of Service violation).
# Straw Boss on pi moved from the straw-boss git repository to the pi-straw-boss npm package; pi-web-access left then and is pinned again below;
# pi-herdr-doc-review gave way to pi-better-show, which registers the same show_doc and so must never load beside it;
# pi-ask-user gave way to rpiv-ask-user-question, whose answer channel lets pi-straw-boss answer from the browser.
RETIRED_SOURCES = ("git:github.com/wayne930242/pi-antigravity", "npm:pi-antigravity", "npm:pi-herdr-doc-review", "npm:@victor-software-house/pi-curated-themes", "npm:pi-secret-drop", "npm:pi-herdr-agents",
                   "git:github.com/wayne930242/pi-herdr-agents",
                   "git:github.com/wayne930242/straw-boss", "npm:pi-ask-user",
                   *RETIRED_COMPACTION,
                   "git:github.com/wayne930242/pi-quotas",
                   # Our fork registers the same memory tools.
                   "npm:@pify/memory",
                   # It kept a full gzip copy of the session on every checkpoint with no retention: 192 GB in a month.
                   "npm:@moyai/pi-session-hoarder",
                   # aaaav before 1.0 was installed from git; a machine whose state never recorded that install still sheds it.
                   "git:github.com/wayne930242/aaaav",
                   # pi-aaaav was renamed pi-anchorloop at 2.0.0.
                   "npm:pi-aaaav",
                   # Phoenix traces saw little use; the package and its local Phoenix server were retired.
                   "npm:pi-phoenix-otel",
                   # The pi-lens fork pin gave way to the npm release once upstream shipped its change.
                   "git:github.com/wayne930242/pi-lens",
                   # pi-lens ran diagnostics and language servers after every edit and cost too much CPU and memory.
                   "npm:pi-lens",
                   # pi-straw-boss ships the roles (its roles/ pack, from 0.79.0); /plan and the plan skill left with it.
                   "npm:pi-herdr-roles",
                   # pi-todo-ledger forks it with the same todo tool and a public ledger contract; pi must never load both.
                   "npm:@juicesharp/rpiv-todo",
                   UPSTREAM_MONITOR,
                   # The agent-desktop CLI (AGENT_DESKTOP) took over desktop app control; its tools no longer sit in every prompt.
                   "npm:@injaneity/pi-computer-use")
# pi-code loads only claude-rules.ts, which reads each project's .claude/rules as Claude Code does;
# its other extensions duplicate the todo, MCP, subagent, and web packages below.
CLAUDE_RULES_PACKAGE = {"source": CLAUDE_RULES_SOURCE, "extensions": ["!**", "+extensions/claude-rules.ts"]}
PACKAGES = [
    BRIDGE_SOURCE,
    "npm:pi-mcp-adapter@7.0.1",
    "npm:pi-intercom@0.19.0",
    "npm:@juicesharp/rpiv-ask-user-question@2.16.0",
    # Keep Straw Boss, anchorloop and pi-evals compatible with the ledger's todo/v1 checkpoints and todo/delta-v1 changes.
    "npm:pi-todo-ledger@0.28.1",
    THEME_PACKAGE,
    "npm:pi-open-tui@0.5.2",
    QUOTAS_SOURCE,
    # auto-thinking: Jev picks the thinking level per prompt (Claude sessions once, at the first prompt); `/auto-thinking on|off`.
    "npm:pi-jev-picks@0.2.0",
    # prose_watch: an AI-tone check (Jev) on the prose files a writing task arms.
    "npm:pi-prose-watch@0.3.0",
    "npm:cc-safety-net@2.12.7",
    "npm:pi-codex-image-gen@0.4.0",
    "npm:pi-robot-hand@0.10.0",
    "npm:pi-auto-tab-name@0.2.0",
    # show_doc: documents in the browser, answers back as messages; it replaced pi-herdr-doc-review (same tool name).
    "npm:pi-better-show@0.14.0",
    # Straw Boss coordination in Herdr: opt-in main agents per tab, an on-demand tower per workspace, scoped broadcast,
    # and the subagent host (`subagent`, `subagent_cancel`, `subagent_resume`, `subagents_list`), which reads its model
    # routing from ~/.pi/agent/herdr-agents/config.json. Its TTSR extension watches rules even outside Herdr.
    "npm:pi-straw-boss@0.207.0",
    MEMORY_PACKAGE,
    MONITOR_PACKAGE,
    # /evals and evals_query: records how skills, tools and packages are used (derived features only, never transcript text),
    # checks anchorloop process adherence, reports the impact of pin, routing and rule changes, and warns once at a main session start when a check clearly dropped after one.
    "npm:pi-evals@0.15.1",
    # team_work: start, hand off, pick up and close tracker tickets through ttt; a handoff posts only after the user confirms it.
    "npm:pi-team-work@0.11.0",
    "npm:@narumitw/pi-goal@0.59.0",
    # Named provider OAuth accounts (several Codex logins, like cc switch for Claude); switching is manual, never automatic rotation.
    "npm:@narumitw/pi-accounts@0.55.0",
    # web_search and fetch_content: Exa first, then Brave, Tavily and others whose keys the environment holds; it took over from pi-antigravity's search.
    "npm:pi-web-access@0.49.0",
    # Directory layers: a trusted folder with .pi/layer.json gives its skills, prompts, context, path-scoped rules and MCP servers
    # to every session inside it, also to its submodules and linked worktrees elsewhere; trusted roots live in ~/.pi/agent/pi-layers.json.
    "npm:pi-layers@0.3.0",
    CLAUDE_RULES_PACKAGE,
]
# The Herdr plugins in pi-straw-boss, each installed with `herdr plugin install` at its tag: plugin id, repository path, tag,
# and the state key that records whether the user had it before install. They change less often than the pi package:
# scripts/pi-pins.py moves a tag to the newest release only when that folder differs there. herdr-plugin is the sidebar's net view (prefix+alt+n); herdr-reaper closes the
# panes agents leave in worktree workspaces, removes their clean checkouts, and keeps pinned workspaces (prefix+P).
HERDR_PLUGINS = (
    ("wayne930242.straw-boss", "wayne930242/pi-straw-boss/herdr-plugin", "v0.50.0", "straw_boss_plugin_preinstalled"),
    ("wayne930242.straw-boss-reaper", "wayne930242/pi-straw-boss/herdr-reaper", "v0.88.0", "reaper_plugin_preinstalled"),
)
# The Playwriter CLI drives the user's own Chrome through its extension; playwriter-relay.ts starts its relay.
PLAYWRITER = "playwriter@0.17.0"
# The agent-desktop CLI controls desktop apps through the accessibility tree (AX, UIA, AT-SPI). Ref actions are headless
# by default: no pointer move, no focus change. skills/agent-desktop points agents at the guides the binary carries.
AGENT_DESKTOP = "agent-desktop@1.4.1"
# team-toon-tack: the ttt CLI, the managing-linear-tasks skill and the /ttt-* prompts (resources.py). Pinned like every other
# package, since an unattended computer runs it in the account that holds a person's Linear key.
TEAM_TOON_TACK = "team-toon-tack@4.5.1"
# The statechart skill (MIT, Lauren Tan's pstack in cursor/plugins) and the TLC jar it runs, both fetched at a fixed
# revision or checksum (scripts/pi_root/resources.py). The skill's own runner would install Java and the jar through mise;
# the installer fetches the jar itself and the installed wrapper points the runner at it, so mise is not needed.
# Bump by hand: set `rev` to a commit of the repository, and `jar_url` plus `jar_sha256` to a tla2tools release.
STATECHART = {
    "git": "https://github.com/cursor/plugins.git",
    "rev": "a5539b15a3d56e04992565aafee2b37051329ce3",
    "path": "harness/pstack/claude-code/skills/statechart",
    "jar_url": "https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar",
    "jar_sha256": "936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88",
}
# The unattended install profile (scripts/pi_root/unattended.py) leaves these out: packages and skills that need a person at the
# computer, a desktop, or an interactive login. Names carry no version, so a pin bump never touches them.
UNATTENDED_DROPS = (
    "npm:cc-safety-net",
    "npm:pi-codex-image-gen",
    "npm:pi-robot-hand",
    "npm:pi-open-tui",
    "npm:pi-better-show",
    "npm:pi-auto-tab-name",
    "npm:pi-prose-watch",
    # nobody answers a question on an unattended computer
    "npm:@juicesharp/rpiv-ask-user-question",
)
# statechart needs a Java runtime, which the box has not been checked for; add it back once it has.
# agent-desktop needs a desktop session, which the box's agents never drive.
UNATTENDED_DROPPED_SKILLS = ("agent-desktop", "going-to-sleep", "recording-with-obs", "statechart")
# anchorloop, the workflow skills and extensions; PI_ANCHORLOOP_ROOT swaps in a checkout for testing.
ANCHORLOOP_PACKAGE = "npm:pi-anchorloop@3.26.0"
