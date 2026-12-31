---
description: "Agents remove their own temporary folder by its exact name"
condition: '(?:^|[\n;(`]|(?<!\\)[|&]|\b(?:then|do|else)\s)\s*(?:(?:sudo|nohup|xargs|time|timeout\s+\S+)\s+)*rm\s+(?:-\S+\s+)*(?:[^\n;&|]*\s)?[\"'']?(?:/private)?/tmp/[^\s/;&|]*\*'
scope: "tool:bash, tool:MonitorCreate"
repeatMode: after-gap
repeatGap: 1
blocks:
  - rm -f /tmp/rv-*
  - cd x; rm -rf /tmp/uat-*/shots
  - rm -f notes.txt /private/tmp/rv-*
allows:
  - rm -r /tmp/rv-k3J9/shots
  - rm /tmp/uat-login/*.png
  - rm -rf ./tmp/cache-*
  - rm backend/tmp/*
---

Do not remove names in `/tmp` by a glob: other sessions keep their files there, and a cleanup of this kind deleted them.

Make scratch with `D=$(mktemp -d)` and remove only that folder, by its exact path.
