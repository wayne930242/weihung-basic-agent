# Transfer

TLC reached 1,840 states, more than the chart budget of 500, so the chart draws only the bug paths: 6 states and 5 arrows.

## ReceiptMatches breaks
The shortest path has 5 steps:
0. pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=0 phase="active" issued=<<0, 0>> lease=0
1. Prepare: pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=1 phase="offered" issued=<<0, 0>> lease=4
2. Withdraw: pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=1 phase="active" issued=<<0, 0>> lease=0
3. Prepare: pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=2 phase="offered" issued=<<0, 0>> lease=4
4. Replace: pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={} attempt=2 phase="binding" issued=<<0, 0>> lease=4
5. Next: pending={} interrupted=FALSE owner=0 duplicate=(result :> 0) applied={} custody=(ledger :> 0 @@ jobs :> 0) published={} receipts={<<ledger, 1>>} attempt=2 phase="binding" issued=<<0, 0>> lease=4

## Rules that hold
NoDeadlock
