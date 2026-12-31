# Shell

- Always start with `#!/usr/bin/env bash` and `set -euo pipefail`.
- Quote all variables: `"$var"`, not `$var`.
- Use `[[ ]]` over `[ ]`. Use `$(command)` over backticks.
- No inline credentials or absolute paths to home directories.

## Scripts that run for a while

- Check each computed value before use: `[[ -n "$sha" ]] || exit 1`. A loop that waits for a condition ends non-zero when the condition never comes.
- A script that collects results from several checks ends with `exit "$fail"`, not with a printed result.
- Bash reads a script while it runs it. Start each run from its own copy and edit only the original.
- A script that holds a lock writes its own log (`exec >>"$log" 2>&1`) and gives the lock back in a trap for HUP, PIPE and TERM, because its parent can die before it.
- Scratch comes from `D=$(mktemp -d)`; `rm -r "$D"` stands in the same `&&` chain. A fixed name in `/tmp` may already belong to someone else.
- On macOS `sort | uniq -c` merges different Chinese strings: run it with `LC_ALL=C`, or count in Python.
- `~/.pi/agent/sessions` holds thousands of files, some of hundreds of MB. Choose files by mtime, read line by line, and run under `nice`.
