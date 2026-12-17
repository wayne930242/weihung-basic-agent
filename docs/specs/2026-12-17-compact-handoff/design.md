# Keep the work and change the controller

## Two independent decisions

The local idle policy should stop starting a second Astra summary.
Use the active model's policy and give the main a turn-boundary reminder only when the conditions in [the spec](spec.md) hold.
Do not call `newSession` from `session_before_compact`: pi may already be processing a child result and `newSession` tears down that session before it runs the successor's setup.
A signal to prepare a handoff is not permission to cancel a compaction or interrupt a tool call.

One component should own the threshold summary, after Jev filters eligible input pairs.
Pi 1.10.0 ignores a handler's changes to `event.customInstructions` when it calls `_runDefaultCompaction` for a threshold request.
A custom summary path must preserve model selection, auth, retry, abort, usage and split-turn semantics; a second call to `ctx.compact()` from that path would start an independent operation.
Validate the boundary and current branch before committing a summary.
Keep the complete path index with the record, not in the next prompt; pi skips native file-list seeding for entries marked `fromHook`, so a custom path must carry its own index.

## One transfer, several independent receipts

Use sb's pending rotation as the coordinating record, not the text of the new main's first reply.
Keep the launch identity of each child and thread immutable.
Associate the next controller with a verified transfer from the current owner, the original session file, the expected pane and destination file, and a fresh transfer identifier.
A source id or tab name alone is not a grant.

Before source teardown, persist the offer, identify participants and pause new instructions.
Check again for work added after the first snapshot.
Use a per-attempt record of pending events with stable identities; do not acknowledge a producer on the strength of an in-memory send.
The destination can receive and verify work before it can direct it.
A missing receipt leaves the destination in recovery, not in an ordinary user turn.
An old controller must lose the ability to issue commands as well as its place on the board.

| Participant | Required proof before enabling ordinary work |
|---|---|
| sb and Maestro | The expected live run ids still match the launch records. The board, cancellation, steering, fallback, pending questions and paired review all resolve the same controller. |
| Ledger | The destination's task ids, stable ids, dependency edges, waits, next id and checks match the acknowledged snapshot plus subsequent authorized changes. Recheck links to original launch and witness records for the same task. An expired import reminder is not a receipt. |
| Monitor and loops | Use the existing `todo-monitor:transfer` operations. Bind the offer to the exact new and previous session files. Claim existing runner identities and schedules; do not execute their commands. |
| Delivery | After the last receipt, deliver the queued user input first, then pending notices. Record application by original event identity, not by a new local task number. |

## Where the real boundaries are

`AgentSessionRuntime.newSession` disposes the source before destination setup.
Before disposal, the source can withdraw a still-unclaimed offer only after checking ownership.
After disposal, a missing reply is not a refusal.
Recover against the same transfer, checking participant receipts instead of manufacturing a second owner.
If a participant cannot reattach, report the exact item and the last confirmed owner for operator recovery.

A test observed both claim-first scenarios enter `before_agent_start` with an empty destination ledger.
The monitor can legitimately send that notification early.
The controller must hold the work until activation, not assume that delaying the monitor claim alone synchronizes every sender.

## Rejected shortcuts

Removing the running-child check alone leaves board lookup rooted in the old session file and review control under the old owner.
Forwarding the final message alone gives the new main no way to steer a running child.
Replaying a saved command can duplicate a side effect.
A fresh session for every large context also discards useful cache when compaction is fast.
