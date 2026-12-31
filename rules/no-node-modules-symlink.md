---
description: "A checkout people work in gets its own node_modules, not a link to another one"
condition:
  - '^(?=[\s\S]*?(?:^|[\n;(`&|])\s*(?:sudo\s+)?(?:npm|pnpm|bun|yarn)\s+(?:ci|i|install|add)(?=\s|$|[;&|]))[\s\S]*?(?:^|[\n;(`]|(?<!\\)[|&]|\b(?:then|do|else)\s)\s*(?:(?:sudo|nohup|xargs|time|timeout\s+\S+)\s+)*ln\s+-\w*s\w*\s+[^\n;&|]*node_modules/?["'']?(?=\s|$|[;&|])'
  - '(?:^|[\n;(`&|])\s*(?:sudo\s+)?ln\s+-\w*s\w*\s+(?=[^\n;&|]*\bnode_modules/?["'']?(?=\s|$|[;&|]))\S+[ \t]+["'']?(?:~|\$HOME|\$\{HOME\}|/(?:Users|home)/[^/\s]+)/(?:\.herdr/worktrees|projects)/[^\s;&|]+[ \t]*(?=$|[\n;&|])'
  - '^(?![\s\S]*(?:/tmp/|\bmktemp\b|\$\{?(?:tmp|TMPDIR)\b))[\s\S]*?(?:^|[\n;(`&|])\s*(?:sudo\s+)?ln\s+-\w*s\w*\s+["'']?(?:~|\$HOME|\$\{HOME\}|/(?:Users|home)/[^/\s]+)/(?:\.herdr/worktrees|projects)/[^\s;&|]+/node_modules/?["'']?(?:[ \t]+(?:\./?|(?:\./)?node_modules/?))?[ \t]*(?=$|[\n;&|])'
scope: "tool:bash, tool:MonitorCreate"
interruptMode: never
repeatMode: after-gap
repeatGap: 5
blocks:
  - ln -s ../lead/node_modules node_modules && npm ci
  - pnpm i; ln -s ../lead/node_modules .
  - ln -s ./cache/node_modules "$HOME/.herdr/worktrees/demo/fix/node_modules"
  - ln -sfn ../lead/node_modules ~/projects/demo/
  - ln -sfn /opt/cache/node_modules /Users/dev/projects/demo/node_modules
  - cd wt && ln -sfn ~/projects/app/node_modules .
  - ln -s ../lead/node_modules .; bun install --frozen-lockfile
allows:
  - ln -s ../lead/shared shared
  - ln -s ../lead/node_modules node_modules
  - ln -s ~/projects/app/node_modules /tmp/sample/node_modules
  - ln -s /Users/dev/projects/app/node_modules "$tmp/node_modules"
  - ln -s ../lead/node_modules .; echo npm install
  - cd /tmp/sample && ln -s ~/projects/demo/node_modules node_modules
  - tmp=$(mktemp -d); cd "$tmp"; ln -s ~/.herdr/worktrees/demo/base/node_modules .
  - cp -cR ../lead/node_modules node_modules
---

This links `node_modules` to another folder. That serves a throwaway tree you only read or test once. In a checkout where anything installs, it does harm: `npm ci` follows the link and empties the shared folder, pnpm rewrites the other checkout's `.bin`, and workspace packages resolve to the other checkout, so tests run its code.

For such a checkout replace the link with an install of its own, or clone the folder on APFS in seconds: `cp -cR ../other/node_modules node_modules`.
