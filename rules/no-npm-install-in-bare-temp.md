---
description: "npm install in a new temporary folder needs its own package.json"
condition: 'mktemp\s+-d\b(?![\s\S]*(?:--prefix|npm\s+init|package\.json))[\s\S]*\bnpm\s+(?:i|install|add)\b'
scope: "tool:bash, tool:MonitorCreate"
repeatMode: after-gap
repeatGap: 1
blocks:
  - cd "$(mktemp -d)" && npm install sharp
  - D=$(mktemp -d); cd $D; npm i yaml
allows:
  - D=$(mktemp -d); npm install --prefix "$D" sharp
  - cd "$(mktemp -d)" && npm init -y && npm install sharp
---

In a folder without `package.json`, npm walks up and installs into the first parent that has `node_modules`. In a temporary folder that was `/tmp/node_modules`, which belonged to something else.

Run `npm init -y` in the new folder first, or pass `--prefix "$D"`.
