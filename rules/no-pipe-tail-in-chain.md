---
description: "A failing check does not run on into a commit, push or release"
condition:
  - '^(?![\s\S]*pipefail)[\s\S]*\|\s*(tail|head)\b[^|;&\n]*&&(?:[\s\S]*(?:[\n;(]|&&))?\s*(?:git(?:\s+-C\s+\S+)*\s+(?:commit|push|tag)|(?:npm|bun)\s+publish)\b'
  - '^(?![\s\S]*\bgit\s+init\b)(?![^\n]*<<-?\s*["'']?(\w+)["'']?[^\n]*\n[\s\S]*\n\s*\1\s*$)[\s\S]*?(?:^|[\n;(`]|(?<!\\)[|&]|\b(?:then|do|else)\s)\s*(?:(?:sudo|nohup|xargs|time|timeout\s+\S+)\s+)*(?:env\s+(?:\w+=\S+\s+)*)?(?:npm|pnpm|yarn|bunx?|npx|uv|node|python3?(?:\.\d+)?|bash|make|cargo|go|dotnet|pytest|vitest|tsc)\b[^\n;]*?\b(?:tests?|vitest|pytest|tsc|build|check|lint|typecheck)\b[^\n;]*;\s*echo\b[^\n;&|]*\$\?[^\n;&|]*(?:;|&&|\n)(?:[\s\S]*?(?:[;\n]|(?<!\bgrep\s+-\w*q[^;\n&]*)&&))?\s*git(?:\s+-C\s+\S+)*\s+(?:push|commit)(?![-\w])'
scope: "tool:bash, tool:MonitorCreate"
repeatMode: after-gap
repeatGap: 1
lesson: Piping a test through `| tail -1` inside an && chain
blocks:
  - python3 tests/pi_packages.py 2>&1 | tail -1 && git commit -m "chore(pi): bump pins" && git push
  - uv run pytest -q 2>&1 | tail -4 && npm publish
  - npm test; echo $?; git push origin main
  - npm test; echo $?; git add file && git commit -m result
allows:
  - uv run pytest -q 2>&1 | tail -4 && uv run python hooks/validate_all.py .
  - set -o pipefail; uv run pytest -q 2>&1 | tail -4 && git commit -m done
  - uv run pytest -q 2>&1 | tail -4; git status --short
  - git log --oneline | head -5
  - npm test; echo $?
  - npm test; echo $?; git commit-tree HEAD^{tree}
  - "cat <<'NOTE'\nnpm test; echo $?; git push\nNOTE"
  - npm test; echo $?; grep -q PASS report && git commit -m verified
  - git commit -m "add tests"; echo $?; git push
  - git init -q; npm test; echo $?; git commit -m base
  - git status -sb | head -3 && git log --oneline -3
  - npm test | tail -3 && grep -n "git commit" notes.md
---

A pipeline exits with the status of its last command, so `test | tail -1 && git commit` commits even when the test failed; a commit and push once went out over a red suite this way.

Start the command with `set -o pipefail;` so the chain stops on the failure, or end the chain at the pipe and read the output before the next step.

`npm test; echo $?; git push` pushes in every case, because `;` ignores the failure. Join them with `&&`, or push in a call of its own after reading the result.
