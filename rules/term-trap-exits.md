---
description: "A TERM trap that stops a child also exits"
condition: '\btrap\s+([''\"])(?!(?:(?!\1)[\s\S])*\bexit\b)(?:(?!\1)[\s\S])*\bkill\b(?:(?!\1)[\s\S])*\1\s+[^\n;]*\b(?:SIG)?(?:TERM|INT)\b'
scope: "tool:bash, tool:MonitorCreate, tool:write, tool:edit"
interruptMode: never
repeatMode: after-gap
repeatGap: 5
blocks:
  - trap 'kill $cpid' TERM
  - trap "kill $pid 2>/dev/null" INT TERM
allows:
  - trap 'kill $cpid; exit 143' TERM
  - trap 'rm -r "$D"' EXIT
---

A trap for TERM or INT that only kills the child lets the script go on, so it outlives `MonitorStop`. End the trap with `exit 143`: `trap 'kill "$cpid"; exit 143' TERM`.
