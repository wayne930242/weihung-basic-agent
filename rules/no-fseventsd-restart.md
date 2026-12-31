---
description: "fseventsd is not killed to free memory"
condition: 'killall\s+(?:-\S+\s+)*fseventsd'
scope: "tool:robot_hand"
repeatMode: after-gap
repeatGap: 1
blocks:
  - sudo killall fseventsd
  - sudo killall -9 fseventsd
allows:
  - sudo killall -HUP mDNSResponder
  - tailscale down
---

Do not have the user restart `fseventsd` to free memory. About 70 seconds after one such restart the VPN client aborted, `configd` was restarted, and the Mac lost its routes to every private host.

Free memory by ending your own servers, browsers and test runs. If the routes are gone already: `tailscale down && sleep 3 && tailscale up`.
