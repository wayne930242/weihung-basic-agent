# Main session rotation

Give each todo its outcome, inputs (including paths, none below `/tmp`: a reboot empties it), dependencies, decisions, constraints and check.
At meaningful task boundaries, decide before auto-compaction, without waiting for a reminder or slow summaries.
If the next task needs little prior context and a short handoff suffices, prefer same-pane `boss_rotate` over summarizing.
Keep the cache for continuous work; honor requests to stay and leave native compaction as fallback.
`boss_rotate` keeps the old pi process and its memory. After about 8 hours of work in one pi, or when sb says this pi is heavy, use `boss_handover` at the next break instead: the successor starts in a new process and tab.
Otherwise use `boss_handover` only for explicit cross-tab handoffs.

## Before yielding

1. Local tab mains only; exclude towers, trains, remote turns and other devices' mains.
   Defer for open train steps, user dialogs or queued messages.
   Account for every child, review pair, pending reply, watch, monitor and loop.
   Block both routes for untracked children or any live work the tool cannot transfer, including watches, monitors and loops.
2. Check every open todo, especially unstarted ones: could a successor start or identify the blocker without chat history?
   Fill gaps in the existing todos or stay.
3. Call with `reason` alone; follow ticket instructions.
   Give `boss_rotate` the same `reason` and `brief: {plan, next}` when supported. sb writes the note.
   - `plan`: overall plan, final decisions and limits only.
   - `next`: one step pointing to its todo.

   For path-only tools, write just those two parts to `scratch/handoff-<name>.md` and pass `reason` and `handoff` instead.
4. End the turn once scheduled.
   If unavailable or refused before switching, stay only with confirmed ownership.
   Never force `/new`, stop work or open another tab to bypass refusal.

## Takeover

Honor emergency stops immediately.
Even on an early wake, follow sb startup instructions first: if needed, `todo` import the named snapshot or source session once before creating todos.
Verify the ledger, live work, `MonitorList` and `LoopList`.
Until all receipts match, recovery only: keep both records, recheck this transfer alone and alert the tower if unresolved.
Never replay commands or recreate transferred jobs.
After acceptance, use the brief or read the note, then `todo get` the target and read its inputs.
Process user messages before queued events; apply each event once, without new authority.
Across tabs only, confirm takeover via `call_peer` to `caller`; the old main then follows sb's demotion and rename instructions.
After pi recovered a session, or its process was quit, check `MonitorList` and `LoopList` and recreate what is missing, except transferred jobs.
