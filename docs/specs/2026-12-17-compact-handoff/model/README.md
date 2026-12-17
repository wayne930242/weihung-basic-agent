# A bounded check of the handoff protocol

`Transfer.tla` models a single pane and an addressed successor per attempt.
The original main, retired mains, a replacement and an unrelated caller can try commands.
The lease check decides whether to issue the command; the invariant compares the actor of each issued command with the expected controller at issue time.
A retry enters the inbox again and the recipient checks its original event identity before applying it.
A receipt names its part and its attempt, including when the previous attempt was withdrawn.

| Config | Result | Scope or shortest counterexample |
|---|---|---|
| [small](small/report.md) | 19 states, pass | [One transfer and one result](small/chart.mmd), no failure. Two self-steps are hidden. |
| [family](family/report.md) | 7,520 states, pass | Up to two attempts; separate child, ledger and job receipts; result and wake. |
| [events](events/report.md) | 12,160 states, pass | Up to two attempts; two participants; result, question and wake. |
| [all](all/report.md) | Expected violation | Activate immediately after replacement, before claiming any work. |
| [withdraw](withdraw/report.md) | Expected violation | Withdraw after the successor claims a part. |
| [identity](identity/report.md) | Expected violation | A receipt from withdrawn attempt 1 enters attempt 2. |
| [inbox](inbox/report.md) | Expected violation | Drop a pending result on replacement. |
| [dedup](dedup/report.md) | Expected violation | Apply the same event again on redelivery. |
| [fence](fence/report.md) | Expected violation | An unrelated caller issues a command. |
| [recovery](recovery/report.md) | Expected violation | Interruption leaves a transfer with no recovery step. |

The two families admit at most one interruption during binding, and a withdrawal consumes one attempt.
The check assumes durable publication, atomic claims and atomic application of an effect with its record.
It abstracts authorization checks, individual task fields and the work behind an event.
It does not establish process survival, crash-safe storage, external side effects, fair scheduling or a deadline for recovery.
`CanAdvance` asks whether a transfer step is available outside the active phase, not whether an actor eventually takes it.
Each negative case removes one safeguard in the proposed protocol; it is not a claim about a defect in installed code.

## Reproduce

From this directory, with `statechart` on `PATH`, run in a fresh scratch directory:

```bash
set -eu
scratch=$(mktemp -d)
cp Transfer.tla cases.mjs view.mjs "$scratch/"
cd "$scratch"
node cases.mjs
statechart Transfer.tla --config small.cfg --view view.mjs --out small
for c in family events; do statechart Transfer.tla --config "$c.cfg" --out "$c"; done
for c in withdraw identity all inbox dedup fence recovery; do
  result=0
  statechart Transfer.tla --config "$c.cfg" --out "$c" || result=$?
  test "$result" = 1
  grep -q ' breaks' "$c/report.md"
done
```
