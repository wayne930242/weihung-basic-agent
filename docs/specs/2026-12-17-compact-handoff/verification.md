# Evidence for same-pane handoff and Astra compaction

## Local candidates tested on 2026-12-17

The tests used isolated checkouts. No installed session changed owners. The [protocol model](model/README.md) checks the design under bounded assumptions; the SDK runs below exercise the implementation.

| Requirement | Evidence | Result |
|---|---|---|
| Avoid overlapping Astra summaries | This package `561f9a73`. Both Astra providers kept one native threshold summary when a child result arrived during compaction. The old idle policy produced a second, stale summary. Slow and fast summaries, missing measurements, advice eligibility, split turns, file indexes, aborts, failures and manual recovery are covered by the offline suite. | pass |
| Restrict live rotation to the current main | pi-straw-boss `c0a4cb7a`. The main entry installed both host and board adapters, refused parked work and answered the advisory only for the eligible session. The tests also cover the command queued during settlement and its cancellation. | pass |
| Preserve child identity | Maestro `f01a3f2e`. The local build retained the launch identity through two rotations. A switch to an unrelated session conferred no control. The sb tests used this build in place of the installed dependency in an isolated checkout. | pass |
| Bind tasks before the first message | pi-todo-ledger `8db315d`. A new session could transfer again before its first conversation message. The controller must confirm ledger claim or withdrawal before resuming monitor delivery on that side. | pass |
| Preserve wait and schedule identities | pi-todo-monitor `93af67dc`. Monitor start and finish carried the same durable wait identifier. A scheduled wake retained its due time independently of its delivery time. | pass |
| Measure hosted Astra performance | Only synthetic providers were exercised. | unknown |

### Two replacements and a lost reply

An offline pi 1.10.0 run loaded the sb main entry, the host surface, Maestro, the ledger and monitor. It used simulated Herdr panes, an in-memory intercom broker and a local thread server. The main won its role through sb, scheduled `boss_rotate` twice with `brief.plan` and `brief.next`, and used pi's `newSession` command context both times.

The worker and reviewer used Maestro task handles and simulated child terminals. A separate marker command ran in a real process. The first replacement kept that process and both handles. During the second replacement the worker and marker finished, the reviewer stayed on the original thread and a test clock advanced past a scheduled wake. The board accepted activation but the test withheld three replies, including replies to retries triggered by early wakes. Neither session could direct the host. The successor held a user message until `/sb-rotate retry` confirmed the same attempt.

The first synthetic model request after recovery contained the main role, the held message exactly once, the final plan, the next step and the pickup instructions. Earlier monitor notices were already in the journal. No model processed them before acceptance. Only the final owner recorded the two child results and the monitor completion, once each. The original review wait received the worker's post. The wake fired 42,277 ms after its scheduled time and carried both timestamps. The paused loop stayed paused. This was a timing injection, not a measurement of real delivery latency.

A separate pi 1.10.0 run invoked `MonitorCreate` through a model tool call and replaced the session twice before exit. Each case had one launch and one exit. The unchanged checkout had one witness attributed to the original session. Moving the branch head produced no witness and the todo refused completion. Copied text is not proof.

### Follow-up: the first message after recovery

At `c0a4cb7a`, two monitor notices had already started aborted turns before the held user message reached the journal. With pi-straw-boss `55558133` and pi-todo-monitor `2c66ffd9`, the monitor still records completions and due times while the main checks receipts. Before sending a notice, it emits `todo-monitor:before-delivery` with `{ v: 1, sessionId, defer: false }`. The matching main sets `defer` while the transfer is unresolved. The notice stays in the queue for the next settlement or heartbeat. This signal grants no control.

Both repeated SDK scenarios withheld the activation reply on the initial attempt and two explicit retries. The next `/sb-rotate retry` succeeded. The held message came first in the model input, exactly once, with no earlier aborted turn. One run delivered both child results. In the other, the successor received the worker's question, cancelled the original reviewer and received one cancellation result. Each run delivered the marker completion and the scheduled wake once. The separate branch evidence check again accepted the unchanged commit and rejected the changed one.

### Repeat the repository checks

Run each command from the corresponding checkout. The SDK scenarios above also used a disposable cross-package harness. The repository tests cover the components and failure cases separately.

```sh
# This package, with pi 1.10.0 available locally
node --experimental-strip-types --test tests/pi-idle-compaction-sdk.mjs tests/pi-idle-compaction.mjs
python3.14 tests/pi_configs.py CompactionTests
python3.14 -m unittest discover -s tests -p 'pi_packages.py'

# pi-straw-boss, with the matching Maestro build
npm run test:one -- tests/rotate-live.test.ts tests/rotate.test.ts tests/park.test.ts tests/host-rotation.test.ts tests/board-rotation.test.ts
npm run check:fast

# pi-todo-ledger
node --test --test-force-exit tests/rotation.test.ts tests/rotation-sdk.test.ts tests/witness.test.ts tests/move-writer.test.ts

# pi-todo-monitor
node --experimental-transform-types --test tests/runtime.mjs
```

### Limits

No hosted Astra request, live Herdr child, installation, package release or service restart was part of this check. Measure actual latency, summary quality and the first subsequent request separately after rollout. In the December 17 tests, the timer started after the input filter ran. A failed automatic rewrite appears as a cancellation in pi. The registry interface does not expose all of pi's internal provider hooks.

Maestro 0.5.8 lacks the transfer channel and pi-todo-monitor 0.1.0 lacks the cross-session monitor identifiers. Version labels on local builds do not establish support. Publish compatible builds and verify their contents before enabling this combination. Let legacy monitor commands finish under their original owner.

The live transfer ticket belongs to one process. A crash requires operator recovery; a journal alone cannot grant control. A filesystem without hard links cannot publish the new ledger seed by this method. Preserve both records rather than retrying the work.

## Baseline observations before implementation (2026-12-17)

With pi 1.10.0 and a synthetic model, a `subagent_result` arrived while the idle extension held the first preparation. Pi wrote two entries with `tokensBefore` 236311 and 246476. Reversing completion order made the older preparation the last entry. The same input without the idle extension wrote one. This establishes a possible overlap, not the cause of any particular historical incident.

Both claim-first scenarios below entered `before_agent_start` before importing the todo list. The harness aborted those turns before model access. The baseline sb candidate still refused running children and the ledger looked up witnesses in the current session only. The stable monitor wait followed the task even when a move changed its local number.

## Reproduce the monitor bridge check

Use `tests/todo-smoke/` from pi-todo-monitor `65543316` in a disposable directory with Node 24.22.1.
Supply the published `pi-todo-monitor` 0.1.0 tarball (SHA-256 `b91e3604a70b4fd68f6f54248a6101a2ccb2f122b90404d46bc82cc58220b94d`), a ledger source archive with a `package/` prefix from `af7b480` (`package.json`, `src`, `schema`), and the sb candidate `6daa05e4`.
The harness copies only `src/transfer/monitor.ts` from sb, not its full host or server.

```sh
node tests/todo-smoke/run.mjs --pi "$PI_1100" --monitor monitor.tgz --ledger ledger.tgz --yaml "$YAML_291" --sb "$SB_CANDIDATE"
```

The control, handover, same-process rotation, withdrawal and both claim-first cases passed.
The harness let the command exit during transfer, retried claims and checked the wake recipient.
All 22 host, marker and parent processes were gone after cleanup.
The scheduled loop was listed, not fired during the gap.
This test does not exercise waiting for a real user decision, an actual failing provider or a machine reboot.
