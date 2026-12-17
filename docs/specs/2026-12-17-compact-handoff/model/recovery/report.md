# Transfer

TLC reached 456 states and 1669 steps. The chart draws 456 states and 1264 arrows.
The chart does not draw 405 steps that stay in one chart state.

## CanAdvance breaks
The shortest path has 3 steps:
0. phase="active" duplicate=(result :> 0) interrupted=FALSE custody=(ledger :> 0 @@ jobs :> 0) applied={} issued=<<0, 0>> pending={} lease=0 published={} receipts={} attempt=0 owner=0
1. Prepare: phase="offered" duplicate=(result :> 0) interrupted=FALSE custody=(ledger :> 0 @@ jobs :> 0) applied={} issued=<<0, 0>> pending={} lease=4 published={} receipts={} attempt=1 owner=0
2. Replace: phase="binding" duplicate=(result :> 0) interrupted=FALSE custody=(ledger :> 0 @@ jobs :> 0) applied={} issued=<<0, 0>> pending={} lease=4 published={} receipts={} attempt=1 owner=0
3. Interrupt: phase="recover" duplicate=(result :> 0) interrupted=TRUE custody=(ledger :> 0 @@ jobs :> 0) applied={} issued=<<0, 0>> pending={} lease=4 published={} receipts={} attempt=1 owner=0

## Rules that hold
NoDeadlock
