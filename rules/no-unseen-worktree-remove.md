---
description: "Ignored files are looked at before a worktree goes"
condition: '^(?![\s\S]*--ignored)[\s\S]*?(?:^|[\n;(`]|(?<!\\)[|&]|\b(?:then|do|else)\s)\s*(?:(?:sudo|nohup|xargs|time|timeout\s+\S+)\s+)*git(?:\s+-C\s+\S+)*\s+worktree\s+remove\b'
scope: "tool:bash, tool:MonitorCreate"
interruptMode: never
repeatMode: after-gap
repeatGap: 5
blocks:
  - git worktree remove ../wt
  - git -C ~/projects/x worktree remove --force ~/wt/a
allows:
  - git -C ../wt status --porcelain --ignored && git worktree remove ../wt
  - git worktree list
---

`git worktree remove` deletes ignored files with the checkout, and a plain `git status` does not show them. A paid voice cache and a folder of 95 working files were lost this way.

Before each removal look with `git -C <path> status --porcelain --ignored`, and move what is worth keeping: caches that cost money, notes, evidence. If nobody had looked before this one, say so in your report.
