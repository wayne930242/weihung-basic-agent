---
name: briefing-gpt-agents
description: "Use when writing a subagent brief, follow-up, or resume message for a GPT model (openai or openai-codex, such as astra, sol, luna, codex), or when a GPT worker stopped early, did one batch of many, wrote an \"incomplete\" report, or reported partial progress as its final result."
---

# Briefing GPT agents

GPT models end long agentic tasks early unless the brief makes persistence explicit (OpenAI: promptable). Astra workers here stopped after 25 of 577 ledger rows, and at `low` thinking with 7–8 papers each, two quit within two minutes reporting "none done".

## Steps

1. **Open the brief with the persistence block**, verbatim, then the task:

   ```
   <solution_persistence>
   Bias towards action, and persist until you've completed the task the caller asked for. Avoid stopping to end the turn while the task is incomplete or if there is an authorized next step you can take, and instead take the next steps within task scope. If your final response before ending the turn would be a suggested next step, a plan, a progress or "incomplete" report, a request for a routine decision, or similar handoff, take those steps yourself instead. Make reasonable, reversible assumptions to carry work forward and state them in the final report. Only stop if you are concretely blocked, the task scope changes significantly, a decision outside your authorizations is needed, or the next action is irreversible or destructive.
   Before ending your turn, check that your work fully satisfies the stop condition below. If any step remains or any part still needs verification, do it before finishing.
   </solution_persistence>
   ```

2. **Set `thinking` to `medium` or higher** for a GPT worker with more than a few steps: the `solutionSpace` classifier ignores volume and picks `low` for a fixed pipeline, and higher effort helps GPT persist through the final checks.
3. **Give one bounded outcome per child.** For volume work, dispatch one item per child and refill from your queue as results arrive; a ledger did not keep list-holding workers going. When one child must loop, give it the loop and its state ("take 25 rows, act, verify, update the ledger, take the next 25").
4. **State one checkable stop condition** on the deliverable, such as `the four output files exist with full content` or `npm test -- foo green on the final commit`; preparation (reading skills, converting inputs) is not progress toward it. Name the only early exits: a decision outside the stated authorizations (`caller_ping`, then stop), or a blocker no rule covers.
5. **Ask for no progress updates or upfront plan messages**, and send nothing into a running child: requested preambles make the model stop abruptly, and an injected message drops its reasoning items. The only report is the final one.
6. **Make scope explicit**: allowed files or systems, and "do not expand the problem surface"; GPT widens scope the brief leaves open.
7. **Remove contradictions**, such as "be brief" beside "be thorough": GPT obeys both and stalls. State which wins when.

## When a GPT worker returns early

Resume the same session (`subagent_resume`) with the persistence block, the stop condition, the remaining count, and the answer to any question it asked; within a minute, confirm the message reached its session `.jsonl`. When the brief held a list, cancel and refill one item per child instead.

---

Derived from OpenAI's "Using GPT-6.2" guide (`developers.openai.com/api/docs/guides/latest-model`, Task completion and Testing and verification, read 2026-11-29) and OpenAI Cookbook `examples/gpt-5/` prompting guides for GPT-5, 5.1, 5.2 and Codex (openai/openai-cookbook, revision `dfd760b`).
