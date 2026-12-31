---
description: "glab merges only after its pipeline was seen"
condition: '^(?![\s\S]*pipelines)[\s\S]*?(?:^|[\n;(`]|(?<!\\)[|&]|\b(?:then|do|else)\s)\s*(?:(?:sudo|nohup|xargs|time|timeout\s+\S+)\s+)*glab\s+mr\s+(?:merge|accept)\b(?![^\n;&|]*(?:--auto-merge=false|--help|\s-h\b))'
scope: "tool:bash, tool:MonitorCreate"
repeatMode: after-gap
repeatGap: 1
blocks:
  - glab mr merge 1114 --auto-merge --yes
  - glab mr merge 1114 --yes
  - glab mr create --fill && glab mr merge --auto-merge
allows:
  - glab api projects/:id/merge_requests/1114/pipelines | jq -e '.[0].status=="running"' && glab mr merge 1114 --yes
  - glab mr merge 1114 --auto-merge=false --yes
  - glab mr merge --help
---

`glab mr merge` sets auto-merge by default, and auto-merge merges at once while no pipeline is listed or it is still pending, so the change lands untested.

Check in the same command that one is running:
`glab api projects/:id/merge_requests/<n>/pipelines | jq -e '.[0].status=="running"' && glab mr merge <n> --yes`.
When it is not running yet, wait a minute and run it again. After you saw it green, merge with `--auto-merge=false`.
