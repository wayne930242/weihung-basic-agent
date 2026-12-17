# Transfer

TLC reached 1,804 states, more than the chart budget of 500, so the chart draws only the bug paths: 4 states and 3 arrows.

## NoPartialControl breaks
The shortest path has 3 steps:
0. pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=0 phase="active" issued=<<0, 0>> lease=0
1. Prepare: pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=1 phase="offered" issued=<<0, 0>> lease=4
2. Replace: pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=1 phase="binding" issued=<<0, 0>> lease=4
3. Activate: pending={} interrupted=FALSE owner=1 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=1 phase="active" issued=<<0, 0>> lease=1

## Rules that hold
NoDeadlock
