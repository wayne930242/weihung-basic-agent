# A short handoff while children keep working

A main can spend longer rewriting its history than doing the work between summaries.
The decision is when that main should ask a fresh pi session to take over and which work must follow it.
The actors are the outgoing and incoming main in one pane, sb, Maestro, the todo ledger, the monitor runner and the loop scheduler.

| Question | Answer | Basis | Status |
|---|---|---|---|
| Who decides to rotate? | The main can act without a prompt for each rotation, in its current pane. | User choice, 2026-12-17: rotate on its own when safe. | confirmed |
| Does rotation require two slow summaries? | No. At a substantial change of task, prefer a short handoff if the next task needs little prior context. | User clarification, 2026-12-17. | confirmed |
| What belongs in the note? | The plan with final conclusions and one next step. Keep task details and references in the ledger. sb supplies the pickup instructions. | User clarification, 2026-12-17. | confirmed |
| Must the main wait for all children and background jobs to finish? | No. Pass command authority over running children, todos, monitors and loops. | User clarification, 2026-12-17: live children must be allowed during transfer. | confirmed |
| Can the new main replay a command to recreate a monitor? | No. The same runner continues. | pi-todo-monitor 0.1.0, docs/REFERENCE.md, Transfer and recovery. | grounded |
| Can a free-form message or a newly opened pane count as acceptance? | No. Neither establishes ownership of work. | sb's monitor receipt implementation, src/transfer/ at 6daa05e4. | grounded |
| Can a new session keep using the old extension context? | No. The old session is disposed before the new session's setup. | pi 1.10.0, AgentSessionRuntime.newSession. | grounded |
| Is a change to machine startup or a deployment required for this evaluation? | No. Use isolated sessions and offline tests. | Local scope. | grounded |

## Cases to distinguish

A worker asks a question as its parent changes sessions.
A worker and reviewer on one thread return on opposite sides of the change.
A command finishes and a loop comes due while no main can take delivery.
A new main fails after it claims a monitor but before its first model response.
A second rotation happens before the first worker finishes.

A routine `/new`, a fork, resuming an old session, switching tabs and recovering from a machine reboot are separate operations.
None is proof that this handoff took place.
