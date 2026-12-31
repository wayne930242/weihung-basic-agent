---
description: "Stopping a port's server targets the listener only"
condition:
  - '(?:^|[\n;(`]|(?<!\\)[|&]|\b(?:then|do|else)\s)\s*(?:(?:sudo|nohup|xargs|time|timeout\s+\S+)\s+)*lsof\b(?![^\n|;&]*LISTEN)[^\n|;&]*:[$\w{}]+[^\n;&]*\|\s*xargs\s+(?:-\S+\s+)*kill\b'
  - '\bkill\s+(?:-\S+\s+)*[\"'']?(?:\$\(|`)\s*lsof\b(?![^\n)]*LISTEN)[^\n)]*:'
scope: "tool:bash, tool:MonitorCreate"
repeatMode: after-gap
repeatGap: 1
blocks:
  - lsof -ti :3000 | xargs kill
  - kill -9 $(lsof -ti tcp:5173)
allows:
  - lsof -nP -iTCP:3000 -sTCP:LISTEN
  - kill $(lsof -tiTCP:3000 -sTCP:LISTEN)
---

`lsof -i :PORT` also lists the clients of that port. With containers running it lists the container engine's helper, and killing that stops every container.

List the listener with `lsof -nP -iTCP:<port> -sTCP:LISTEN`, check that its PID is one you started, then `kill <pid>`.
