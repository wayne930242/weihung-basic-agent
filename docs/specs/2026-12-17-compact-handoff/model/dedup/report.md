# Transfer

TLC reached 1,140 states, more than the chart budget of 500, so the chart draws only the bug paths: 5 states and 4 arrows.

## NoReplay breaks
The shortest path has 4 steps:
0. pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=0 phase="active" issued=<<0, 0>> lease=0
1. Publish: pending={result} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={result} receipts={} attempt=0 phase="active" issued=<<0, 0>> lease=0
2. Consume: pending={} interrupted=FALSE owner=0 duplicate=(result :> 1) applied={result} custody=(ledger :> 0 @@ jobs :> 0) published={result} receipts={} attempt=0 phase="active" issued=<<0, 0>> lease=0
3. Redeliver: pending={result} interrupted=FALSE owner=0 duplicate=(result :> 1) applied={result} custody=(ledger :> 0 @@ jobs :> 0) published={result} receipts={} attempt=0 phase="active" issued=<<0, 0>> lease=0
4. Consume: pending={} interrupted=FALSE owner=0 duplicate=(result :> 2) applied={result} custody=(ledger :> 0 @@ jobs :> 0) published={result} receipts={} attempt=0 phase="active" issued=<<0, 0>> lease=0

## Rules that hold
NoDeadlock
