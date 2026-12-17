# Main session rotation

At creation, give each todo its outcome, inputs, dependencies, decisions, constraints and check.
Put relevant file paths in its description or metadata.
At meaningful task boundaries, decide before auto-compaction, without waiting for a reminder or slow summaries.
If the next task needs little prior context and a short handoff suffices, prefer same-pane `boss_rotate` over summarizing.
Keep the cache for continuous work; honor requests to stay and leave native compaction as fallback.
Use `boss_handover` only for explicit cross-tab handoffs.

## Before yielding

1. Local tab mains only; exclude towers, trains, remote turns and other devices' mains.
   Defer for open train steps, user dialogs or queued messages.
   Account for every child, review pair, pending reply, watch, monitor and loop.
   Transfer live work only where supported; untracked children and nontransferable watches block rotation.
2. Check every open todo, especially unstarted ones: could a successor start or identify the blocker without chat history?
   Fill gaps in the existing todos or stay.
3. Call the tool with `reason` alone; follow ticket instructions.
   Write only two things in `scratch/handoff-<name>.md`:
   - Overall plan and current conclusions, including revised instructions and limits.
   - Next step pointing to its todo.

   Leave history out, work details in the ledger and startup instructions to sb.
4. Call again with `reason` and `handoff` path; once scheduled, end the turn immediately.
   If unavailable or refused before switching (including legacy monitors), continue in place only with confirmed ownership.
   Never force `/new`, stop work or open another tab to bypass refusal.

## Takeover

Honor emergency stops immediately.
Even on an early wake, follow sb startup instructions first: if needed, `todo` import the named snapshot or source session once before creating todos.
Verify the ledger, live work, `MonitorList` and `LoopList`.
Until all receipts match, recovery only: keep both records, recheck this transfer alone and alert the tower if unresolved.
Never replay commands or recreate transferred jobs.
After acceptance, read the note, target todo and referenced inputs before resuming.
Process user messages before queued events; apply each event once, without new authority.
Across tabs only, confirm takeover via `call_peer` to `caller`; the old main then follows sb's demotion and rename instructions.
