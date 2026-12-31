---
description: "Agents do not publish a package from the shell"
condition: '(?:^|[\n;(`]|(?<!\\)[|&]|\b(?:then|do|else)\s)\s*(?:(?:sudo|nohup|xargs|time|timeout\s+\S+)\s+)*(?:npm|pnpm|bun|yarn)\s+publish\b(?![^\n;&|]*--dry-run)'
scope: "tool:bash, tool:MonitorCreate"
repeatMode: after-gap
repeatGap: 1
blocks:
  - npm publish --access public
  - cd ~/projects/x && npm test && npm publish
allows:
  - npm publish --dry-run
  - grep -rn "npm publish" docs
---

Do not run `npm publish` yourself. A public version cannot be taken back, and each public release needs the user's yes for that version.

Follow `publishing-pi-extensions`: with that yes, a pushed version tag lets the Publish workflow release it. A new package's first publish goes to the user through `robot_hand`.
