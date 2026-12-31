---
description: "A monitor ends with the exit status of the work, not of an echo or a filter"
condition:
  - '^(?![\s\S]*(?:\bset\s+-\w*e|\btail\s+-\w*[fF]))[\s\S]*;\s*echo\b[^\n;&|]*$'
  - '^(?![\s\S]*(?:pipefail|\btail\s+-\w*[fF]))[\s\S]*\|\s*(?:tail|head|tee|grep|sed)\b[^\n;&|]*$'
scope: "tool:MonitorCreate"
interruptMode: never
repeatMode: after-gap
repeatGap: 20
blocks:
  - npm run build; echo done
  - npm test 2>&1 | tail -20
allows:
  - set -o pipefail; npm test 2>&1 | tee test.log
  - npm run build && echo done
  - set -e; npm run build; echo OK
  - tail -f app.log | grep --line-buffered ready
---

This monitor reports the exit status of its last command, so a failed run shows as `completed exit 0`.

Start with `set -o pipefail;`, join a closing message with `&&`, and end a script that collects results with `exit "$fail"`. For the run that has started, read its log before you call it green.
