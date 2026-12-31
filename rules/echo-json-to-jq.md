---
description: "JSON in a variable goes to jq through printf"
condition: '\becho\s+(?:-[neE]+\s+)*\"?\$\{?\w+\}?\"?\s*\|\s*jq\b'
scope: "tool:MonitorCreate"
interruptMode: never
repeatMode: after-gap
repeatGap: 5
blocks:
  - echo "$J" | jq .id
  - R=$(curl -s x); echo $R | jq -r '.[0].status'
allows:
  - printf '%s' "$J" | jq .id
  - echo "$NAME" | tr a-z A-Z
---

The shell of a monitor can expand `\n` and other escapes in `echo`, which breaks JSON before `jq` reads it. Use `printf '%s' "$J" | jq …`, or write the answer to a file.
