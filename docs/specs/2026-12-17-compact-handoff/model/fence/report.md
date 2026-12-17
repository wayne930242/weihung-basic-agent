# Transfer

TLC reached 3,034 states, more than the chart budget of 500, so the chart draws only the bug paths: 2 states and 1 arrows.

## OneController breaks
The shortest path has 1 step:
0. pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=0 phase="active" issued=<<0, 0>> lease=0
1. Command: pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=0 phase="active" issued=<<5, 0>> lease=0

## Rules that hold
NoDeadlock
