# Briefing workers

Add what applies to the task to its `agent-terse` brief.

- **Tests**: name the exact test files and write "Do not run the full suite (no bare `vitest run` or `pnpm test`); run only the named files."
  The coordinator alone decides on a full suite: once per integration tree or release, in CI where the project has it.
  When a worker's full suite was green and the review passed, check only the changed test files and the type check yourself; mandatory project gates still run.
- **Commands**: give a destructive sequence as separate numbered calls, because workers ignore "do not batch" in prose.
  Keep test, commit and push in separate shell calls.
  Write a load gate as a concrete loop with a maximum wait.
- **Cleanup**: the worker removes only paths it created, by exact name, never by glob.
  It records the PIDs of the processes it starts and kills only those, never by process name: one cleanup killed a parallel session's database client and lost its evidence.
- **Test data**: the worker generates it in its own worktree. The user's files in `~/Downloads`, `~/Desktop` and `~/Documents` are never a test corpus, not even read-only.
- **Databases**: a worker runs `SELECT` only; it hands over scripts that write, and the main runs them.
- **Load**: no synthetic load (`yes`, stress loops, large `--rerun-each`) on a machine others use.
- **Stop and kill experiments**: every fixture has a hard time limit, and after each run the worker looks for leftover processes by working folder. One round left ten orphaned test processes of 1.6 to 3.6 GB.
- **One large text**: number the steps, name the files to read for each, and ask for a commit after each. Look at `git status` in the worktree after 15 minutes; an empty one means the worker reads in circles.
- **Evidence**: each evidence file is reported with its MD5 and start time, which exposes an old file passed off as a new run.
- **Timers and polls**: set a performance budget: skip when mtime and size are unchanged, never read a whole file per tick, and bound the work per main and per child.
  The worker reports milliseconds per tick; the reviewer checks the cost.
