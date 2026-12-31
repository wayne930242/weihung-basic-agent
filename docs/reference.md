# Reference

The long form of the [README](../README.md): what the installer writes, which packages it pins, and how the pieces fit. Paths are relative to the repository unless they start with `~`.

## New machine

Prerequisites: Node.js with npm, Python 3.10 or newer, Git, and Claude Code logged in with the account that should serve Claude models.
Both install profiles expect `herdr` on `PATH` by default.
Without Herdr, use `bash scripts/install.sh --no-herdr` for the last step below.

```bash
git clone https://github.com/wayne930242/weihung-basic-agent ~/projects/weihung-basic-agent
cd ~/projects/weihung-basic-agent
bash scripts/install.sh
```

Start `pi` in a Herdr pane for the default setup or in an Orca terminal for `--no-herdr --with-orca`.
Straw Boss needs one of these environments to launch subagents.
With `--no-herdr` alone, pi also runs in a plain terminal without subagent dispatch.
Run `/login` for OpenAI Codex.
Claude models need no pi login; the bridge uses Claude Code's.
For [browser work](#browser), install ego lite on the host where pi runs browser commands.

An overlay (`--overlay PATH`) layers a second checkout over this one: its skills and flow templates are linked beside ours, its `pi/AGENTS.append.md` is appended to the generated `~/.pi/agent/AGENTS.md` (a section whose `## ` heading is already there replaces that section), the `providers` of its `pi/models.json` are merged into `~/.pi/agent/models.json` (uninstall, or dropping a provider, puts back what it replaced), and its `overlay.json` may declare optional plugins, each a pi package in a checkout that may be absent (the plugin's `variable` environment variable overrides its default path). `overlay.json` looks like `{"plugins": {"alpha": {"name": "alpha", "variable": "PI_ALPHA_ROOT", "path": "../alpha"}}}`, with `path` relative to the overlay. The install records the overlay in the marker, so a later install or uninstall without `--overlay` (the daily `pi-pins.py auto` runs this repository's installer bare) keeps it, and uninstall removes the overlay's links and plugins even when its checkout is gone; `--no-overlay` installs without it.

Installer options:

- `--browser ego-lite|playwriter` selects the [browser setup](#browser) independently of `--profile`.
- `--home PATH` installs into another home directory, for example a throwaway smoke test.
- `--skip-external` writes configuration only: no npm, pi package, Herdr, or network installs.
- `--no-herdr` skips the Herdr CLI and leaves existing integrations and plugins in place.
  Basic still installs `pi-straw-boss` and writes its model routing in `~/.pi/agent/herdr-agents/config.json`.
  The marker records the choice as `herdr_enabled`, so a bare reinstall, including `pi-pins.py auto`, keeps it.
  `--with-herdr` restores the default for subsequent installs, starting with this run.
- `--with-orca` enables Orca guidance in pi and installs [SB Net](#sb-net-for-orca) in local Orca, independently of the Herdr setting.
- `--models-file PATH` sets and remembers a host model routing file; `--no-models-file` clears it and uses the install profile's shared models.
- `--check` names the hand edits an install would stop at, changes nothing, and fails when there is one.
- `--force` backs up conflicting targets to `~/.local/state/weihung-agent-root/backups/<timestamp>/` before replacing them. Without it, an install that meets a conflict names every hand edit in the way at once and changes nothing.

The installer is idempotent; re-run it after pulling changes.
`bash scripts/uninstall.sh` (same `--home` and `--skip-external` options) removes this repository's links, packages, generated instructions, and settings, and restores what the install backed up.
If Basic has always skipped Herdr, uninstall never calls it.
If Basic previously installed the pi integration or Herdr plugins, keep `herdr` on `PATH` until uninstall finishes, even after `--no-herdr`.
If uninstall needs `herdr` and cannot find it, it stops before changing any files, links, or packages.
Put `herdr` back on `PATH` and rerun `bash scripts/uninstall.sh` with the same options.
Plugins that predated Basic stay, as do the pi binary and its logins.

### Browser

New installs and upgrades without a saved browser use ego lite.
Run `bash scripts/install.sh --browser playwriter` to keep the previous setup or `bash scripts/install.sh --browser ego-lite` to switch back.
The marker records `browser`, so an install without the flag keeps the choice, including during automatic updates.

Follow the [ego lite setup guide][ego-setup] and restart pi after onboarding.
The app supplies the CLI and the [shared skill][ego-skill] under `~/.agents/skills/ego-browser/`.
From the session that will run the task, check `command -v ego-browser`, read the skill and run `ego-browser skill` for the installed version's guide.
Check the connection by reading the title of `https://example.com` in a new [Space][ego-space] before opening a signed-in site.
A Space separates pages but can share account state.
A remote worker needs an approved bridge to the browser host or its own compatible installation.

With `--browser playwriter`, desktop sessions use the [Playwriter extension][playwriter-extension] for Chrome and end-to-end tests.
Click its icon to share a tab and click again to revoke access.
Session-free checks use a separately installed `agent-browser`; on an unattended machine this is the only browser in that setup.
The unattended profile never starts the relay.

Basic filters the inactive browser skills out of pi's skill list without editing the files.
If you delete one of these filters from `skills` in `~/.pi/agent/settings.json`, later installs leave it out until you put it back.
The ego lite setup also hides `browser-tools` from the pi-skills clone.
Neither setup imports browser data or changes browser permissions.

By default, switching to ego lite removes the Playwriter CLI if Basic installed it.
If active sessions still need the CLI, run `bash scripts/install.sh --browser ego-lite --keep-playwriter-cli` instead.
Basic records `keep_playwriter_cli` separately from `playwriter_preinstalled`, so reinstalls and automatic updates leave the existing CLI and its ownership unchanged.
Basic neither installs a missing CLI nor starts the relay under ego lite.

When those sessions finish, run `bash scripts/install.sh --release-playwriter-cli` to stay on ego lite and remove only a CLI that Basic installed.
Alternatively, `--browser playwriter` clears the hold and resumes the pinned CLI install on the default profile.
`--skip-external` saves the choice and defers CLI changes until the next install with external tools enabled.
Uninstalling Basic still removes a retained CLI only if Basic installed it.

[ego-setup]: https://egolite.ai/document/en/docs/custom-agent-harness
[ego-skill]: https://github.com/citrolabs/ego-lite/blob/2240a0a7920fd185bbd79394d5c7a804c9892349/skills/ego-browser/SKILL.md
[ego-space]: https://egolite.ai/document/en/docs/space
[playwriter-extension]: https://chromewebstore.google.com/detail/playwriter/jfeammnjpkecdekppnclgkkffahnhfhe

### SB Net for Orca

With local Orca running and its CLI on `PATH`, run `bash scripts/install.sh --no-herdr --with-orca` to add the SB Net panel without Herdr.
Use `bash scripts/install.sh --with-orca` to keep the current Herdr setting.
By default, Basic excludes `orca-cli`, `orca-computer-use` and `orchestration` under `~/.agents/skills/` from pi’s skill list without changing their files.
On the default profile, `--with-orca` removes only the exclusions Basic added and puts Orca browser instructions in `~/.pi/agent/AGENTS.md`.
The next install without the flag restores the default, including during automatic updates.
Use `--skip-external --with-orca` for the guidance alone.
Basic skips the panel in another home directory and skips both steps on the unattended profile.
If Basic is already up to date, run `python3.14 scripts/install-orca.py` to install just the panel from `~/.pi/agent/npm/node_modules/pi-straw-boss/orca-plugin`.
The helper checks the npm package against Basic’s pin and compares the plugin’s own version, source and file hash with Orca’s copy.

SB Net runs a Node.js worker with your account’s access to the machine.
It reads workspaces and agent status and uses workspace write access to focus terminals.
If Orca asks for approval, review the source and permissions it prints.
To approve, run the command Basic prints with `--approve` and the exact fingerprint.
Until then, the running copy stays in place.
Orca manages the plugin and its approvals; uninstalling Basic leaves them in Orca.

## What the install sets up

`scripts/install.sh` links the repository into the home directory and runs `scripts/pi-target.py install`, which:

- installs or upgrades pi (`npm install -g @earendil-works/pi-coding-agent`);
- when Herdr is enabled, installs the pinned Straw Boss plugins and runs `herdr integration install pi` to report each pi session's state to Herdr;
- installs the pinned [Playwriter](https://github.com/remorses/playwriter) CLI (`npm install -g playwriter@0.17.0`) only on the default profile with Playwriter selected;
- installs the pinned [agent-desktop](https://github.com/vercel-labs/agent-desktop) CLI (`npm install -g agent-desktop@1.4.1 --allow-scripts=agent-desktop`: npm 12 blocks install scripts by default, and its postinstall links the native binary), which operates desktop apps through the accessibility tree, headless by default (no pointer move, no focus change); `skills/agent-desktop` points agents at the guides the binary carries (`agent-desktop skills get desktop`). On macOS it needs Accessibility (and Screen Recording for screenshots) for the app that launches it, such as the terminal; `agent-desktop permissions` shows the state. Uninstall removes it only when this install added it. It replaced `@injaneity/pi-computer-use`: install retires that package and gives back the `headless` key an earlier install set in `~/.pi/agent/extensions/pi-computer-use.json`; its helper app `~/Applications/pi-computer-use.app` stays until you delete it;
- installs the pi packages below, anchorloop, and this repository as a local pi package.
  The installer sets `npm_config_allow_git=all` for `pi` installs and removals unless the caller set it, so npm 12 can rebuild older package trees with Git dependencies;
- generates `~/.pi/agent/AGENTS.md` from [pi/AGENTS.md.in](pi/AGENTS.md.in);
- sets UI settings, the subagent host's pane placement and models (`~/.pi/agent/herdr-agents/config.json`, which pi-straw-boss reads), and MCP host-config discovery;
- ports resources pi cannot install as packages: team-toon-tack, pi-skills, and the pinned statechart skill;
- when Antigravity CLI (`agy`) is on PATH, under the default profile, writes its [global rules, skill manifest, MCP servers and Maestro hook](#antigravity-cli) and runs the pinned cc-safety-net's own installer (`npx -y cc-safety-net@<pin> install --agy-cli`, the version taken from the `npm:cc-safety-net` pin), which runs `agy plugin install` into `~/.gemini/config/plugins/cc-safety-net` and guards `run_command` and `manage_task` input with a PreToolUse hook. The pin selects only the installer: it fetches the plugin from the upstream `plugin` branch as it stands, so the step first reads that branch's `.antigravity-plugin/plugin.json` (`PI_AGY_PLUGIN_MANIFEST_URL` overrides the URL for tests). The installer runs only when that version equals the pin's. When the branch is ahead or cannot be read, the step keeps whatever plugin is installed and prints one warning naming both versions (and that agy has no guard if none is installed); the install still succeeds, so `pi-pins.py auto` never rejects a pin over it. A failing installer and a plugin that lands off the pin also only warn. Other `~/.gemini/config/hooks.json` groups stay; when the installer drops a legacy `cc-safety-net hook --agy-cli` entry from that file, the install keeps the file as it was and uninstall puts it back, unless it changed since. Uninstall runs `uninstall --agy-cli` only when this install added the plugin; the unattended profile takes it back out.

Every file it writes is recorded in `~/.pi/agent/.weihung-agent-root.json`, so uninstall removes exactly those files and restores the previous settings values.

### Links

| Home path | Source |
|---|---|
| `~/.pi/agent/flows/<name>.yaml` | Links to `pi/flows/*.yaml` in this checkout and the overlay. A filename present in both stops the install. Reinstalling prunes stale links, including those from a previous overlay; uninstall removes the managed links. |
| `~/.pi/agent/agents/<role>.md` | Links to `pi/agents/*.md` in this checkout and the overlay: subagent roles beside the ones pi-straw-boss ships. Basic's `pretraining-worker` does all AI pretraining work and runs on Astra only. A filename present in both stops the install. Reinstalling prunes stale links; uninstall removes the managed links and keeps your own files. |
| `~/.agents/skills/<name>` | [skills/](skills/): `orchestrate`, `agent-desktop`, `publishing-pi-extensions`, `maintaining-pi-setup`, `recording-with-obs`, `going-to-sleep`, and `briefing-gpt-agents`, plus the overlay's `skills/`. `orchestrate` is the skill pi-herdr-roles carried, trimmed to one routine reviewer plus an optional cross-family verifier, with the shared review rules in one place. |
| `~/.pi/agent/rules` | A link to [rules/](rules/): user-global rules. When the overlay has `pi/rules/*.md`, a folder instead, with one link per rule of both checkouts; a filename present in both stops the install, and your own files there stay. |
| `~/.pi/agent/skills/pi-skills` | A clone of [badlogic/pi-skills](https://github.com/badlogic/pi-skills) in `~/.local/share/weihung-agent-root/pi-skills`, pulled on each install. Its skills (`brave-search`, `browser-tools`, `gccli`, `gdcli`, `gmcli`, `transcribe`, `vscode`, `youtube-transcript`) need their own CLIs or keys as each `SKILL.md` describes. |
| `~/.agents/skills/statechart` | The `statechart` skill (TLA+ model checks with TLC, drawn as Mermaid statecharts; MIT, Lauren Tan's pstack in [cursor/plugins](https://github.com/cursor/plugins)). The installer fetches only `harness/pstack/claude-code/skills/statechart` at the revision in `STATECHART` (`pins.py`) and the TLC jar (tla2tools 1.7.4) with its pinned SHA-256, both under `~/.local/share/weihung-agent-root/statechart/`, and links a folder there that holds every upstream file in place except `scripts/statechart`: that one is a wrapper which sets `TLA2TOOLS` to the jar and `JAVA` to a Java 11 or later (`JAVA` in the environment, `JAVA_HOME`, `java` on `PATH`, or a Homebrew `openjdk`; it stops with a message when it finds none, e.g. `brew install openjdk`), then runs the upstream script. The upstream runner would otherwise install Java and the jar through `mise`, so a machine without `mise` works; it needs Node 22.18 or later, Bun, or Deno, as the skill says. The skill sets `disable-model-invocation: true`: pi leaves it out of the model's skill list, so it runs through `/skill:statechart`, or an agent reads `~/.agents/skills/statechart/SKILL.md` by path. Bump the pin by hand in `STATECHART`; install is idempotent, and uninstall removes the link and the folder. |

### Packages

Installs, including the daily automatic one, keep your changes to these packages. One you take out with `pi remove` stays out until you `pi install` it again, and what you switch off or narrow with `pi config` stays that way when its version moves. The first install after upgrading from a version without this record installs every package once more, so remove an unwanted one after it.

If you go back to an older version of this repository and an install there fails, the next install from a newer version can take the packages that run left out for ones you removed. It names them on the `Left out because you removed them` line; `pi install <package>` brings each one back.

Registry packages are pinned to exact versions in [scripts/pi_root/pins.py](scripts/pi_root/pins.py), so every machine installs the same release and `pi update` leaves them alone. `python3 scripts/pi-pins.py outdated` compares each pin with its registry (git pins with the remote HEAD; each Herdr plugin in `HERDR_PLUGINS` with its repository's newest release tag, which counts as newer only when the plugin's folder differs there), and `python3 scripts/pi-pins.py bump [name ...]` rewrites npm and Herdr plugin pins to the latest release in `pins.py`, this README, and the tests; git pins move only when named. Review the diff, run the tests, then re-run the installer and reload pi.

`python3 scripts/pi-pins.py auto` keeps every npm and Herdr plugin pin on the latest release, major versions included. It holds a new `pi-straw-boss`, without rejecting it, while `train status` shows a live train or cannot be read (checked before the run and again right before the install), because installing one restarts the sb server and a restart drops a live train's records; the other pins still move. It runs only on a clean `main`, measures which test files already fail, then bumps all due pins, runs the remaining tests and `scripts/install.sh`, and starts pi once to confirm every package still loads. A pass becomes one commit; a failure restores the previous pins and reinstalls them, retries each pin on its own, and records the rejected version in `~/.local/state/weihung-agent-root/pi-autoupdate.json` so it is not tried again until a newer one appears. Git pins stay manual.

`python3 scripts/pi-pins.py forks` compares Git pins with their branch heads and reports how far each fork is ahead of or behind upstream and the status of each PR it carries.
`check` runs `outdated` and then `forks`.
The `pi-straw-boss` manifest pins the subagent engine `@weihung1017/maestro` to an npm release.
The fork check still looks for a Git commit in that manifest, so `forks` and `check` stop at Maestro.

`python3 scripts/pi-pins.py schedule` runs `auto` daily at 06:00 through launchd (a Mac that is asleep then runs it on wake) and writes `~/.local/state/weihung-agent-root/pi-autoupdate.log`; `unschedule` removes it. The `PATH` recorded in the plist comes from the shell that ran `schedule`, so run it again after changing the Node version that provides `pi`.

| Package | Role |
|---|---|
| `pi-claude-bridge` | The `claude-bridge` provider: Claude models through the local Claude Code login. Pinned to the fork commit `wayne930242/pi-claude-bridge@3e8e8bae` on `weihung-integration`, merged with upstream through `f4358a30` (including 0.13.3); since 0.13.0 it forwards pi's whole system prompt ([#262](https://github.com/elidickinson/pi-claude-bridge/pull/262)): upstream's default (`systemPromptPreset`) puts Claude Code's preset first and appends pi's prompt, but the installer sets `provider.systemPromptPreset` to `false` in `~/.pi/agent/claude-bridge.json` on every profile, so pi's prompt is the whole system prompt; prompt capture is gone. It carries seven PRs, six still open upstream: 200K twins such as `claude-200k-opus-5-5` beside each 1M model ([#131](https://github.com/elidickinson/pi-claude-bridge/pull/131)), so a role can run Opus 5.5 at 200K while the main session runs 1M; `provider.reportApiCost`, which prices usage at API list prices ([#133](https://github.com/elidickinson/pi-claude-bridge/pull/133)); one-shot calls from extensions, such as `fetch_content`'s answer mode (a context without pi's system messages), served on an isolated Claude Code process ([#123](https://github.com/elidickinson/pi-claude-bridge/pull/123), closed upstream as superseded by #262, where such a call gets a fresh tool-less query; the fork drops it at its next rebase); parallel tool calls kept after a non-streaming fallback ([#225](https://github.com/elidickinson/pi-claude-bridge/pull/225)); and a turn failed, instead of hanging, when Claude Code waits on a tool call pi never received ([#226](https://github.com/elidickinson/pi-claude-bridge/pull/226)); images kept on the isolated one-shot path ([#300](https://github.com/elidickinson/pi-claude-bridge/pull/300)); and an extension's side call that shares the session id, while a query is parked, served standalone instead of discarding the parked query ([#301](https://github.com/elidickinson/pi-claude-bridge/pull/301)). Upstream now requires a visible reply for a resume cut point because Claude Code drops thinking-only replies when it loads a session. A fork-only fix (2026-12-01) recognises extension one-shots after pi 1.7 folds their `systemPrompt` into a system message. Two fork-only fixes (2026-11-29): the system prompt names the served form `mcp__custom-tools__<name>` and a bare-name call gets the served name on the next request with a pi warning; and a parked query whose tool names no longer match pi's is replaced by a fresh one at the turn boundary. Another (2026-12-31): a steer whose text starts with "/", such as an uploaded file's path, reaches Claude at the next tool result instead of after the turn. |
| `pi-mcp-adapter` | The `mcp` gateway for MCP servers. Servers come from `~/.config/mcp/mcp.json`, `~/.agents/mcp.json`, or pi's own config; host configs of other tools on the machine load as a lowest-precedence fallback because the installer sets `hostConfigDiscovery` to `on`. The installer registers no `research-hub`: a project that uses it registers it in its own `.mcp.json`, and an install removes the entry an earlier install wrote, or puts back the one it replaced. It registers `codebase-memory-mcp` from `~/.local/bin`, which `scripts/install.sh` downloads when missing (with `--skip-config`, so other agents' configs stay untouched), replacing any copy imported from another tool's config; the instructions route code search in large projects to it. It also turns off the per-server `mcp__<server>` proxy tools, so MCP servers are reached through `mcp` alone. These settings live in `~/.pi/agent/mcp-adapter.json`. pi-mcp-adapter 5.0.0 also reads pi's own `~/.pi/agent/mcp.json`, so servers added with `pi mcp add` work too; the installer leaves that file alone. It also adds `-builtin:mcp` to the settings `extensions`, because the adapter replaces pi's built-in MCP support, which would otherwise warn on every start. |
| `pi-intercom` | The `intercom` tool: messages and questions between pi sessions on the same machine. |
| `@juicesharp/rpiv-ask-user-question` | The `ask_user_question` tool: up to four structured questions with two to four described options each, for decisions that belong to the user. Its answer channel lets pi-straw-boss answer from the browser. |
| `pi-todo-ledger` | The `todo` tool and `/todos` (a fork of rpiv-todo, which it retires): a task list with dependencies above the editor, rebuilt from the session so it survives `/reload` and compaction, kept as a public ledger (points, anchor, evidence; `todo:changed` and `todo:guard`) that Straw Boss and anchorloop read without importing it. |
| `pi-open-tui` | The interface: logo header, Starship-style footer with Git, context, and tokens, and a rounded editor. `/open-tui` edits its settings in `~/.pi/agent/open-tui.json`; the installer keeps the runtime and cost footer segments off; extension statuses (such as pi-todo-monitor's running loops and monitors) stay on. |
| `@sherif-fanous/pi-catppuccin` | The `catppuccin-mocha` theme, using only official Catppuccin Mocha palette colors to match Herdr, Ghostty, and SketchyBar. A package filter loads only `themes/catppuccin-mocha.json`. Install removes the earlier `@victor-software-house/pi-curated-themes`, whose `catppuccin-mocha` used off-palette accents. |
| `pi-lens` | Retired: it ran diagnostics and language servers after every edit and cost too much CPU and memory. Install removes `npm:pi-lens` and the earlier `wayne930242/pi-lens` fork pin from settings, and gives `~/.pi-lens/config.json` back as it was before an earlier install managed it. |
| `pi-quotas` | Quota status in the footer and `/quotas` for every signed-in provider, plus per-provider commands such as `/anthropic:quotas` and `/codex:quotas`. Installed from the upstream npm release `@latentminds/pi-quotas`; it has no `claude-bridge` support. |
| `pi-jev-picks` | Auto-thinking: before each user prompt in a main session, TypeSafe Jev rates how open-ended the request is and sets the thinking level (low to xhigh); `ultrathink` asks for max. Claude sessions are rated once, at their first prompt, so the prompt cache holds. A subagent rates its `solutionSpace` once. Choosing a level by hand turns it off; `/auto-thinking on\|off` toggles it. Needs `TYPESAFE_API_KEY`. |
| `cc-safety-net` | Blocks destructive commands (`git reset --hard`, `git push --force`, `rm -rf` on dangerous targets) and reads of secrets such as SSH keys, `.env`, and `~/.aws`, in every project. `npx cc-safety-net explain "<command>"` shows why a command is blocked; `npx cc-safety-net gui` edits the policy. Run `npx cc-safety-net rule tool add MonitorCreate` once per machine so it also analyzes monitor commands. |
| `pi-codex-image-gen` | The `codex_generate_image` tool: generates and edits images with the existing `openai-codex` login, so no `OPENAI_API_KEY` is needed. |
| `pi-robot-hand` | The lazy kit. `robot_hand`: the agent hands the user a command, which lands in the prompt (shell commands as `! command`), the clipboard, or a new Herdr pane that closes and reports back when the command finishes; the agent never runs it; pressing `e` in its selector has a model the user picks check the command and its scripts against the agent's reason and the user's request, and Jev (TypeSafe) checks it on its own when configured (`jevCheck` in `robot-hand.json`); after a mismatch the user can decline with that as the reason. A `!command` typed while the agent is idle starts a turn on its output. `secret_drop`: the user types a secret into a masked dialog and applies it with a prefilled `!` command, so the value never enters the conversation, or replies instead (a question, or where the secret already is); files it writes are then guarded from agent reads. |
| `pi-team-work` | `team_work`: lists the most urgent free tickets (`next`), opens, lists, comments on, edits, starts, hands off, picks up and closes tracker tickets (GitHub, GitLab, Linear, Trello, local board) through `ttt` (>= 3.18.0; `next` needs 4.3.0, the everyday steps 4.4.0). Everyday steps in the workspace's own teams need no dialog. A handoff posts only after the user confirms the preview; pickup is read-only; a ticket a work order holds closes only from the order's writer. It registers no event handler, so todo replays and compaction never post. |
| `pi-herdr-doc-review` | Inside Herdr, the `show_doc` tool opens documents the agent wants reviewed in an editable nvim or vim pane beside it, one row per document; a Mini SDD spec written as `Status: proposed` opens its folder's phase files on its own. Agent edits reload live, and a document the user saves goes back to the agent as a compact diff, steered into a running turn or attached to the next message, so nothing waits for the user. |
| `pi-auto-tab-name` | Names the Herdr tab a pi session runs in after its session name. An unnamed session gets a title from a small model (Claude Haiku, GPT Luna, or Gemini Flash, preferring the session's provider; `~/.pi/agent/auto-tab-name.json` overrides it), written as the session name and regenerated from the summary after each compaction; until then, or when the call fails, the tab shows the first prompt cut to 16 characters. Only the tab's first pane names it. It only relabels a tab still showing Herdr's default number or a label it set itself, so tabs named by hand or by straw-boss stay as they are; subagent sessions and sessions outside Herdr do nothing. |
| `@pify/memory` | Long-term memory as plain markdown: `memory_write`, `memory_read`, `memory_search` (SQLite FTS5 through `node:sqlite`, so Node 24+), `memory_forget`, and `memory_restore`, plus `/memory`. Global facts live in `~/.pi/agent/memory/` (`MEMORY.md` and `daily/`), project conventions in `.pi/memory/MEMORY.md`, injected only after the user consents. Pinned to our fork `wayne930242/memory` (0.14.1 on `weihung-integration`): the daily logs are searchable but no longer loaded at session start, and a file over 6,000 characters ends with a list of the sections left out and their lines. Recent failures and corrections return at the start of later sessions; every write passes a secret scan. Background session notes stay off until `/memory observe on`. Durable cross-project rules still belong in `rules/` and `pi/AGENTS.md.in`. |
| `pi-todo-monitor` | The installer replaces `pi-loop-monitor` with this fork because both register the same tools. The fork reads each session's existing loop files in `~/.pi/loops/`. Use `/loop` for recurring, event, and idle wake-ups, `MonitorCreate` to wake the agent when a background command finishes, and `/monitors` to list loops and monitors. |
| `pi-evals` | `/evals extract`, `/evals report`, `/evals status`, `/evals mark`, `/evals alerts` and the `evals_query` tool: an observer and a back-fill extractor record how skills, tools and packages are used (names, counts, durations, outcomes, cost; never transcript text) into `~/.local/state/pi-evals/`, check anchorloop process adherence, and build a static report with each architecture change's before/after impact; a main session's start shows one line when a process check clearly dropped after a change |
| `pi-web-access` | `web_search` and `fetch_content` (pages, PDFs, GitHub, YouTube). Search tries Exa first (its MCP needs no key), then Brave, Tavily, and the other providers whose keys the environment holds (`EXA_API_KEY`, `BRAVE_API_KEY`, `TAVILY_API_KEY`); `provider` picks one per call. Optional settings live in `~/.pi/agent/web-search.json`. It replaced pi-antigravity's `google_search` and `read_url_content`. |
| `@narumitw/pi-goal` | `/goal <objective>` gives the session one objective and continues from Pi's idle boundary until the agent calls `goal_complete`, `goal_blocked`, or `goal_wait`; `/goal` opens a manager to pause, resume, edit, or clear it. Automatic turns stop after 25 responses or 3 no-progress runs unless `~/.pi/agent/pi-goal.json` changes the limits, and an optional token budget stops it sooner. Goal mode spends paid model turns unattended and edits the workspace. |
| `@narumitw/pi-accounts` | Keeps named OAuth accounts per provider (for example several ChatGPT Codex logins) and switches the active one on request; it never rotates accounts by itself. |
| `pi-code` | Claude Code's `.claude/rules` in every project: rules without `paths:` are inlined into the system prompt, and a rule with `paths:` globs is appended to the result of the first read, edit, or write that touches a matching file. A package filter loads only `extensions/claude-rules.ts`, because the package's other extensions duplicate the todo, MCP, subagent, and web packages above. Unscoped rules are delivered as context files, which `claude-bridge` forwards. `scripts/install.sh --no-claude-rules` leaves it out and removes an entry an earlier install added (pi only; Claude Code is untouched). The choice is saved in the marker (`claude_rules`), so a bare run keeps it; `--claude-rules` installs it again. |
| anchorloop | The workflow skills: the `anchorloop` core loop and the entry skills (`answering`, `investigating`, `inspecting`, `coding`, `writing`, `solid-loop`) that the instructions route work through. Installed as `npm:pi-anchorloop@3.27.2`, pinned like the other npm packages, so `pi-pins.py auto` bumps it; an earlier git install is removed on install. To test an unpushed change, set `PI_ANCHORLOOP_ROOT` to the checkout and rerun the installer; unset it to return. |
| `pi-straw-boss` | Straw Boss coordination in Herdr: a main session that needs to share resources or collaborate joins the net and becomes its tab's main agent; each workspace gets an on-demand `tower` tab that coordinates agents; `boss_status`, `call_tower`, and `boss_broadcast` (scope `all` also reaches sessions that did not join). Replaces the earlier `boss-say` skill from the straw-boss repository. Since 0.79.0 it also ships the role pack (its `roles/`: `scout`, `worker`, `reviewer`, `adversarial-reviewer`, `visual-tester`, `planner`, with their `tools:` lines); `/boss roles-check` checks it. Since 0.110.0 it hosts subagents, replacing pi-herdr-agents, which install retires (its npm release, the fork pin, and the fork checkout under `~/.pi/agent/git`): `subagent`, `subagent_cancel`, `subagent_resume`, and `subagents_list` on the Maestro engine (`@weihung1017/maestro` on npm, which carries the `complex-coding` task category, the `solutionSpace` routing guideline, the macOS process-identity and cancel-settle fixes, `panes.minSplitCols`, and the `pi-herdr-agents:exit-hold` event that `quota-resume.ts` and `monitor-hold.ts` use). Straw Boss launches children in Herdr or Orca, with routing from `~/.pi/agent/herdr-agents/config.json`. It has no persistent specialists, `subagent_interrupt`, or managed worktrees: a parallel writer gets a worktree the caller creates under `~/.herdr/worktrees/<repo>/<branch>` and passes as `cwd`. It stands down when pi-herdr-agents is loaded; `/boss doctor` names the host state. |

The installer pins `npm:pi-todo-ledger@0.28.1` and `npm:pi-todo-monitor@0.5.0`.
For a [same-pane handoff](specs/2026-12-17-compact-handoff/verification.md), Straw Boss must confirm the successor’s `todo-ledger:transfer` claim and receipt before it claims the monitors.
A monitor can finish during that claim, and the ledger must be ready to record the result.
Before sending a queued notice, a compatible monitor emits `todo-monitor:before-delivery` with `{ v: 1, sessionId, defer: false }`.
Straw Boss sets `defer` for the matching session until it can deliver any waiting user message first.

### This repository's pi package

[package.json](package.json) registers these extensions:

- [git-optional-locks.ts](../pi/extensions/git-optional-locks.ts) sets `GIT_OPTIONAL_LOCKS=0` for everything pi starts, so the `git status` that the footer runs after each tool call cannot take `index.lock` and fail a commit running at the same time.
  A value you set yourself is kept.
- [astra-compaction.ts](../pi/extensions/astra-compaction.ts) registers the [idle check](../pi/extensions/idle-compaction.ts) and shares one [background draft](#background-summaries) between idle and native compaction.
  It checks the active model’s [idle threshold](#automatic-compaction) when a session starts, a run settles, or the model changes.
  The idle check acts only when the session is idle, no messages are queued, and the token count exceeds the idle threshold.
  After a compaction it waits for the next turn before it compacts again.
  The same extension shows the [overflow notice](#overflow-notice).
- [last-reply.ts](pi/extensions/last-reply.ts): shows `last reply MM/DD HH:MM` (local time) in the footer when a run settles, so an idle session tells how long ago the agent last answered; a resumed session takes it from the last assistant message.
- [child-tools.ts](../pi/extensions/child-tools.ts) keeps goal controls available while a goal is active.
  With `tool_search`, a session can request `source_check` or `codex_list_image_artifacts` by name.
  `web_enable` also loads `source_check`; the `imagegen` skill and image generation load the artifact list.
  A subagent that ends by itself starts without tools for ticket work, documents, images, secrets, goals and memory writes.
  A role with its own `tools:` line keeps exactly those tools.
  Its list of skills leaves out the ones subagents do not read, such as deploying or mail, unless its task names one.
- [suite-guard.ts](../pi/extensions/suite-guard.ts) refuses the first command that runs a whole test suite (Vitest, Jest, pytest, Playwright, `dotnet test`, `bun test`, `go test ./...`, `cargo test`, or a package's `test` script) and says how to name the tests of the change.
  The same command sent again runs, for the one whole run of a release or a train. A suite that took less than a minute is not asked about again in that session.
  Scripts, `ssh` commands and a Vitest config of your own pass.
- [playwriter-relay.ts](../pi/extensions/playwriter-relay.ts) runs only when the marker selects the default profile and Playwriter.
  At session start it checks the relay on `127.0.0.1:19988`, starts it if needed and warns if the Chrome extension is disconnected.
- [quota-resume.ts](pi/extensions/quota-resume.ts): a session that hits a Claude quota limit stays open for resets up to eight days away and continues two minutes after the reset.
  The provider’s reset timestamp takes precedence; otherwise the extension reads the five-hour reset clock or the weekly reset date and time from the error message, using the weekly reset’s time zone when valid and local time otherwise.
  Without a parseable reset it retries every 30 minutes.
  The status line shows the wait, child sessions hold auto-exit, and Straw Boss receives a pause notice when the wait starts and a resume notice when it ends.
  `/quota-resume` wakes all waiting sessions immediately, for example after switching Claude accounts.

### Automatic compaction

The thresholds in [pi/compaction.json](../pi/compaction.json) are local policy. Two rules there set the defaults from a model’s context window:

- Idle: 60% of the window, at most 300,000 tokens (`idleDefault`). A window below 100,000 (`minWindow`) gets no idle compaction: there the system prompt and the messages pi keeps can reach 60% by themselves.
- Native: 90% of the window, at most 400,000 tokens (`nativeDefault`).

A row under `models` gives its `contextWindow`, which must match the window pi reports, plus only what differs from the rules: `idleTokens` (`null` turns idle compaction off), `nativeTokens` (a number, or `"codex"`), and `idleDraft`.
The installer applies the rules to the row’s `contextWindow`; the idle check applies the idle rule to the context window pi reports.
During a run, pi checks its native threshold before the next model request.
`"codex"` follows the [Codex rule][codex-compaction]: 90% of the full context window, or the row’s `autoCompactTokenLimit` if lower.

| Provider/model | Context window | Idle threshold | Native threshold |
|---|---:|---:|---:|
| `claude-bridge/claude-opus-5-6` | 1,000,000 | 300,000 | 400,000 |
| `claude-bridge/claude-opus-5-5` | 1,000,000 | 300,000 | 400,000 |
| `claude-bridge/claude-sonnet-5-6` | 1,000,000 | 300,000 | 400,000 |
| `claude-bridge/claude-sonnet-5-5` | 1,000,000 | 300,000 | 400,000 |
| `claude-bridge/claude-haiku-5-5` | 1,000,000 | 300,000 | 400,000 |
| `claude-bridge/claude-fable-5-2` | 1,000,000 | 300,000 | 400,000 |
| `openai-codex/gpt-6.3-astra` | 272,000 | Off | 244,800 |
| `openai/gpt-6.3-astra` | 272,000 | Off | 244,800 |
| `openai-codex/gpt-6.2-sol` | 500,000 | 300,000 | 450,000 |
| `openai/gpt-6.2-sol` | 272,000 | 163,200 | 244,800 |

Astra uses only pi’s native threshold for automatic compaction. This avoids starting a second summary when a child result arrives during idle compaction.
At a change of task, a main can [rotate in the same pane](../rules/session-rotation.md) instead of carrying the previous conversation into unrelated work.

The installer sets each listed model’s `reserveTokens` to the row’s context window minus the native threshold and leaves `keepRecentTokens` unchanged.
A model without a row follows the idle rule, using the context window pi reports when the check runs; without a valid window of at least 100,000 it is not compacted when idle.
Its native threshold cannot follow the window, because pi reads `reserveTokens` from settings only: it stays at the window minus your `reserveTokens`, or minus pi’s 16,384.
Add a row to apply the native rule to it.
After changing the policy, rerun the installer and reload pi.

| Window of a model without a row | Idle threshold | Native threshold with pi’s default reserve |
|---:|---:|---:|
| 200,000 | 120,000 | 183,616 |
| 272,000 | 163,200 | 255,616 |
| 500,000 | 300,000 | 483,616 |
| 1,000,000 | 300,000 | 983,616 |

[codex-compaction]: https://github.com/openai/codex/blob/main/codex-rs/protocol/src/openai_models.rs

#### Overflow notice

When two compactions in a row on one model are overflow recoveries, the session shows one warning: the model’s real context window may be smaller than the configured one.
It names the model and the configured window.
To correct it, set the model’s `contextWindow` in `~/.pi/agent/models.json`, under `providers.<provider>.modelOverrides` for a built-in or extension model, or in its `models` entry for a model you added.
For a model with a row above, correct the row too and rerun the installer, so that the reserve matches the new window.
Another successful compaction or a model change restarts the count.
The notice appears once per model in a session, only where the session has a UI, and adds nothing to the conversation.

#### Keeping the Claude prompt cache warm

An idle 1M `claude-bridge` session with at least 50,000 prompt tokens can refresh its cache every 50 minutes, up to four times between turns.
It needs an open task, a running monitor or an active loop, and skips the request during compaction or drafting, while a message is pending, or once the cache is an hour old.
A new prompt cancels the request.
An account change, an error, a quota limit or a cache read below half the prompt stops refreshes until the next turn.
The session records token counts and elapsed time in `claude-cache-warm` entries, without adding messages.
To disable refreshes, set `keepWarm` to `false` in [pi/compaction.json](../pi/compaction.json) and reload pi.

#### Background summaries

| Session | Start | Default summary models, in order | Requested output limit per call | Timeout per model |
|---|---:|---|---|---:|
| Astra | 200,000 | Latest available `claude-bridge` Haiku, then latest `openai-codex` Luna | 4,096 tokens | 90 seconds |
| Claude Opus and Sonnet 5.5 and 5.6, 1M | Above 300,000 when idle, at 360,000 during a run | `claude-bridge/claude-opus-5-6` only | Model maximum, no additional cap | 6 minutes |

The Claude models in the table summarize all messages before the cut in one request, even when the cut falls inside a turn.
Pi keeps the same recent messages and uses its standard summary or update prompt.
A background draft uses the session’s thinking level and asks for progress through the last message in the request.
Pi shortens tool results to 2,000 characters for the summarizer alone.
The draft instructions say to report a cut only when the tool reported one, and not to recommend another read just because pi shortened the copy.

While the draft is in progress, the session can answer new messages.
Pi applies a valid draft when the session is idle with no messages pending or when the running session crosses 400,000 tokens, whichever comes first.
If a draft started by the idle check fails or times out, a later turn at or above 360,000 tokens can still start one working draft.
Pi does not retry at each idle check or start a foreground summary below the native threshold.
Above 400,000 tokens, pi runs ordinary compaction if no usable draft is ready.
Ordinary Claude compaction, including `/compact` and overflow recovery, still uses one request but omits the extra draft instructions.
Pi honors any instructions you give with `/compact`.

Astra sessions request a short background rewrite with thinking off.
When pi splits the messages before the cut into history and part of a turn, Astra rewrites both together.
If only part of a turn needs summarizing, Astra keeps the previous summary and adds the new part.
At the native threshold, Astra writes the short summary itself if no usable draft is ready.
Pi keeps the original tail and all later messages when it applies a draft.
The user’s `/compact` and overflow recovery discard the draft and use pi’s own summaries.

The extension skips unavailable models and requests whose input and output budget exceed the model’s context window.
It tries the next configured model after an error, incomplete output or timeout.
The Claude bridge does not forward output caps, so the timeout still applies even when it cannot enforce Astra’s requested limit.

In `~/.pi/agent/astra-compaction.json`, `models` replaces the default list **for both session types**.
The session still determines the prompt, thinking level, output limit and timeout.
Use exact provider/model IDs in order and run `/reload` after editing.
A missing file selects the defaults; `{"enabled": false}`, `{"models": []}` or an invalid file disables background calls.
With drafts disabled, those Claude models run ordinary idle compaction above 300,000 tokens.

```json
{
  "enabled": true,
  "models": ["claude-bridge/claude-haiku-5-5", "openai-codex/gpt-6-luna"]
}
```

```text
Retired compaction packages (removed on install; uninstall restores prior user entries):
  git:github.com/wayne930242/pi-jev-compaction
  npm:pi-jev-compaction
  npm:@lienat/pi-jev-compaction
```

### Ported resources

- **Optional plugins** (only when an overlay declares them and their checkouts exist): installed as pi packages. Without a checkout the installer prints that it skipped the plugin, and a failing `pi install` for one only warns.
- **team-toon-tack**: the version `TEAM_TOON_TACK` in `scripts/pi_root/pins.py` pins (`scripts/pi-pins.py` bumps it like the other pins), installed under `~/.local/share/weihung-agent-root/team-toon-tack`, providing the `managing-linear-tasks` skill, `/ttt-*` prompt templates, and the `ttt` CLI in `~/.local/bin`.

### Settings

| File | Keys |
|---|---|
| `~/.pi/agent/settings.json` | `packages`, [`defaultProvider`, `defaultModel`, `enabledModels`](#models), `theme`, `editorPaddingX`, `collapseChangelog`, `terminal.showTerminalProgress`, `compaction.modelOverrides[provider/model].reserveTokens` |
| `~/.pi/agent/herdr-agents/config.json` | [`models`](#models), `panes.mode` (`split`), `panes.direction` (`right`) |
| `~/.pi/agent/mcp-adapter.json` | `settings.hostConfigDiscovery`, `settings.namespaceProxyTools`, `mcpServers.codebase-memory-mcp` |

Basic sets `terminal.images` to `kitty` even with `--no-herdr`.
Inline images need a terminal that supports the Kitty graphics protocol.
Other keys in these files stay as the user wrote them.

## Instructions and rules

The installer generates `~/.pi/agent/AGENTS.md` from the profile template, the selected browser instructions and any Orca or overlay additions.
Edit [pi/AGENTS.md.in](../pi/AGENTS.md.in) for the default profile and rerun the installer. It covers language, work routing through skills, dispatch in Herdr, code discovery through LSP, ast-grep, and codebase-memory, and verification. It names the pi-straw-boss roles but no model: models live in pi and `~/.pi/agent/herdr-agents/config.json`.

The files in [rules/](rules/) (deployment, dependencies, clean architecture, UI design, browser automation, presenting, Mac system dialogs, Mac trouble, session rotation, worker briefs, and Go, Python, shell, TypeScript, and Markdown conventions) are not loaded into every session. The instructions list each file with the work it covers, and pi reads the matching file from `~/.pi/agent/rules/` before that work. A new rule file needs its entry in that list; an overlay lists its own `pi/rules/` in its `pi/AGENTS.append.md`.

## Antigravity CLI

When `agy` is on PATH, the default profile also wires Antigravity CLI to this setup, through the customization files Antigravity documents ([customization discovery](https://antigravity.google/docs/customization-discovery)); nothing overrides its system prompt, and its login and tokens are never touched. `scripts/pi_root/agy_config.py` writes:

| File | Source |
|---|---|
| `~/.gemini/config/AGENTS.md` | the same instructions as `~/.pi/agent/AGENTS.md` (the template plus the overlay's `pi/AGENTS.append.md`), minus what only pi can do: paragraphs and list items naming pi tools (`todo`, `subagent`, `MonitorCreate`, `robot_hand`, `ask_user_question`, `show_doc`, the `mcp` gateway and others) or the subagent host, and the Memory section. A few sentences are reworded for agy instead (`REPLACEMENTS`); `tests/pi_agy.py` fails when one no longer matches the template, and when the generated file names a backticked command, path or tool outside its allow-list, so a new pi-only name cannot slip through. agy loads every global rules file, so `GEMINI.md` is never written beside it. |
| `~/.gemini/config/skills.json` | a discovery manifest naming `~/.agents/skills` and anchorloop's `skills/` folder by absolute path. The CLI-only folders `~/.gemini/skills` and `~/.gemini/antigravity-cli/skills` stay untouched. |
| `~/.gemini/config/mcp_config.json` | the servers of `~/.pi/agent/mcp-adapter.json` (`command`, `args`, `env`, `cwd`; `url` becomes `serverUrl`), merged beside the user's own servers. A server that takes a credential stays out and the install names it: one pi resolves at runtime (an env reference `${NAME}`, `$env:NAME` or `{env:NAME}`, a `!command` env value, `headers`, a bearer token or its store, a header command, `oauth` client settings) or a literal one (an env key that names a secret; an env value or argument with a word such as token, secret, password, API key, authorization or bearer, or a URL with user info or a query string; a server URL with a query string). pi-only keys (description, lifecycle, timeouts, tool filters) are dropped. |

The `maestro-agy` group in `~/.gemini/config/hooks.json` registers `Stop` and `SessionStart` for Maestro's agy sessions.
Both events run `dist/maestro/adapters/agy/stop-hook.js` from `@weihung1017/maestro` in pi's npm tree; the hook does nothing outside a Maestro session.
If the script is missing, install warns once and removes the group it installed or restores the group it replaced; a hand-edited group stays as it is.
If `hooks.json` is invalid JSON or its top level is not an object, install warns and leaves the file untouched, then continues with agy's rules, skills and MCP servers.
A conflicting `maestro-agy` group needs `--force` to replace it; other groups stay as they are.
Uninstall or a switch to unattended restores the group's pre-install value (or removes the group if it was new), unless the user has since edited it.

The two generated files are tracked by hash: a reinstall replaces them, a hand edit stops the install until `--force` backs it up, and uninstall gives back what they replaced. `mcp_config.json` is tracked server by server, as the overlay's servers in `mcp-adapter.json` are: a hand-edited server also stops the install, `--force` replaces it without a backup, and uninstall gives back the value each server had before the first install. A `mcp_config.json` uninstall cannot read is reported and left as it is; the rest of the uninstall goes on. Uninstall also removes the `~/.gemini` folders the install created, once they are empty. Projects reach agy through their own `AGENTS.md`/`GEMINI.md` and `.agents/{rules,skills}`, which agy reads up to the repository root; it does not read `.claude/skills`.

## Models

The installer writes the `models` object in `~/.pi/agent/herdr-agents/config.json`, which pi-straw-boss's subagent host reads (the path predates the host change), from [pi/herdr-agents-models.json](../pi/herdr-agents-models.json) by default, or from [pi/herdr-agents-models.unattended.json](../pi/herdr-agents-models.unattended.json) for the unattended profile.

A `task:` value in the subagent call's `model` field overrides the role's model for that call.
The default profile uses these routes:

| Work | Role and `model` | First choice | Fallback |
| --- | --- | --- | --- |
| General code, scripts, data and tests | `worker`, omit `model` | Astra 6.3 | None |
| Implementation from a spec or approved frames, UI fixes and their tests | `worker`, `task:coding` | Sonnet 5.6 | Astra 6.3 |
| Technical writing and directed edits, including READMEs, API docs and specs | `writer`, `task:docs` | Sonnet 5.6 | Sol 6.2 |
| Document audits | `scout`, `task:docs` | Sonnet 5.6 | Sol 6.2 |
| Prose, translation, polish and reader feedback | `writer` or `reader`, omit `model` | Sol 6.2 | None |
| Complex implementation, even with a spec | `worker`, `task:complex-coding` | Opus 5.6 | None |
| Original design and review | `planner`, `designer` or `reviewer`, omit `model` | Opus 5.6 | None |

The unattended profile uses Sol for `worker` and `task:coding`, and Haiku for `writer` and `reader`.
Its `task:docs` still selects Sonnet first and Sol second.

To set routing for one host, copy the profile's models file, edit the copy, and run `bash scripts/install.sh --models-file PATH`.
The file replaces the whole `models` object: `default` is a single model ID, `agents` maps each role name to one model ID or a nonempty array of model IDs in preference order, and `tasks` maps task categories to nonempty arrays of model IDs in preference order.
Use the role names and task categories from the shared file.
List each candidate only once per role or category.
Use exact `provider/model-id` strings, with one ID per string.

The installer writes a role's array as the ordered comma-separated list the subagent host reads, so `"scout": ["openai-codex/gpt-6.2-sol", "claude-bridge/claude-sonnet-5-6"]` becomes `"openai-codex/gpt-6.2-sol, claude-bridge/claude-sonnet-5-6"`.
The subagent host (`pi-straw-boss` with `@weihung1017/maestro`) limits these lists:

- It tries the next candidate only after a launch failure or a provider or agent error. A completed result, a rejected `accept` check, or a cancelled run keeps its model, and a persistent specialist does not advance after an error.
- A worktree launch of a role with a list fails ("Model fallbacks are not supported for worktree subagents"), so keep `worker` on one model or pass `model` for worktree launches.
- Every candidate must be a model the host is signed in to; an unknown or unauthenticated entry fails the launch before the first candidate runs. `tasks` lists skip such entries; role lists do not.
- A list cannot mix `agy/<model>` (Antigravity) candidates with Pi `provider/model-id` candidates.

The installer records the absolute path and re-reads the file on each install, including scheduled runs with no flags.
If the remembered file is missing or invalid, fix it, pass a new `--models-file PATH`, or run `bash scripts/install.sh --no-models-file` to return to the selected profile's shared models.
Uninstall restores the previous route settings without reading the override file.

If the home `models` has a hand edit that differs from both the last installed value and the selected source, the install stops.
Move the edit into the source file or rerun with `--force` to replace it.
To change a model on one machine, change its models file and install, in this order; a home file that already holds the same values is no conflict:

```sh
cp pi/herdr-agents-models.json ~/.pi/agent/models-of-this-machine.json   # once; edit the copy (unattended profile: herdr-agents-models.unattended.json)
bash scripts/install.sh --check --models-file ~/.pi/agent/models-of-this-machine.json
bash scripts/install.sh --models-file ~/.pi/agent/models-of-this-machine.json
```

Two places are read only while their step runs, so `--check` does not name a hand edit in them: Antigravity's own server list and hook groups, and the `/ttt-*` prompts.
After installing changed routes, reload pi.
Thinking levels are set per dispatch, not in configuration.

On both profiles the installer sets pi's own default model to `claude-bridge/claude-opus-5-6` (`defaultProvider`, `defaultModel` in `~/.pi/agent/settings.json`) when none is set, and moves it at an upgrade only from the default an earlier install set. A model you chose stays. If `enabledModels` is set, the installer appends the default model and every subagent model of the profile that the list lacks, so pi can start on them; it leaves the key absent otherwise, keeps your entries and their order, and uninstall removes only the models it added.
`defaultThinkingLevel` is managed by hand. When `enabledModels` is set, the installer adds the models it routes to and uninstall takes them out again; your own entries stay.
A nonempty `enabledModels` also scopes subagents: a routed model outside it is dropped from the catalog and refused at dispatch, so add a model there yourself when you route to one outside the models file.

There is no model strategy profile or tier role any more; the installer removes the tier roles and marker keys an earlier install left behind.

## Phone access with Moshi (optional)

[Moshi](https://getmoshi.app) reaches pi sessions from a phone: it shows agent notifications and approvals, and attaches to the machine's terminal sessions over SSH or Mosh. The installer does not manage it.

```bash
brew install rjyo/moshi/moshi-hook
moshi-hook pair --token <pairing-token>   # token from the Moshi app
moshi-hook install --target pi            # writes ~/.pi/agent/extensions/moshi-hooks.ts
brew services start moshi-hook            # keeps the hook daemon running
```

For terminal access from outside the local network, join the machine and the phone to the same [Tailscale](https://tailscale.com) tailnet and pair the host with its tailnet address:

```bash
moshi-hook host enable-ssh
moshi-hook host setup --host <tailscale-hostname-or-100.x-address>
```

## Tests

```bash
bash tests/install.sh
bash tests/uninstall.sh
for test in tests/*.py; do python3 "$test"; done
for test in tests/*.mjs; do node --experimental-strip-types --test "$test"; done
```

The installer tests run against temporary homes with `--skip-external`; `tests/pi_fresh_machine.py` and `tests/pi_port_install.py` exercise the external install path with stub `npm`, `pi`, and `herdr` commands.

## Unattended profile

`scripts/install.sh --profile unattended` is an install profile for a computer nobody sits at (it is not a model profile: no tiers; its role models come from `pi/herdr-agents-models.unattended.json`, the same roles and categories with Opus where the default routes to Fable, since the box's plan has no Fable quota). It leaves out the packages in `UNATTENDED_DROPS` (`pins.py`), the Playwriter and agent-desktop installs and the relay, the pi-skills resource, and the `agent-desktop`, `going-to-sleep`, `recording-with-obs`, and `statechart` skills (the box has no checked Java runtime yet), and writes `pi/AGENTS.unattended.md.in` as `AGENTS.md`. It keeps team-toon-tack (`ttt`, `managing-linear-tasks`, the `/ttt-*` prompts), which reaches Linear only in a project where a person ran `ttt init` with their own key. The profile is saved in the marker, so a bare run keeps it; `--profile default` installs everything again. The `rules/` link and anchorloop stay.

The profile also links `scripts/tower-mode.mjs` as `~/.local/bin/tower-mode` (MP-4705), and `pi/AGENTS.unattended.md.in` has the rule that runs it before each ticket claim and each new train. The command reads `GET https://hq.moldplan.app/api/agent-dev/box/mode` with the box token (`~/.config/moldplan/agent-dev-box-token`), keeps the last good read in `~/.local/state/agent-tower/tower-mode.json`, and prints one line, `mode=run|pause|unknown claim=yes|no read=<why> board="<text>"`; exit 0 means claim, 1 means claim nothing. Only a 200 with mode `run` or `pause` changes the mode; every other answer keeps the stored one, and `run` is the default only while the file does not exist. A file that exists but cannot be parsed claims nothing and is never overwritten by a read. A read that cannot be stored (a good 200 but a failed write) keeps the file when its mode already equals the answer; otherwise it empties the state file, or creates it empty, so the next run claims nothing too. One gap remains: with no state file and a state directory that cannot be written at all, a pause cannot be recorded, so a later failed read runs on the default; keep `~/.local/state/agent-tower/` writable by the agent user. Only `mode` decides; a `setAt` that is not an ISO-8601 time is stored and shown as unknown. Recovery from an unreadable file is a person's step: check hq's mode (the token answers `GET /api/agent-dev/box/mode` with 200), then delete the file or write `{"mode":"<hq's mode>","setAt":null,"readAt":"<now, ISO-8601>"}`; delete it only while hq is reachable, because with no file the box reads as never read and runs, which unpauses a paused box. The line's `read` is `error` when the command failed in a way nothing foresaw, and `board` is never empty (`mode run` after a good run read). `TOWER_MODE_URL` is honored only for `https://` or `http://127.0.0.1|localhost`; anything else uses the default URL. The time of the first failed read is kept beside the state file (`tower-mode.json.unread`), so the state file itself changes only after a good 200. Tests: `node --experimental-strip-types --test tests/tower-mode.mjs` and `python3.14 tests/pi_tower_mode.py`.
