# Transfer

TLC reached 940 states, more than the chart budget of 500, so the chart draws only the bug paths: 4 states and 3 arrows.

## NoLoss breaks
The shortest path has 3 steps:
0. pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=0 phase="active" issued=<<0, 0>> lease=0
1. Prepare: pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=1 phase="offered" issued=<<0, 0>> lease=4
2. Publish: pending={result} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={result} receipts={} attempt=1 phase="offered" issued=<<0, 0>> lease=4
3. Replace: pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={result} receipts={} attempt=1 phase="binding" issued=<<0, 0>> lease=4

## Rules that hold
NoDeadlock
