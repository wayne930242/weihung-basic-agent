---
description: "A checkout people work in gets its own node_modules, not a link to another one"
condition: '(?:^|[\n;(`]|(?<!\\)[|&]|\b(?:then|do|else)\s)\s*(?:(?:sudo|nohup|xargs|time|timeout\s+\S+)\s+)*ln\s+-\w*s\w*\s+[^\n;&|]*node_modules/?[\"'']?(?=\s|$|[;&|])'
scope: "tool:bash, tool:MonitorCreate"
interruptMode: never
repeatMode: after-gap
repeatGap: 5
blocks:
  - ln -s ../lead/node_modules node_modules
  - cd wt && ln -sfn ~/projects/app/node_modules .
allows:
  - ln -s ../lead/shared shared
  - cp -cR ../lead/node_modules node_modules
---

This links `node_modules` to another folder. That serves a throwaway tree you only read or test once. In a checkout where anything installs, it does harm: `npm ci` follows the link and empties the shared folder, pnpm rewrites the other checkout's `.bin`, and workspace packages resolve to the other checkout, so tests run its code.

For such a checkout replace the link with an install of its own, or clone the folder on APFS in seconds: `cp -cR ../other/node_modules node_modules`.
