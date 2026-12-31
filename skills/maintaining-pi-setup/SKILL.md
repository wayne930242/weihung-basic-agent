---
name: maintaining-pi-setup
description: Use when pi was updated (pi 更新了), when the user asks to check the extension system, align pinned packages or forks with upstream (對齊上游), or maintain the agent system (agent system 維護), and before saying that pi lacks a feature (pi 有沒有這個功能).
---

# Maintaining the Pi Setup

Bring this setup's source repository (the checkout `scripts/install.sh` runs from, plus the overlay it was given, if any) back in line with the installed pi and with each package's upstream. Every finding ends as a fix in this run, a decision put to the user, or a named follow-up; a check that only reports "differs" is not done. Source edits follow `coding`.

Pi keeps its core small and leaves features to extensions. Before saying pi lacks one, search `pi.dev/packages`, `npm search "keywords:pi-package <topic>"`, and the extension points of the installed packages; that question needs none of the workflow below.

## Workflow

1. **Measure the gap.** Compare `pi --version` with the `@earendil-works/pi-coding-agent` devDependency in `package.json`; the devDependency marks the last version this repository was aligned to. Read the installed changelog between the two:
   `awk '/^## \[<aligned>\]/{exit} {print}' "$(npm root -g)/@earendil-works/pi-coding-agent/CHANGELOG.md"`, then its `Breaking Changes`, `Removed`, and `Changed` sections.
   - **Completion Criterion**: every breaking or extension-facing entry is listed with the API, event, or setting it touches.
2. **Find who is hit.** Search each touched API in `pi/extensions/` and in the installed packages under `~/.pi/agent/npm/node_modules/` and `~/.pi/agent/git/`, with `--exclude-dir=node_modules`. A clean `pi --mode rpc` load does not prove compatibility: a changed event shape fails only when the event fires.
   - Our extension: write a test that sends the new shape, see it fail, then fix it.
   - A fork we pin: fix it on the fork branch (step 5).
   - Any other package: check whether its latest release already handles it; otherwise name it as a follow-up.
   - **Completion Criterion**: every hit is fixed, scheduled through a newer pin, or reported with file and line.
3. **Retarget the types.** Set the devDependency to the installed version, run `npm install --no-package-lock` (the repository tracks no lockfile), then `npx tsc -p .` and the tests that cover the changed extensions.
   - **Completion Criterion**: `tsc` exits 0 against the new types.
4. **Bump the npm and Herdr plugin pins.** Run `python3 scripts/pi-pins.py check`, which prints `outdated` and then `forks` (step 5) in one pass, then `bump <name>` for each pin that differs; a Herdr plugin differs only when its folder changed after the pinned tag.
   - **Completion Criterion**: `outdated` reports only the pins deliberately held, each with its reason.
5. **Align the forks.** `FORKS` in `scripts/pi-pins.py` lists each fork's branch, upstream, and the upstream PRs it carries (the Packages section of `docs/reference.md` explains them). `python3 scripts/pi-pins.py forks` reports, for every fork, whether the pin matches the branch head, how far the branch is ahead of and behind upstream, and each carried PR's state (open, closed, merged but unreleased, or released in the newest tag), then names the action each finding needs and exits 1 when any does:
   - **Every carried PR released**: return to the npm release as the `pins.py` comment describes.
   - **A carried PR closed unmerged**: ask the user whether to drop it from the fork or keep carrying it; a kept one goes into `kept`, so the report stops flagging it.
   - **Behind upstream**: ask the user whether to merge or rebase; a rebase needs a force push, which requires their explicit confirmation.
   - Merge in a temporary `git worktree` from the local clone, because existing clones hold other work in progress. Resolve conflicts by carrying the fork's own changes to wherever upstream moved that content.
   - Run the fork's tests before and after the merge in the same directory and compare the failing test names. A worktree under `$TMPDIR` fails path assertions because `/var` resolves to `/private/var`, so only new failures count, and a new failure that passes when rerun on its own is a flake.
   - Push the fork branch normally, delete the temporary worktree and branch with `git branch -d`, then run `python3 scripts/pi-pins.py bump <fork name>` and update the fork notes in `pins.py` and `docs/reference.md`.
   - **Completion Criterion**: each fork shows `behind: 0`, or the user chose to hold it.
6. **Check the scheduled update.** Read the tail of `~/.local/state/weihung-agent-root/pi-autoupdate.log`. Repeated `Skipped:` lines mean `auto` has not run since the first of them; remove the cause, such as untracked machine-local state that belongs in `.gitignore`.
   - **Completion Criterion**: nothing in the repository blocks the next `auto` run.
7. **Install and verify.** Run `bash scripts/install.sh`, then load pi once:
   `echo '{"id":"s","type":"get_commands"}' | pi --mode rpc --no-session --offline --no-approve` from `~/.local/state/weihung-agent-root`. The load must exit 0 with a successful response. Then ask this computer's standing main for one reload pass (`cli.mjs reload --stale --except <own session>`); it reloads idle sessions only, so follow up on those it skipped. An acceptance counts only in a session that reloaded.
   When a package is retired, take it out of the settings first and delete its files only after every running session has reloaded. Two packages that register the same tool name keep pi from starting.
   - **Completion Criterion**: install and the load both pass.
8. **Retire stale lessons.** Search memory for every issue number and behavior that the changelog says is fixed (for example, `memory_search` for `5581`). Report each entry that the fix makes obsolete, then remove it with `memory_forget` once the user agrees.
   - **Completion Criterion**: each matching entry is removed, kept for a stated reason, or awaiting the user's decision.

Commit by concern (extension fix, pin bumps, fork pin, this skill) and follow this repository's `AGENTS.md`.
