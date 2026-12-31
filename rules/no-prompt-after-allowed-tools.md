---
description: "claude -p gets its prompt on stdin when a list flag precedes it"
condition: '\bclaude\s+(?:[^\n;&|]*\s)?--allowed-?[tT]ools\s+(?:\"[^\"\n]*\"|''[^''\n]*''|[^\s\"'']+)\s+[\"'']?\$\('
scope: "tool:bash, tool:MonitorCreate"
repeatMode: after-gap
repeatGap: 1
blocks:
  - claude -p --allowedTools "Read,Bash" "$(cat prompt.md)"
  - claude -p --allowed-tools Read $(cat p.md)
allows:
  - claude -p --allowedTools "Read,Bash" < prompt.md
  - claude -p "$(cat prompt.md)" --allowedTools Read
---

`--allowedTools` takes any number of values, so it swallows a prompt that follows it.

Give the prompt on stdin: `claude -p --allowedTools "Read,Bash" < prompt.md`.
