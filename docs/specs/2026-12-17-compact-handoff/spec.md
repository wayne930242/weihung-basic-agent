# Rotate a busy main without restarting its work

Status: approved
Approved at: 2026-12-17 (Taipei)
Approved from: 「採用，先做模型檢查（建議）」

## What the user sees

An eligible sb main can hand its work to a fresh pi session in the same pane while its children run.
The pane shows who has control, the running children, pending questions, review pairs, background jobs, loops and associated todos.
The successor can direct or cancel an existing child and answer a pending question.
A command or worker already running keeps its identity and process.
An unresolved handoff shows which work could not be accounted for and how to resume that transfer.

## When to act

At a substantial change of task, decide whether to rotate before reaching the automatic threshold.
Prefer a fresh session if a short handoff and the todos suffice. Keep the current session for closely connected work or if the user asks to stay.
No token count, advisory or history of slow summaries is required for this choice.

Give each pending task the inputs and file references its successor needs.
The handoff contains only the overall plan with final decisions and limits, and the next step pointing to its todo.
The successor receives its usual sb role instructions, the handoff as background and one set of pickup instructions.
Verify the restored ledger once and look up the relevant task on demand. Do not attach the entire ledger or repeat the discussion in the prompt.

For `openai-codex/gpt-6.3-astra` and `openai/gpt-6.3-astra`, retire the local idle call to `ctx.compact()` above 200,000 tokens.
Keep the 244,800-token native threshold, manual compaction and overflow recovery.
Other model policies stay unchanged.
An eligible main sees one advisory per compaction interval, on an ordinary turn above 200,000 tokens, when the last two successful threshold summaries each took at least five minutes.
Measure from preparation to completion, excluding time waiting between user turns; missing measurements do not qualify.
This is an initial policy to test, not a claim that these are optimal thresholds.
No advisory starts a turn, opens a tab or issues a command.
The main may use the same advisory at a later safe pause, until the next compaction, model change or successful rotation clears it.
At that pause the main writes a short handoff and uses `boss_rotate`.
The old main yields only once it can stop issuing instructions; its children need not pause.

When rotation is unavailable before any transfer begins, the main continues in place.
For Astra threshold compaction, target a concise rewrite rather than a growing history: preserve current user instructions and authority, unresolved decisions, current work, pending results, evidence locations and next actions.
Keep complete file records outside the model-facing text and include only necessary paths in it.
Do not truncate a generated answer mid-sentence, move the retained turn boundary, or replace the user's manual instructions.
Leave Jev's tool filtering independent of the policy.
Record reason, phase, elapsed time and sizes without message bodies.
Do not launch another automatic summary for the same state while one runs or blindly retry identical failed input.

## Who controls a live handoff

1. The outgoing main verifies that it can account for every running child, review pair, pending reply, todo, monitor and loop.
   A child keeps its launch identity; the right to direct it may move.
   The main writes the handoff and saves a final ledger snapshot including task identities, dependencies, waits, branch checks and evidence.
   The transfer identifies the source, the permitted destination and this attempt, even across a second rotation.
   Keep each original launch, check and review attributable to its actual session, task, command, checkout and commit.
   A verified chain may carry a previously eligible witness for that same task and unchanged check; importing text or copying a list cannot turn it into a witnessed run.
   If the chain cannot be checked, require fresh proof under existing rules.
2. Before replacing the session, check again for intervening changes and bar further commands from the old owner.
   Account for every event that arrives between that check and activation, including a completion, a question, a monitor exit and a due wake.
   A child or runner can finish in this interval.
   Keep the event until its recipient records it, using stable event identities so a retry cannot apply it twice.
3. The successor verifies the transfer, restores the ledger, attaches the original children and review threads, and claims the existing monitors and loops.
   The new main may perform only recovery steps until every required receipt matches, including the task list and any updates since its snapshot.
   Only then does it direct work and process queued events.
   A due wake during the switch is delivered after acceptance with its original due time; preserve the schedule, paused state and remaining fire count.
   No event becomes a new user authorization.
4. With a known refusal before switching, cancel unclaimed offers and let the original main continue after ownership is confirmed.
   Once a claim succeeds, a lost reply never permits the old owner to reclaim it.
   If interrupted after pi disposes the source, keep both records and recover the same transfer, without rerunning a command, guessing who owns it or spawning a second successor.
   Unknown ownership suspends new instructions and surfaces a recovery notice.
   Show the source, intended successor, affected items, last confirmed owner and the option to retry verification of this attempt only.
   If verification cannot succeed, keep the records, notify the tower and request operator intervention; no forced reassignment or silent timeout.

Keep existing restrictions on remote turns, other devices' mains, towers, train steps, active dialogs and nontransferable watches.
Before the outgoing main stops taking commands, a pending user message defers rotation.
After that point, preserve it for the confirmed owner and process it ahead of queued work, without delaying an existing emergency stop.
A pending child question is transferable work, not an unanswered user dialog.
An unavailable participant or untracked child blocks that attempt, not the running job.
No ordinary session change, unauthenticated send or matching name constitutes acceptance.

## Acceptance

- Drive the actual pi host offline with idle usage above 200,000 and a child result that takes it over 244,800. Check one result, one summary, and no older summary written afterwards.
- Exercise a slow pair of compactions, a fast pair, a settled idle session and a long uninterrupted chain of tools. Check advisory count and that no extra turn starts.
- Rotate twice with a worker, a reviewer, a running monitor, a paused loop and a scheduled wake. Verify the same run identities, one controller, preserved cadence and one application of every result. Check late evidence against the correct task and original branch.
- Inject a result, a question, a fallback attempt, a wake and a cancellation on each side of the switch. Retry duplicate and delayed receipts. Reject the old owner, an unrelated session and a stale transfer.
- Interrupt before replacement, after replacement and after a partial claim. Check recovery without duplicate commands. An unavailable legacy monitor, failed ledger import or failed child binding cannot produce a successful handoff.
- Compare summary length, elapsed time, first subsequent input and task continuity separately. Offline timing fixtures establish order, not speed on a hosted model.

## Source boundaries

- This package: `pi/extensions/idle-compaction.ts`, `pi/compaction.json`, `rules/session-rotation.md`.
- pi 1.10.0: `AgentSession.sendCustomMessage`, `_compactBeforeNextAssistantResponse` and `AgentSessionRuntime.newSession`.
- sb: `src/rotate.ts`, `src/stillruns.ts`, `src/netdata.ts`, `src/server/threads.ts`, `src/host/result-delivery.ts`, plus the candidate monitor receipts in `src/transfer/` at `6daa05e4`.
- `pi-todo-monitor` 0.1.0: `docs/REFERENCE.md`, Transfer and recovery. The legacy `pi-loop-monitor` cannot hand off a live command.
- `pi-todo-ledger`: `CONTRACT.md`, import and nested ledger; monitor waits at `af7b480`.
- Maestro: `pi-extension/subagents/{extension,state,delivery}.ts`, `maestro/adapters/pi/pi-harness-adapter.ts`.
