# weihung-basic-agent

A user-root setup for [pi](https://www.npmjs.com/package/@earendil-works/pi-coding-agent) that installs standalone.
One command links its skills and rules into your home directory, installs pi and a pinned set of pi packages, generates `~/.pi/agent/AGENTS.md`, and sets model routing for the subagents [pi-straw-boss](https://www.npmjs.com/package/pi-straw-boss) hosts.

## Install

Prerequisites: Node.js with npm, Python 3.10 or newer (the installers find `python3.14` down to `python3.10` when `python3` is older, as macOS's own is; `WEIHUNG_PYTHON` names one), Git, and Claude Code logged in (Claude models reach pi through `pi-claude-bridge`, which uses its login).
The default install also needs [Herdr](https://herdr.dev) on `PATH`.
For pi alone, add `--no-herdr` to the last command below, or use `--no-herdr --with-orca` for pi with Orca.

```bash
git clone https://github.com/wayne930242/weihung-basic-agent ~/projects/weihung-basic-agent
cd ~/projects/weihung-basic-agent
bash scripts/install.sh
```

For the default setup, start `pi` in a Herdr pane.
With `--no-herdr --with-orca`, start `pi` in an Orca terminal.
A plain terminal runs pi on its own, but Straw Boss cannot launch subagents there.
Run `/login` for the providers you use.

- Browser work defaults to [ego lite](docs/reference.md#browser), including on upgrades.
  Install the app separately and finish onboarding so pi can find its `ego-browser` skill.
  `--browser playwriter` selects the previous setup; `--browser ego-lite` switches back.
  Both install profiles remember the choice.
  If active sessions still need the Playwriter CLI, switch with `--browser ego-lite --keep-playwriter-cli`.
  Reinstalls and automatic updates leave the CLI alone until `--release-playwriter-cli` or `--browser playwriter`.
- `--skip-external` writes configuration only: no npm, pi package, Herdr, or network installs.
- `--home PATH` installs into another home directory, for a throwaway smoke test.
- `--no-herdr` skips Herdr setup and leaves existing integrations and plugins in place.
  Basic remembers this choice across reinstalls and automatic updates until `--with-herdr` restores the default.
- `--with-orca` lets pi discover Orca’s installed skills, adds browser guidance and installs [SB Net](docs/reference.md#sb-net-for-orca) in a running local Orca.
  The next install without the flag hides those skills and removes the guidance, leaving SB Net in place.
  If Orca requests approval, review the permissions before running the printed command to finish the Orca step.
- `--models-file PATH` sets this host's [model routing](docs/reference.md#models) and remembers the file for later installs; `--no-models-file` returns to the profile's shared routing.
- `--check` names the hand edits an install would stop at, changes nothing, and fails when there is one.
- `--force` backs up conflicting targets to `~/.local/state/weihung-agent-root/backups/<timestamp>/` before replacing them; without it an install that meets a conflict names every hand edit in the way at once and changes nothing.
- `bash scripts/uninstall.sh` removes what Basic added, including Herdr components from earlier installs, and restores what it backed up.
  Orca keeps SB Net and its approvals.

The installer never overwrites a file you own silently. You can run it more than once.

## Update

For the update that moves TTSR to Straw Boss, install the `pi-straw-boss` release pinned in the incoming `scripts/pi_root/pins.py` **before** pulling Basic.
Pi reads Basic directly from this checkout, so `git pull` removes its stream rules extension immediately.
While both copies are installed, Straw Boss leaves Basic in charge.

Run `git pull` here, rerun `bash scripts/install.sh`, then use `/reload` in pi and check `/ttsr`.
The installer does not pull this repository.

## What you get

- **Skills** in `skills/`: `orchestrate`, `agent-desktop`, `maintaining-pi-setup`, `publishing-pi-extensions`, `recording-with-obs`, `going-to-sleep`, `briefing-gpt-agents`; plus the pinned [`statechart`](https://github.com/cursor/plugins/tree/main/harness/pstack/claude-code/skills/statechart) skill (TLA+ model checking with TLC; needs Java 11 or later), fetched at a fixed revision.
- **Rules** in `rules/`: conventions for Git, deployment, dependencies, architecture, UI, Go, Python, shell, TypeScript, and Markdown, plus stream rules that pi-straw-boss uses to block known command mistakes.
  Type `/ttsr` in pi to see the active rules.
- **Model routing** for the subagent roles pi-straw-boss ships and hosts in `pi/herdr-agents-models.json` (and `pi/herdr-agents-models.unattended.json` for the unattended profile).
- **Extensions** in `pi/extensions/`: auto thinking level, [automatic compaction](docs/reference.md#automatic-compaction), quota resume, batch guard, monitor hold, and the optional Playwriter relay.
  On supported 1M Claude models, pi starts a background summary above 300,000 tokens when idle or at 360,000 during a run.
  The session can answer new messages while the draft is in progress.
- **Instructions**: `pi/AGENTS.md.in` becomes `~/.pi/agent/AGENTS.md`.

## Layering your own material

`bash scripts/install.sh --overlay PATH` layers a second checkout over this one: its `skills/` link beside ours, its `pi/AGENTS.append.md` is appended to the generated `AGENTS.md`, its `pi/trust.json` (`{"trusted": ["~/dir", ...]}`) marks directories trusted in `~/.pi/agent/trust.json`, its `claude/settings.json` merges into Claude Code's `~/.claude/settings.json` (top-level keys, and each entry of an object such as `env`), and its `overlay.json` can declare optional plugins. Its `pi/mcp.json` adds `mcpServers` to the MCP adapter, and `overlay.json` can list exact Python CLI pins in `uvTools` (for example, `["ruff==0.10.0"]`). That keeps personal or company material in a private repository while this one stays public.

### Make your own overlay

1. Create a private repository, for example `~/projects/my-agent-root`, laid out like this (every part is optional):

   ```text
   my-agent-root/
   ├── skills/
   │   └── my-skill/SKILL.md      # linked into ~/.agents/skills/my-skill
   ├── pi/AGENTS.append.md        # appended to ~/.pi/agent/AGENTS.md
   ├── pi/rules/my-rule.md       # linked into ~/.pi/agent/rules/ beside the basic rules
   └── overlay.json               # optional pi package plugins
   ```

2. Put personal instructions in `pi/AGENTS.append.md` as ordinary Markdown sections:

   ```markdown
   ## Language

   Communicate with the user in Traditional Chinese.
   ```

3. Declare plugins, if any, in `overlay.json`. `path` is relative to the overlay, and the environment variable named in `variable` overrides it. A plugin whose checkout is missing is skipped with a message.

   ```json
   {"plugins": {"my_plugin": {"name": "my-plugin", "variable": "PI_MY_PLUGIN_ROOT", "path": "../my-plugin"}}}
   ```

4. Install with the overlay once:

   ```bash
   bash ~/projects/weihung-basic-agent/scripts/install.sh --overlay ~/projects/my-agent-root
   ```

   The install records the overlay, so later runs without `--overlay`, including the daily auto-update, keep it. `--no-overlay` drops it, and `uninstall.sh` removes its links and plugins too.

5. Optionally give the overlay its own `scripts/install.sh` that calls this repository's installer with `--overlay "$OVERLAY_ROOT" "$@"`, so one command installs both.

### What an overlay cannot change

An overlay adds; it does not replace.
A skill, rule, flow or role name that exists in both repositories stops the install.
The basic rules (`rules/`), extensions (`pi/extensions/`), and the base text of `pi/AGENTS.md.in` come only from this repository.
To change those, fork it and point your overlay's installer at the fork.
Model routing comes from the install profile unless you pass `--models-file PATH`.

## Tests

`tests/pi_browser.py` and `tests/pi_orca.py` need `pi` on `PATH` to check skill discovery offline in a temporary home directory.

```bash
bash tests/install.sh
bash tests/uninstall.sh
for test in tests/pi_*.py; do python3.14 "$test"; done   # tests/pi_fresh_machine.py is slow
for test in tests/*.mjs; do node --experimental-strip-types --test "$test"; done
```

See [docs/reference.md](docs/reference.md) for the full list of packages, settings, and links, and [AGENTS.md](AGENTS.md) for how the repository is organised.

## License

MIT
