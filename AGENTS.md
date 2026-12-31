# weihung-basic-agent

This repository is a pi user-root setup that installs standalone. `scripts/install.sh` links its skills, flow templates, and rules into the home directory, and `scripts/pi-target.py` generates `~/.pi/agent/AGENTS.md` and manages pi settings, packages, and ported resources. It supports only pi. A private overlay checkout can be layered over it with `--overlay PATH` (see Overlay); nothing in this repository names a particular overlay.

## Language

Write code, prompts, skills, rules, and agent instructions in English. Prompts, documents, and articles state the expected behavior directly, without defensive wording.

## Layout

- `scripts/pi_root/`: the logic behind `scripts/pi-target.py`, one module per managed part; pinned package versions live in `pins.py`.
- `pi/AGENTS.md.in`: the template for `~/.pi/agent/AGENTS.md`. It names pi-straw-boss's subagent roles but no model.
- `pi/herdr-agents-models.json`: the subagent `models` object (`default`, `agents` per role, `tasks` per category). The installer writes it into `~/.pi/agent/herdr-agents/config.json`, which pi-straw-boss's subagent host reads; the name predates the host change. `pi/herdr-agents-models.unattended.json` is the same object for the unattended install profile, with Opus where the default routes to Fable; a model change goes into both files unless it concerns Fable alone. pi's default model stays in `~/.pi/agent/settings.json`, outside this repository. There is no model strategy profile or tier role; do not reintroduce one (`tests/pi_configs.py` guards this).
- `pi/extensions/`: this repository's pi package, registered through `package.json`.
- `pi/agents/*.md`: subagent roles linked by filename into `~/.pi/agent/agents/`, beside the ones pi-straw-boss ships (`pretraining-worker`: all AI pretraining work, Astra only).
- `pi/flows/*.yaml`: flow templates linked by filename into `~/.pi/agent/flows/`.
- `skills/`: user skills linked into `~/.agents/skills/`. `skills/orchestrate` is our trimmed copy of the orchestrate skill that pi-herdr-roles carried.
- `rules/`: user-global rules linked to `~/.pi/agent/rules/`; with an overlay that has `pi/rules/`, that is a folder with one link per rule, so a new rule file needs an install. The template indexes every prose rule by the work it covers, so a new prose rule also needs an entry there. A rule whose frontmatter has a `condition` regex is a stream rule: pi-straw-boss enforces it on matching tool calls and output, so it stays out of the index. Each stream rule lists `blocks` (the recorded mistake) and `allows` (safe neighbors) in its frontmatter, plus `lesson`, a phrase from each memory entry it enforces. Conditions match a command only at a command position (line start, after `;`, `&&`, `|`, `(`, `sudo`, or `timeout N`), so searching for its text is not blocked. Run `node --test tests/rule-fixtures.mjs` after editing `rules/`; it checks the fixtures with the installed pi-straw-boss matcher. It tries each fixture in every place the scope names (assistant text, or the tool's own arguments) and expects a rule with `interruptMode: never` to remind and any other to stop; `STREAM_RULES_DIR=<folder>` proves another repository's rules.
  The Rule fixtures workflow runs the same check with the pinned release on each change to `rules/`.
  `node scripts/lesson-audit.mjs` lists the lessons each rule enforces through `lesson`, the prose lessons that merely mention it, and the rest.
- `docs/reference.md`: the long form of the README: what the installer writes and which packages it pins.

## Overlay

`scripts/install.sh --overlay PATH` (or `WEIHUNG_OVERLAY`) layers a second checkout over this one. The overlay may hold `skills/` (linked into `~/.agents/skills/` beside ours; a name present in both fails the install), `pi/flows/*.yaml` (linked beside the basic templates; a duplicate filename stops the install), `pi/agents/*.md` (subagent roles linked beside the basic ones; a duplicate filename stops the install), `pi/rules/*.md` (prose and stream rules linked beside the basic ones; a duplicate filename stops the install, and a prose rule needs its line in the overlay's `pi/AGENTS.append.md`), `pi/AGENTS.append.md` (appended to the generated `~/.pi/agent/AGENTS.md`), `pi/models.json` (its `providers` merged into `~/.pi/agent/models.json`; a provider edited by hand there stops the install unless `--force`), and `overlay.json` (optional plugins: pi packages in checkouts that may be absent). The overlay's `pi/mcp.json` adds `mcpServers` to the MCP adapter; `overlay.json` can also list exact `name==version` pins in `uvTools`. The install records the overlay in the marker (`overlay`, `overlay_plugins`), so a bare install or uninstall, including the `pi-pins.py auto` schedule, keeps it; `--no-overlay` drops it. The overlay checkout is not a pi package, so an install sheds it from `settings.json` if an earlier layout registered it. The on-disk names (`~/.pi/agent/.weihung-agent-root.json`, `~/.local/state/weihung-agent-root/`) predate the split and stay, so an existing install upgrades in place.

## Working here

- Source changes go through `coding`.
- Keep the user-root layer thin: manage only behavior that is stable across projects and worth versioning. Machine credentials, login state, and project-specific workflows stay outside this repository.
- A skill names the role and the task, never a model. The model comes from the routing in `pi/herdr-agents-models.json`.
- Write prompts just in time: a rule needed only at one moment goes in a tool description, a tool result, a wake message, or code; standing prompts hold only what every turn needs.
- Installers never overwrite user files silently. A step that can lose a hand edit lists it in a `*_conflicts` function that writes nothing, and `steps.CONFLICTS` names it, so one run (or `--check`) tells them all before anything changes. A conflict fails unless `--force` is passed, which moves the old target to `~/.local/state/weihung-agent-root/backups/`, and uninstall restores what install replaced.
- Before committing, run the quick tests that assert the files you changed (`python3.14 tests/<name>.py`: the tests need Python 3.10 or newer, and `python3` may be macOS's 3.9; `node --experimental-strip-types --test tests/<name>.mjs`). Run the end-to-end installer tests (`bash tests/install.sh`, `bash tests/uninstall.sh`, `tests/pi_fresh_machine.py`) only when the install or uninstall flow, the state file, or what gets written to the real home changes in substance; they take minutes, and a small change does not need them.
- After changing `pi/AGENTS.md.in` or `pi/herdr-agents-models.json`, run `bash scripts/install.sh` and reload pi. Change role models in `pi/herdr-agents-models.json`, not in the home config: an install stops when the home `models` was edited since the last install.

## Commits

- Use Conventional Commits: `type(scope): subject`, with types such as `feat`, `fix`, `refactor`, `chore`, `docs`, and `test`, and a scope such as `pi`, `install`, or `rules`. The subject may be English or Traditional Chinese.
- Commit messages contain no AI tool attribution: no `Co-Authored-By`, `Claude-Session`, or similar trailers, and no mention of AI tools.
- Stage files by name; never `git add .` or `git add -A`.
